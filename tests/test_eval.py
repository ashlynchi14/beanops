"""Evaluation infrastructure tests. Fake providers only: no network, no cost."""
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from evals import runner
from evals.scoring import CaseScore, aggregate, score_case

ROOT = Path(__file__).resolve().parent.parent


def cause(cat, amount, ids):
    return {"category": cat, "amount": amount, "evidence_ids": ids, "explanation": "x"}


# ------------------------------------------------------------------ scoring

def test_full_match():
    s = score_case([cause("unrecorded_cash_expense", "185.00", ["N1"])],
                   [cause("unrecorded_cash_expense", "185", ["N1"])])
    assert s.full_matches == 1 and s.exact and s.false_explanations == 0 and s.explained_correct


def test_wrong_amount_is_partial_and_false():
    s = score_case([cause("unrecorded_cash_expense", "200.00", ["N1"])],
                   [cause("unrecorded_cash_expense", "185.00", ["N1"])])
    assert s.full_matches == 0 and s.category_matches == 1
    assert s.amount_correct == 0 and s.evidence_correct == 1
    assert s.false_explanations == 1 and s.unsupported == 0 and not s.exact


def test_wrong_evidence():
    s = score_case([cause("unrecorded_cash_expense", "185.00", ["N2"])],
                   [cause("unrecorded_cash_expense", "185.00", ["N1"])])
    assert s.amount_correct == 1 and s.evidence_correct == 0 and not s.exact


def test_hallucinated_cause_is_unsupported():
    s = score_case([cause("cash_tip_in_drawer", "50.00", ["N1"])], [])
    assert s.unsupported == 1 and s.abstention_expected and not s.abstained


def test_correct_abstention():
    s = score_case([], [])
    assert s.abstained and s.abstention_expected and s.exact and s.explained_correct


def test_over_abstention_counts_missed():
    s = score_case([], [cause("unrecorded_cash_expense", "45.00", ["N1"])])
    assert s.abstained and not s.abstention_expected and s.missed == 1


def test_malformed_prediction_counted():
    s = score_case([{"category": "x", "amount": "NaN"}, "garbage"], [])
    assert s.n_invalid == 2 and s.false_explanations == 2 and not s.explained_correct


def test_variance_scoring():
    assert score_case([], [], "-185.0", Decimal("-185.00")).variance_correct is True
    assert score_case([], [], "185", Decimal("-185.00")).variance_correct is False
    assert score_case([], [], None, Decimal("-185.00")).variance_correct is False


def test_aggregate_rates():
    scores = [score_case([cause("a", "1", ["N1"])], [cause("a", "1", ["N1"])]),
              score_case([cause("a", "2", ["N1"])], []),
              score_case([], [])]
    agg = aggregate(scores)
    assert agg["precision"] == 0.5 and agg["recall"] == 1.0
    assert agg["abstention_correct"] == "1/2" and agg["false_explanations"] == 1


# ------------------------------------------------------------------ fixtures for the runner

SHORT = {  # shortage of 185 with one supporting note
    "id": "t-short-secret-id", "description": "SECRET DESCRIPTION", "gold": {
        "causes": [cause("unrecorded_cash_expense", "185.00", ["N1"])], "rationale": "SECRET RATIONALE"},
    "closeout": {"total_sales": "7900.00", "card_payments": "4300.00", "expenses": [], "counted_cash": "4415.00"},
    "evidence": [{"id": "N1", "text": "Compré leche por $185 de la caja", "method": "efectivo"}],
}
ABSTAIN = {  # shortage of 75 with nothing useful
    "id": "t-abstain", "description": "nothing", "gold": {"causes": [], "rationale": "no evidence here"},
    "closeout": {"total_sales": "5600.00", "card_payments": "3800.00", "expenses": [], "counted_cash": "2725.00"},
    "evidence": [{"id": "N1", "text": "Todo normal."}],
}
BALANCED = {
    "id": "t-balanced", "description": "balanced", "gold": {"causes": [], "rationale": "balanced drawer"},
    "closeout": {"total_sales": "5000.00", "card_payments": "2000.00", "expenses": [], "counted_cash": "4000.00"},
    "evidence": [],
}


