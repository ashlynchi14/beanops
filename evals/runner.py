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
    agent     : bounded tool-using loop (agent.py). Scored three ways:
                "agent_raw" (what it finalized), "agent_validated" (agent-only,
                after validation + provenance) and "agent_with_fallback" (when
                the agent FAILED - not when it abstained - the same case's
                pipeline_validated result is used instead). Free models only.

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

from agent import build_context, run_agent
from evals import baseline
from evals.scoring import aggregate, latency_summary, score_case
from investigate import (
    InvestigationError,
    build_request,
    check_completion,
    parse_evidence,
    parse_model_text,
    validate_hypotheses,
)
from models import EFFORT_LEVELS, MODELS, cost_usd, get_model
from providers import LLMRequest, Provider, make_provider
from reconcile import Status, reconcile_dict
from transactions import review_csv

CONDITIONS = ("pipeline", "baseline")  # default; "agent" is opt-in via --conditions
ALL_CONDITIONS = ("pipeline", "baseline", "agent")
VARIANTS = ("pipeline_raw", "pipeline_validated", "baseline", "agent_raw", "agent_validated", "agent_with_fallback")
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


def assert_no_leak(request: LLMRequest, case: dict) -> None:
    blob = json.dumps(asdict(request), ensure_ascii=False)
    forbidden = [case.get("id"), case.get("description"), case.get("gold", {}).get("rationale")]
    for text in forbidden:
        if text and text in blob:
            raise LeakError(f"request for {case.get('id')} contains evaluation-only text")


def estimate_input_tokens(request: LLMRequest) -> int:
    text = request.system + request.user + json.dumps(request.schema, ensure_ascii=False)
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def worst_case_cost(model: str, request: LLMRequest) -> Decimal:
    return cost_usd(model, estimate_input_tokens(request), request.max_tokens)


def build_requests(case: dict, effort: str | None, max_tokens: int, conditions) -> dict[str, LLMRequest | None]:
    """Requests per condition; None means no call is needed (balanced drawer in the pipeline)."""
    mi = model_input(case)
    recon = reconcile_dict(mi["closeout"])
    evidence = parse_evidence(mi["evidence"], recon)
    out: dict[str, LLMRequest | None] = {}  # the agent has no single request; see run_agent_case
    if "pipeline" in conditions:
        out["pipeline"] = None if recon.status is Status.BALANCED else build_request(recon, evidence, max_tokens, effort)
    if "baseline" in conditions:
        out["baseline"] = baseline.build_request(mi, max_tokens, effort)
    for req in out.values():
        if req is not None:
            assert_no_leak(req, case)
    return out


def run_case(provider: Provider, case: dict, effort: str | None, max_tokens: int,
             conditions, budget: Budget) -> list[dict]:
    """Run every condition for one case. Returns one record per condition."""
    mi = model_input(case)
    recon = reconcile_dict(mi["closeout"])
    evidence = parse_evidence(mi["evidence"], recon)
    gold = case["gold"]["causes"]
    model = provider.model
    requests = build_requests(case, effort, max_tokens, conditions)
    records = []
    for condition, request in requests.items():
        rec: dict[str, Any] = {
            "case_id": case["id"], "condition": condition, "model": model, "provider": provider.name,
            "settings": None, "called": request is not None, "latency_s": None, "input_tokens": 0, "output_tokens": 0,
            "cost_usd": "0", "stop_reason": None, "error": None, "response_text": None, "scores": {},
        }
        predictions: list = []
        variance_pred = None
        if request is not None:
            budget.reserve(worst_case_cost(model, request))  # raises BudgetExceeded: nothing sent
            start = time.perf_counter()
            try:
                completion = provider.complete(request)
            except Exception as exc:  # network/auth/rate-limit: record, do not guess
                rec["latency_s"] = round(time.perf_counter() - start, 3)
                rec["error"] = f"{type(exc).__name__}: {exc}"
                records.append(rec)
                continue
            rec["latency_s"] = round(time.perf_counter() - start, 3)
            rec["input_tokens"], rec["output_tokens"] = completion.input_tokens, completion.output_tokens
            rec["settings"] = completion.settings
            cost = cost_usd(model, rec["input_tokens"], rec["output_tokens"])
            budget.charge(cost)
            rec["cost_usd"] = str(cost)
            rec["stop_reason"] = completion.stop_reason
            try:
                text = check_completion(completion)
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
    if "agent" in conditions:
        records.append(run_agent_case(provider, case, recon, evidence, gold, records))
    return records


