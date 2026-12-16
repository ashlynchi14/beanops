"""Evaluation runner.

    python -m evals.runner --dataset datasets/heldout.json --models claude-haiku-5-5
        → DRY RUN: prints a cost estimate, makes no API calls.
    python -m evals.runner ... --live --max-cost-usd 2
        → paid run; stops before any call that could push spend over the limit.

Conditions (per case):
    pipeline  : BeanOps prompt → raw proposals → deterministic validation.
                Scored twice from the SAME call: "pipeline_raw" (before
                validation) and "pipeline_validated" (after).
    baseline  : single prompt, model does math + explanations, no validation.

Gold isolation: only model_input(case) (closeout + evidence) is used to build
requests, and every request is checked for leaked gold text before sending.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable

from evals import baseline
from evals.scoring import aggregate, latency_summary, score_case
from investigate import (
    InvestigationError,
    build_request,
    extract_text,
    parse_evidence,
    parse_model_text,
    validate_hypotheses,
)
from models import EFFORT_LEVELS, MODELS, cost_usd, get_model
from reconcile import Status, reconcile_dict

CONDITIONS = ("pipeline", "baseline")
VARIANTS = ("pipeline_raw", "pipeline_validated", "baseline")
DEFAULT_MAX_TOKENS = 8000
# Conservative token estimate for budgeting before a call: Spanish JSON on the
# newer tokenizer is roughly 3 chars/token; 2.5 over-estimates on purpose.
CHARS_PER_TOKEN = 2.5
# Assumed typical output (thinking + JSON) for the *expected* cost estimate only.
# Replace with measured averages after the first live run.
ASSUMED_OUTPUT_TOKENS = 1500


class BudgetExceeded(RuntimeError):
    pass


class LeakError(RuntimeError):
    pass


class Budget:
    """Hard spending cap. A call is allowed only if its WORST case still fits."""

    def __init__(self, limit_usd: Decimal):
        self.limit = Decimal(limit_usd)
        self.spent = Decimal(0)

    def reserve(self, worst_case: Decimal) -> None:
        if self.spent + worst_case > self.limit:
            raise BudgetExceeded(f"next call could cost up to ${worst_case:.4f}; spent ${self.spent:.4f} of ${self.limit}")

    def charge(self, amount: Decimal) -> None:
        self.spent += amount


def load_cases(path: str | Path) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["cases"]


def model_input(case: dict) -> dict:
    """The ONLY part of a case the model may see."""
    return {"closeout": copy.deepcopy(case["closeout"]), "evidence": copy.deepcopy(case["evidence"])}


def assert_no_leak(request: dict, case: dict) -> None:
    blob = json.dumps(request, ensure_ascii=False)
    forbidden = [case.get("id"), case.get("description"), case.get("gold", {}).get("rationale")]
    for text in forbidden:
        if text and text in blob:
            raise LeakError(f"request for {case.get('id')} contains evaluation-only text")


def estimate_input_tokens(request: dict) -> int:
    text = json.dumps({k: request[k] for k in ("system", "messages", "output_config")}, ensure_ascii=False)
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def worst_case_cost(request: dict) -> Decimal:
    return cost_usd(request["model"], estimate_input_tokens(request), request["max_tokens"])


def build_requests(case: dict, model: str, effort: str | None, max_tokens: int, conditions) -> dict[str, dict | None]:
    """Requests per condition; None means no call is needed (balanced drawer in the pipeline)."""
    mi = model_input(case)
    recon = reconcile_dict(mi["closeout"])
    evidence = parse_evidence(mi["evidence"], recon)
    out: dict[str, dict | None] = {}
    if "pipeline" in conditions:
        out["pipeline"] = None if recon.status is Status.BALANCED else build_request(recon, evidence, model, effort, max_tokens)
    if "baseline" in conditions:
        out["baseline"] = baseline.build_request(mi, model, effort, max_tokens)
    for req in out.values():
        if req is not None:
            assert_no_leak(req, case)
    return out


def _usage(response: Any) -> tuple[int, int]:
    u = getattr(response, "usage", None)
    return int(getattr(u, "input_tokens", 0) or 0), int(getattr(u, "output_tokens", 0) or 0)


def run_case(client: Any, case: dict, model: str, effort: str | None, max_tokens: int,
             conditions, budget: Budget) -> list[dict]:
    """Run every condition for one case. Returns one record per condition."""
    mi = model_input(case)
    recon = reconcile_dict(mi["closeout"])
    evidence = parse_evidence(mi["evidence"], recon)
    gold = case["gold"]["causes"]
    requests = build_requests(case, model, effort, max_tokens, conditions)
    records = []
    for condition, request in requests.items():
        rec: dict[str, Any] = {
            "case_id": case["id"], "condition": condition, "model": model,
            "effort": (request or {}).get("output_config", {}).get("effort", effort),
            "called": request is not None, "latency_s": None, "input_tokens": 0, "output_tokens": 0,
            "cost_usd": "0", "stop_reason": None, "error": None, "response_text": None, "scores": {},
        }
        predictions: list = []
        variance_pred = None
        if request is not None:
            budget.reserve(worst_case_cost(request))  # raises BudgetExceeded: nothing sent
            start = time.perf_counter()
            try:
                response = client.messages.create(**request)
            except Exception as exc:  # network/auth/rate-limit: record, do not guess
                rec["latency_s"] = round(time.perf_counter() - start, 3)
                rec["error"] = f"{type(exc).__name__}: {exc}"
                records.append(rec)
                continue
            rec["latency_s"] = round(time.perf_counter() - start, 3)
            rec["input_tokens"], rec["output_tokens"] = _usage(response)
            cost = cost_usd(model, rec["input_tokens"], rec["output_tokens"])
            budget.charge(cost)
            rec["cost_usd"] = str(cost)
            rec["stop_reason"] = getattr(response, "stop_reason", None)
            try:
                text = extract_text(response)
                rec["response_text"] = text
                if condition == "pipeline":
                    predictions = parse_model_text(text, "hypotheses")
                else:
                    predictions = parse_model_text(text, "causes")
                    variance_pred = json.loads(text).get("variance")
            except InvestigationError as exc:
                rec["error"] = str(exc)
                predictions = []

        if condition == "pipeline":
            result = validate_hypotheses(predictions, recon, evidence)
            accepted = [a.raw for a in result.accepted]
            rec["predictions_raw"] = predictions
            rec["predictions_validated"] = accepted
            rec["rejections"] = [{"proposal": a.raw, "codes": [r.code.value for r in a.reasons]} for a in result.rejected]
            rec["scores"]["pipeline_raw"] = asdict(score_case(predictions, gold))
            rec["scores"]["pipeline_validated"] = asdict(score_case(accepted, gold))
        else:
            rec["predictions"] = predictions
            rec["scores"]["baseline"] = asdict(score_case(predictions, gold, variance_pred, recon.variance))
        records.append(rec)
    return records


def run_evaluation(client: Any, cases: list[dict], models: list[str], effort: str | None = None,
                   conditions=CONDITIONS, max_cost_usd: Decimal = Decimal("2"),
                   max_tokens: int = DEFAULT_MAX_TOKENS, on_record: Callable[[dict], None] | None = None) -> dict:
    budget = Budget(max_cost_usd)
    records: list[dict] = []
    stopped = None
    for model in models:
        get_model(model)
        for case in cases:
            try:
                new = run_case(client, case, model, effort, max_tokens, conditions, budget)
            except BudgetExceeded as exc:
                stopped = f"{model} / {case['id']}: {exc}"
                break
            for rec in new:
                records.append(rec)
                if on_record:
                    on_record(rec)
        if stopped:
            break
    return {"records": records, "summary": summarize(records), "stopped_early": stopped,
            "spent_usd": str(budget.spent), "limit_usd": str(budget.limit)}


def summarize(records: list[dict]) -> dict:
    from evals.scoring import CaseScore

    out: dict[str, dict] = {}
    for model in sorted({r["model"] for r in records}):
        per_model: dict[str, Any] = {}
        for variant in VARIANTS:
            scores = [CaseScore(**r["scores"][variant]) for r in records
                      if r["model"] == model and variant in r["scores"]]
            if scores:
                per_model[variant] = aggregate(scores)
        for condition in CONDITIONS:
            rs = [r for r in records if r["model"] == model and r["condition"] == condition]
            called = [r for r in rs if r["called"]]
            if rs:
                per_model[f"{condition}_usage"] = {
                    "calls": len(called),
                    "errors": sum(r["error"] is not None for r in called),
                    "input_tokens": sum(r["input_tokens"] for r in called),
                    "output_tokens": sum(r["output_tokens"] for r in called),
                    "cost_usd": str(sum((Decimal(r["cost_usd"]) for r in called), Decimal(0))),
                    **latency_summary([r["latency_s"] for r in called if r["latency_s"] is not None]),
                }
        out[model] = per_model
    return out


def estimate(cases: list[dict], models: list[str], effort: str | None, conditions,
             max_tokens: int, assumed_output_tokens: int = ASSUMED_OUTPUT_TOKENS) -> dict:
    """Pre-run cost estimate. No network."""
    rows = []
    for model in models:
        calls = input_tokens = 0
        worst = Decimal(0)
        for case in cases:
            for req in build_requests(case, model, effort, max_tokens, conditions).values():
                if req is None:
                    continue
                calls += 1
                input_tokens += estimate_input_tokens(req)
                worst += worst_case_cost(req)
        expected = cost_usd(model, input_tokens, calls * assumed_output_tokens)
        rows.append({"model": model, "calls": calls, "est_input_tokens": input_tokens,
                     "assumed_output_tokens_per_call": assumed_output_tokens,
                     "expected_usd": str(expected.quantize(Decimal("0.0001"))),
                     "worst_case_usd": str(worst.quantize(Decimal("0.0001")))})
    return {"rows": rows,
            "expected_total_usd": str(sum(Decimal(r["expected_usd"]) for r in rows)),
            "worst_case_total_usd": str(sum(Decimal(r["worst_case_usd"]) for r in rows))}


def write_report(out_dir: Path, result: dict, config: dict) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "records.jsonl").open("w", encoding="utf-8") as fh:
        for rec in result["records"]:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    meta = {k: v for k, v in result.items() if k != "records"}
    (out_dir / "summary.json").write_text(json.dumps({"config": config, **meta}, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    lines = [f"# Evaluation {config['timestamp']}", "",
             f"Dataset: `{config['dataset']}` · effort: {config['effort'] or 'model default'} · "
             f"spent ${result['spent_usd']} of ${result['limit_usd']}", ""]
    if result["stopped_early"]:
        lines += [f"**Stopped early (budget):** {result['stopped_early']}", ""]
    metrics = ["exact_case_accuracy", "precision", "recall", "category_recall", "amount_accuracy_given_category",
               "evidence_accuracy_given_category", "explained_amount_accuracy", "false_explanations",
               "unsupported_explanations", "cases_with_false_explanation", "abstention_correct", "over_abstention",
               "variance_accuracy"]
    for model, data in result["summary"].items():
        variants = [v for v in VARIANTS if v in data]
        lines += [f"## {model}", "", "| metric | " + " | ".join(variants) + " |",
                  "|---|" + "---|" * len(variants)]
        for m in metrics:
            lines.append(f"| {m} | " + " | ".join(str(data[v].get(m)) for v in variants) + " |")
        lines.append("")
        for cond in CONDITIONS:
            if f"{cond}_usage" in data:
                lines.append(f"- **{cond} usage:** {json.dumps(data[f'{cond}_usage'])}")
        lines.append("")
    path = out_dir / "summary.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main(argv: list[str] | None = None, client_factory: Callable[[], Any] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dataset", default="datasets/heldout.json")
    p.add_argument("--models", default="claude-haiku-5-5", help=f"comma-separated, from: {', '.join(MODELS)}")
    p.add_argument("--effort", choices=EFFORT_LEVELS, default=None, help="default: each model's own default")
    p.add_argument("--conditions", default=",".join(CONDITIONS))
    p.add_argument("--max-cost-usd", type=Decimal, default=Decimal("2"))
    p.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    p.add_argument("--out", default="eval_results")
    p.add_argument("--live", action="store_true", help="actually call the API (costs money)")
    args = p.parse_args(argv)

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    conditions = tuple(c.strip() for c in args.conditions.split(",") if c.strip())
    for m in models:
        get_model(m)
    unknown = set(conditions) - set(CONDITIONS)
    if unknown:
        p.error(f"unknown conditions: {unknown}")
    cases = load_cases(args.dataset)

    est = estimate(cases, models, args.effort, conditions, args.max_tokens)
    print(json.dumps(est, indent=2))
    if not args.live:
        print("\nDry run only. No API calls were made. Re-run with --live to spend money.")
        return 0

    if client_factory is None:
        import anthropic
        from dotenv import load_dotenv

        load_dotenv()
        client_factory = anthropic.Anthropic
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    config = {"timestamp": stamp, "dataset": args.dataset, "models": models, "effort": args.effort,
              "conditions": list(conditions), "max_tokens": args.max_tokens, "max_cost_usd": str(args.max_cost_usd),
              "estimate": est}
    result = run_evaluation(client_factory(), cases, models, args.effort, conditions, args.max_cost_usd,
                            args.max_tokens,
                            on_record=lambda r: print(f"{r['model']} {r['case_id']} {r['condition']}: "
                                                      f"${r['cost_usd']} {r['error'] or ''}", file=sys.stderr))
    path = write_report(Path(args.out) / stamp, result, config)
    print(f"\nSpent ${result['spent_usd']} of ${result['limit_usd']}. Report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