class FakeProvider:
    """Answers by request type. Pipeline: correct for SHORT, invents $75 for ABSTAIN. Baseline: always invents."""
    name = "fake"

    def __init__(self, model="claude-haiku-5-5", fail_on=None, stop_reason="end"):
        self.model = model
        self.requests = []
        self.fail_on = fail_on
        self.stop_reason = stop_reason

    def complete(self, req):
        from providers import Completion
        self.requests.append(req)
        body = req.user
        if self.fail_on and self.fail_on in body:
            raise ConnectionError("simulated network failure")
        amount = "185.00" if "leche" in body else "75.00"
        if "hypotheses" in req.schema["properties"]:
            payload = {"hypotheses": [cause("unrecorded_cash_expense", amount, ["N1"])]}
        else:
            payload = {"expected_cash": "0", "variance": "-" + amount,
                       "causes": [cause("unrecorded_cash_expense", amount, ["N1"])]}
        return Completion(json.dumps(payload), self.stop_reason, 2000, 1000, self.name, self.model,
                          {"effort": req.effort})


def run(cases, provider=None, models=("claude-haiku-5-5",), **kw):
    providers = [provider] if provider else [FakeProvider(m) for m in models]
    res = runner.run_evaluation(providers, cases, **kw)
    return providers[0], res


# ------------------------------------------------------------------ runner behavior

def test_before_and_after_validation_from_same_call():
    provider, res = run([SHORT, ABSTAIN])
    s = res["summary"]["claude-haiku-5-5"]
    # In ABSTAIN the fake model invents a $75 expense from "Todo normal." The validator must reject it.
    assert s["pipeline_raw"]["abstention_correct"] == "0/1"
    assert s["pipeline_validated"]["abstention_correct"] == "1/1"
    assert s["pipeline_validated"]["recall"] == 1.0
    assert s["baseline"]["false_explanations"] == 1  # baseline has no validation
    # 2 cases x 2 conditions = 4 calls; pipeline raw/validated share a call
    assert len(provider.requests) == 4
    assert s["pipeline_usage"]["calls"] == 2


def test_balanced_case_skips_pipeline_call_but_not_baseline():
    provider, res = run([BALANCED])
    assert len(provider.requests) == 1
    pipe = next(r for r in res["records"] if r["condition"] == "pipeline")
    assert pipe["called"] is False and pipe["scores"]["pipeline_validated"]["exact"]


def test_tokens_cost_latency_recorded():
    _, res = run([SHORT], conditions=("pipeline",))
    rec = res["records"][0]
    assert rec["input_tokens"] == 2000 and rec["output_tokens"] == 1000
    # Haiku 5.5: 2000*0.10/1e6 + 1000*0.50/1e6 = 0.0002 + 0.0005
    assert Decimal(rec["cost_usd"]) == Decimal("0.0007")
    assert rec["latency_s"] is not None and rec["latency_s"] >= 0
    assert Decimal(res["spent_usd"]) == Decimal("0.0007")


def test_model_never_sees_gold_or_case_metadata():
    provider, _ = run([SHORT, ABSTAIN])
    from dataclasses import asdict
    blob = json.dumps([asdict(r) for r in provider.requests], ensure_ascii=False)
    # Note: "expected_cash" legitimately appears (it's a computed input), so we check real secrets only.
    for secret in ("SECRET", "t-short-secret-id", "gold", "rationale", "no evidence here"):
        assert secret not in blob


def test_leak_check_blocks_contaminated_request():
    case = dict(SHORT, evidence=[{"id": "N1", "text": "SECRET RATIONALE"}])
    with pytest.raises(runner.LeakError):
        runner.build_requests(case, None, 8000, runner.CONDITIONS)


def test_heldout_requests_contain_no_gold_text():
    """Builds (does not send) every held-out request and checks for leaks."""
    for case in runner.load_cases(ROOT / "datasets" / "heldout.json"):
        runner.build_requests(case, None, 8000, runner.CONDITIONS)