class LeakCheckedProvider:
    """Wraps a provider so EVERY agent turn is checked for leaked gold text before it is sent."""

    def __init__(self, provider: Provider, case: dict):
        self.provider, self.case = provider, case
        self.name, self.model = provider.name, provider.model

    def complete(self, request: LLMRequest):
        assert_no_leak(request, self.case)
        return self.provider.complete(request)


def run_agent_case(provider: Provider, case: dict, recon, evidence, gold: list, earlier: list[dict]) -> dict:
    model = provider.model
    info = get_model(model)
    if info.input_per_mtok or info.output_per_mtok:
        raise ValueError("the agent condition is only allowed for free local models")
    tx = case.get("transactions")
    review = review_csv(tx["sales_csv"], tx["clip_csv"]) if tx else None
    run = run_agent(LeakCheckedProvider(provider, case), build_context(recon, evidence, review))
    steps = run.steps
    raw = list(run.raw_explanations)
    accepted = [a.raw for a in run.result.accepted]
    gold_ids = {i for g in gold for i in g["evidence_ids"]}
    rec: dict[str, Any] = {
        "case_id": case["id"], "condition": "agent", "model": model, "provider": provider.name,
        "settings": None, "called": bool(steps), "latency_s": run.latency_s if steps else None,
        "input_tokens": sum(s.input_tokens for s in steps), "output_tokens": sum(s.output_tokens for s in steps),
        "cost_usd": "0", "stop_reason": None, "error": None, "response_text": None,
        "status": run.status, "failure_reason": run.failure_reason, "abstain_reason": run.abstain_reason,
        "questions": list(run.questions), "n_steps": len(steps), "tool_counts": run.tool_counts(),
        "repeats": sum(s.note == "repeat" for s in steps), "invalid_outputs": sum(s.note == "invalid_output" for s in steps),
        "forced_final": any(s.note == "forced_final" for s in steps),
        "seen_ids": sorted(run.seen_ids),
        "gold_evidence_coverage": (len(gold_ids & run.seen_ids) / len(gold_ids)) if gold_ids else None,
        "predictions_raw": raw, "predictions_validated": accepted,
        "rejections": [{"proposal": a.raw, "codes": [r.code.value for r in a.reasons]} for a in run.result.rejected],
        "trace": run.to_dict()["steps"], "scores": {},
    }
    rec["scores"]["agent_raw"] = asdict(score_case(raw, gold))
    rec["scores"]["agent_validated"] = asdict(score_case(accepted, gold))
    pipe = next((r for r in earlier if r["condition"] == "pipeline"), None)
    rec["fallback_used"] = run.failed and pipe is not None
    fallback = pipe["predictions_validated"] if rec["fallback_used"] else accepted
    rec["scores"]["agent_with_fallback"] = asdict(score_case(fallback, gold))
    return rec


def run_evaluation(providers: list[Provider], cases: list[dict], effort: str | None = None,
                   conditions=CONDITIONS, max_cost_usd: Decimal = Decimal("2"),
                   max_tokens: int = DEFAULT_MAX_TOKENS, on_record: Callable[[dict], None] | None = None) -> dict:
    budget = Budget(max_cost_usd)
    records: list[dict] = []
    stopped = None
    for provider in providers:
        model = provider.model
        get_model(model)
        for case in cases:
            try:
                new = run_case(provider, case, effort, max_tokens, conditions, budget)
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
        agent_recs = [r for r in records if r["model"] == model and r["condition"] == "agent"]
        if agent_recs:
            per_model["agent_behaviour"] = agent_behaviour(agent_recs)
        for condition in ALL_CONDITIONS:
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


def agent_behaviour(recs: list[dict]) -> dict:
    """Failures vs abstentions, tool usage, coverage: how the agent behaved, separate from accuracy."""
    ran = [r for r in recs if r["called"]]
    tools: dict[str, int] = {}
    for r in ran:
        for k, v in r["tool_counts"].items():
            tools[k] = tools.get(k, 0) + v
    reasons: dict[str, int] = {}
    for r in recs:
        if r["status"] == "failed":
            key = (r["failure_reason"] or "?").split(":")[0]
            reasons[key] = reasons.get(key, 0) + 1
    cov = [r["gold_evidence_coverage"] for r in recs if r["gold_evidence_coverage"] is not None]
    steps = [r["n_steps"] for r in ran]
    return {
        "investigations": len(recs),
        "status": {s: sum(r["status"] == s for r in recs) for s in ("finalized", "abstained", "failed", "no_discrepancy")},
        "failure_reasons": reasons,
        "fallback_used": sum(r.get("fallback_used", False) for r in recs),
        "steps_mean": round(sum(steps) / len(steps), 2) if steps else None, "steps_max": max(steps, default=None),
        "tool_calls_total": sum(steps), "tool_counts": dict(sorted(tools.items())),
        "repeats": sum(r["repeats"] for r in recs), "invalid_outputs": sum(r["invalid_outputs"] for r in recs),
        "forced_finals": sum(r["forced_final"] for r in recs),
        "clarification_requests": sum(len(r["questions"]) for r in recs),
        "gold_evidence_coverage_mean": round(sum(cov) / len(cov), 4) if cov else None,
        "cases_full_coverage": f"{sum(c == 1 for c in cov)}/{len(cov)}",
    }


def estimate(cases: list[dict], models: list[str], effort: str | None, conditions,
             max_tokens: int, assumed_output_tokens: int = ASSUMED_OUTPUT_TOKENS) -> dict:
    """Pre-run cost estimate. No network."""
    rows = []
    for model in models:
        calls = input_tokens = 0
        worst = Decimal(0)
        for case in cases:
            for req in build_requests(case, effort, max_tokens, conditions).values():
                if req is None:
                    continue
                calls += 1
                input_tokens += estimate_input_tokens(req)
                worst += worst_case_cost(model, req)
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
        if "agent_behaviour" in data:
            lines.append(f"- **agent behaviour:** {json.dumps(data['agent_behaviour'], ensure_ascii=False)}")
        for cond in ALL_CONDITIONS:
            if f"{cond}_usage" in data:
                lines.append(f"- **{cond} usage:** {json.dumps(data[f'{cond}_usage'])}")
        lines.append("")
    path = out_dir / "summary.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main(argv: list[str] | None = None, provider_factory: Callable[[str], Provider] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--dataset", default="datasets/heldout.json")
    p.add_argument("--models", default="qwen2.5:7b", help=f"comma-separated, from: {', '.join(MODELS)}")
    p.add_argument("--effort", choices=EFFORT_LEVELS, default=None,
                   help="Anthropic only; default: each model's own default")
    p.add_argument("--conditions", default=",".join(CONDITIONS))
    p.add_argument("--max-cost-usd", type=Decimal, default=Decimal("2"))
    p.add_argument("--max-tokens", type=int, default=DEFAULT_MAX_TOKENS)
    p.add_argument("--out", default="eval_results")
    p.add_argument("--live", action="store_true", help="actually call the model (paid for Anthropic models)")
    args = p.parse_args(argv)

    models = [m.strip() for m in args.models.split(",") if m.strip()]
    conditions = tuple(c.strip() for c in args.conditions.split(",") if c.strip())
    for m in models:
        get_model(m)
    unknown = set(conditions) - set(ALL_CONDITIONS)
    if unknown:
        p.error(f"unknown conditions: {unknown}")
    cases = load_cases(args.dataset)

    est = estimate(cases, models, args.effort, conditions, args.max_tokens)
    print(json.dumps(est, indent=2))
    if not args.live:
        print("\nDry run only. No model calls were made. Re-run with --live to call the model(s).")
        return 0

    if provider_factory is None:
        from dotenv import load_dotenv

        load_dotenv()
        provider_factory = make_provider
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    config = {"timestamp": stamp, "dataset": args.dataset, "models": models, "effort": args.effort,
              "conditions": list(conditions), "max_tokens": args.max_tokens, "max_cost_usd": str(args.max_cost_usd),
              "estimate": est}
    result = run_evaluation([provider_factory(m) for m in models], cases, args.effort, conditions, args.max_cost_usd,
                            args.max_tokens,
                            on_record=lambda r: print(f"{r['model']} {r['case_id']} {r['condition']}: "
                                                      f"${r['cost_usd']} {r['error'] or ''}", file=sys.stderr))
    path = write_report(Path(args.out) / stamp, result, config)
    print(f"\nSpent ${result['spent_usd']} of ${result['limit_usd']}. Report: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