def test_budget_stops_before_overspending():
    # Sonnet worst case per call ≈ $0.08 (8000 output tokens); each mocked call actually costs $0.014.
    limit = Decimal("0.10")
    provider, res = run([SHORT, ABSTAIN], models=["claude-sonnet-5-5"], max_cost_usd=limit)
    assert res["stopped_early"]
    assert 0 < len(provider.requests) < 4
    # Invariant: before every call, spent-so-far + that call's worst case fit inside the limit.
    spent = Decimal(0)
    for req, rec in zip(provider.requests, [r for r in res["records"] if r["called"]]):
        assert spent + runner.worst_case_cost("claude-sonnet-5-5", req) <= limit
        spent += Decimal(rec["cost_usd"])
    assert Decimal(res["spent_usd"]) == spent <= limit


def test_zero_budget_makes_no_calls():
    provider, res = run([SHORT], max_cost_usd=Decimal("0"))
    assert provider.requests == [] and res["stopped_early"]


def test_api_error_recorded_and_run_continues():
    provider, res = run([SHORT, ABSTAIN], provider=FakeProvider(fail_on="leche"))
    errors = [r for r in res["records"] if r["error"]]
    assert len(errors) == 2  # both conditions of SHORT
    assert all("ConnectionError" in r["error"] for r in errors)
    assert len(res["records"]) == 4


def test_truncated_response_still_charged():
    _, res = run([SHORT], provider=FakeProvider(stop_reason="max_tokens"), conditions=("pipeline",))
    rec = res["records"][0]
    assert rec["error"] and Decimal(rec["cost_usd"]) > 0
    assert rec["scores"]["pipeline_validated"]["abstained"]


def test_explicit_effort_is_sent():
    provider, _ = run([SHORT], effort="low")
    assert all(r.effort == "low" for r in provider.requests)


def test_estimate_is_offline_and_bounded():
    cases = runner.load_cases(ROOT / "datasets" / "heldout.json")
    est = runner.estimate(cases, ["claude-haiku-5-5"], None, runner.CONDITIONS, 8000)
    row = est["rows"][0]
    assert row["calls"] == 33  # 17 baseline + 16 pipeline (one balanced case skips the pipeline call)
    assert Decimal(row["expected_usd"]) < Decimal(row["worst_case_usd"])


def test_main_dry_run_never_creates_provider(capsys):
    def boom(model):
        raise AssertionError("provider must not be created in a dry run")
    assert runner.main(["--dataset", str(ROOT / "datasets" / "heldout.json")], provider_factory=boom) == 0
    assert "No model calls were made" in capsys.readouterr().out


def test_main_live_with_mock_writes_report(tmp_path, capsys):
    dataset = tmp_path / "mini.json"
    dataset.write_text(json.dumps({"cases": [SHORT, ABSTAIN]}), encoding="utf-8")
    assert runner.main(["--dataset", str(dataset), "--live", "--out", str(tmp_path / "out")],
                       provider_factory=FakeProvider) == 0
    run_dir = next((tmp_path / "out").iterdir())
    assert {p.name for p in run_dir.iterdir()} == {"records.jsonl", "summary.json", "summary.md"}
    assert len((run_dir / "records.jsonl").read_text().splitlines()) == 4
    assert "pipeline_validated" in (run_dir / "summary.md").read_text()


def test_casescore_roundtrip():
    s = score_case([], [])
    from dataclasses import asdict
    assert CaseScore(**asdict(s)) == s


def test_local_model_costs_nothing_and_budget_never_blocks_it():
    provider, res = run([SHORT, ABSTAIN], models=("qwen2.5:7b",), max_cost_usd=Decimal("0"))
    assert len(provider.requests) == 4 and res["stopped_early"] is None
    assert Decimal(res["spent_usd"]) == 0
    assert all(r["provider"] == "fake" and r["model"] == "qwen2.5:7b" for r in res["records"])


# ------------------------------------------------------------------ agent condition

class AgentScript(FakeProvider):
    """Pipeline requests: answered like FakeProvider. Agent turns: search notes, then finalize per `mode`."""

    def __init__(self, mode="good", model="qwen2.5:7b"):
        super().__init__(model)
        self.mode = mode

    def complete(self, req):
        from providers import Completion
        if "action" not in req.schema["properties"]:
            return super().complete(req)
        self.requests.append(req)
        if self.mode == "broken":
            return Completion("not json", "end", 50, 5, self.name, self.model, {})
        if not req.history:
            action = {"action": "search_shift_notes", "query": ""}
        elif self.mode == "abstain":
            action = {"action": "finalize_investigation", "explanations": [], "abstain_reason": "insuficiente"}
        else:
            amount = "185.00" if "leche" in "".join(m["content"] for m in req.history) + req.user else "75.00"
            action = {"action": "finalize_investigation",
                      "explanations": [cause("unrecorded_cash_expense", amount, ["N1"])]}
        return Completion(json.dumps(action), "end", 50, 5, self.name, self.model, {})


def agent_records(cases, mode):
    res = runner.run_evaluation([AgentScript(mode)], cases, conditions=("pipeline", "agent"), max_cost_usd=Decimal(0))
    return {(r["case_id"], r["condition"]): r for r in res["records"]}, res


def test_agent_success_scored_agent_only_and_with_fallback():
    recs, res = agent_records([SHORT, ABSTAIN, BALANCED], "good")
    a = recs[("t-short-secret-id", "agent")]
    assert a["status"] == "finalized" and a["scores"]["agent_validated"]["exact"] and not a["fallback_used"]
    assert a["gold_evidence_coverage"] == 1.0 and a["tool_counts"] == {"search_shift_notes": 1, "finalize_investigation": 1}
    assert a["trace"][0]["result"]["results"][0]["id"] == "N1"  # the real tool result is preserved
    b = recs[("t-abstain", "agent")]  # invents $75 from "Todo normal." → validator rejects it
    assert b["predictions_raw"] and not b["predictions_validated"] and b["scores"]["agent_validated"]["exact"]
    assert recs[("t-balanced", "agent")]["status"] == "no_discrepancy" and not recs[("t-balanced", "agent")]["called"]
    beh = res["summary"]["qwen2.5:7b"]["agent_behaviour"]
    assert beh["status"] == {"finalized": 2, "abstained": 0, "failed": 0, "no_discrepancy": 1}


def test_abstention_is_not_a_failure_and_gets_no_fallback():
    recs, res = agent_records([SHORT], "abstain")
    a = recs[("t-short-secret-id", "agent")]
    assert a["status"] == "abstained" and not a["fallback_used"]
    assert not a["scores"]["agent_with_fallback"]["exact"]  # abstaining on a real cause stays wrong
    assert res["summary"]["qwen2.5:7b"]["agent_behaviour"]["failure_reasons"] == {}


def test_failure_uses_pipeline_only_in_fallback_variant():
    recs, res = agent_records([SHORT], "broken")
    a = recs[("t-short-secret-id", "agent")]
    assert a["status"] == "failed" and a["failure_reason"] == "invalid_output" and a["fallback_used"]
    assert not a["scores"]["agent_validated"]["exact"]   # agent-only: failure counts as nothing explained
    assert a["scores"]["agent_with_fallback"]["exact"]   # fallback: pipeline's correct answer
    beh = res["summary"]["qwen2.5:7b"]["agent_behaviour"]
    assert beh["failure_reasons"] == {"invalid_output": 1} and beh["fallback_used"] == 1


def test_every_agent_turn_is_leak_checked():
    provider = AgentScript("good")
    runner.run_evaluation([provider], [SHORT], conditions=("agent",), max_cost_usd=Decimal(0))
    from dataclasses import asdict
    blob = json.dumps([asdict(r) for r in provider.requests], ensure_ascii=False)
    for secret in ("t-short-secret-id", "SECRET DESCRIPTION", "SECRET RATIONALE"):
        assert secret not in blob


def test_agent_refuses_paid_models():
    with pytest.raises(ValueError, match="free local"):
        runner.run_evaluation([AgentScript("good", model="claude-haiku-5-5")], [SHORT], conditions=("agent",),
                              max_cost_usd=Decimal(5))


def test_v2_dataset_runs_end_to_end_with_fakes():
    cases = runner.load_cases(ROOT / "datasets" / "heldout_v2.json")
    res = runner.run_evaluation([AgentScript("good")], cases, conditions=("pipeline", "baseline", "agent"),
                                max_cost_usd=Decimal(0))
    assert len(res["records"]) == 3 * len(cases)
    assert all(r["error"] is None for r in res["records"])
