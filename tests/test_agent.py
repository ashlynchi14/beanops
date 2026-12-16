"""Agent loop and tools with a scripted fake model. No network, no cost."""
import json
from decimal import Decimal

import pytest

import agent
from agent import ACTIONS, AgentContext, build_context, opening_message, run_agent
from investigate import parse_evidence
from providers import Completion, ProviderError
from reconcile import reconcile_dict
from transactions import review_csv

NOTES = [
    {"id": "N1", "text": "Compré leche $185 con efectivo de la caja", "amount": "185", "method": "efectivo"},
    {"id": "N2", "text": "Barrí la terraza"},
]


def ctx(counted="4415.00", notes=NOTES, review=None, expenses=()):
    recon = reconcile_dict({"opening_float": "1000", "total_sales": "7900", "card_payments": "4300",
                            "expenses": list(expenses), "counted_cash": counted})
    extra = review.evidence() if review else []
    return build_context(recon, parse_evidence(notes + extra, recon), review)


class Script:
    """Fake provider: replies with the scripted texts in order and records every request."""
    name, model = "fake", "qwen2.5:7b"

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def complete(self, req):
        self.requests.append(req)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        text = r if isinstance(r, str) else json.dumps(r)
        return Completion(text, "end", 100, 20, "fake", self.model, {})


EXPL = {"evidence_ids": ["N1"], "category": "unrecorded_cash_expense", "amount": "185.00", "explanation": "leche"}


def test_happy_path_trace_contains_real_tool_results():
    c = ctx()
    p = Script({"action": "search_shift_notes", "query": "leche"},
               {"action": "finalize_investigation", "explanations": [EXPL]})
    run = run_agent(p, c)
    assert run.status == "finalized" and not run.failed
    assert [a.hypothesis.amount for a in run.result.accepted] == [Decimal("185.00")]
    first = run.steps[0]
    assert first.action == "search_shift_notes" and first.result["results"][0]["id"] == "N1"
    assert run.seen_ids == {"N1"}
    # the second request carries the first turn as history and the real tool result as the new message
    second = p.requests[1]
    assert len(second.history) == 2 and second.user.startswith("RESULT ") and "Compré leche" in second.user


def test_opening_message_reveals_no_evidence():
    msg = opening_message(ctx())
    assert "leche" not in msg and "N1" not in msg and '"shift_notes": 2' in msg


def test_abstention_is_distinct_from_failure():
    run = run_agent(Script({"action": "finalize_investigation", "explanations": [], "abstain_reason": "sin evidencia"}), ctx())
    assert run.status == "abstained" and run.abstain_reason == "sin evidencia" and not run.failed
    assert run.result.unresolved == Decimal("185.00")


def test_citing_unretrieved_evidence_is_rejected():
    run = run_agent(Script({"action": "finalize_investigation", "explanations": [EXPL]}), ctx())
    assert not run.result.accepted
    assert run.result.rejected[0].reasons[0].code.value == "not_retrieved"


def test_one_invalid_reply_is_retried():
    run = run_agent(Script("not json", {"action": "finalize_investigation", "explanations": []}), ctx())
    assert run.status == "abstained" and run.steps[0].note == "invalid_output"


def test_two_invalid_replies_fail():
    run = run_agent(Script("nope", {"action": "drop_tables"}), ctx())
    assert run.failed and run.failure_reason == "invalid_output"
    assert run.result.unresolved == Decimal("185.00") and not run.result.accepted


def test_repeated_calls_force_finalize_only():
    same = {"action": "search_shift_notes", "query": "x"}
    p = Script(same, same, same, {"action": "finalize_investigation", "explanations": []})
    run = run_agent(p, ctx())
    assert [s.note for s in run.steps] == [None, "repeat", "repeat", "forced_final"]
    assert p.requests[-1].schema["properties"]["action"]["enum"] == ["finalize_investigation"]
    assert run.status == "abstained"


def test_max_steps_forces_final_then_fails_if_ignored():
    p = Script(*[{"action": "search_shift_notes", "query": f"q{i}"} for i in range(3)])
    run = run_agent(p, ctx(), max_steps=3)
    assert p.requests[-1].schema["properties"]["action"]["enum"] == ["finalize_investigation"]
    assert run.failed and run.failure_reason == "max_steps"


def test_timeout_fails_without_further_calls():
    t = iter([0, 0, 1, 200, 200, 200])
    p = Script({"action": "search_shift_notes", "query": ""}, {"action": "finalize_investigation", "explanations": []})
    run = run_agent(p, ctx(), time_budget_s=120, clock=lambda: next(t))
    assert run.failed and run.failure_reason == "timeout" and len(p.requests) == 1


def test_provider_error_fails_cleanly():
    run = run_agent(Script(ProviderError("down")), ctx())
    assert run.failed and run.failure_reason.startswith("provider_error")


def test_balanced_never_calls_model():
    p = Script()
    run = run_agent(p, ctx(counted="4600.00"))
    assert run.status == "no_discrepancy" and p.requests == []


def test_clarification_is_recorded_and_run_continues():
    p = Script({"action": "request_clarification", "question": "¿De qué fue el gasto de $185?"},
               {"action": "finalize_investigation", "explanations": [], "abstain_reason": "falta confirmar"})
    run = run_agent(p, ctx())
    assert run.questions == ("¿De qué fue el gasto de $185?",) and run.status == "abstained"


def test_compare_transactions_reveals_findings_and_receipts_are_not_citable():
    rev = review_csv("folio,hora,total,metodo,estado\nF1,10:00,185.00,transferencia,pagada\n",
                     "id,hora,monto,estado\n")
    c = ctx(review=rev, expenses=[{"id": "E1", "description": "Hielo", "amount": "40", "receipt_ref": "R-1"}])
    res, revealed = agent.tool_compare_transactions(c, {})
    assert revealed == {"T1"} and res["mismatches"][0]["method"] == "transferencia"
    res, revealed = agent.tool_search_receipts(c, {"query": "hielo"})
    assert revealed == set() and res["results"][0]["id"] == "E1" and "ALREADY RECORDED" in res["note"]


def test_no_transaction_data_is_explicit():
    res, revealed = agent.tool_compare_transactions(ctx(), {})
    assert res["available"] is False and revealed == set()


def test_search_by_amount_and_accent_insensitive():
    c = ctx()
    assert agent.tool_search_shift_notes(c, {"query": "185"})[1] == {"N1"}
    assert agent.tool_search_shift_notes(c, {"query": "COMPRE"})[1] == {"N1"}
    assert agent.tool_search_shift_notes(c, {"query": ""})[1] == {"N1", "N2"}


def test_check_contradictions_reports_reversal():
    notes = [{"id": "N1", "text": "Di $100 de cambio de más", "amount": "100", "method": "efectivo"},
             {"id": "N2", "text": "El cliente me devolvió los $100", "amount": "100", "method": "efectivo"}]
    res, _ = agent.tool_check_contradictions(ctx(notes=notes), {"evidence_ids": ["N1", "N9"]})
    assert res["reversed"] == [{"id": "N1", "amount": "100.00", "reversed_by": ["N2"]}]
    assert res["unknown_ids"] == ["N9"]


def test_remaining_gap_shows_code_verdicts():
    c = ctx()
    bad = {**EXPL, "category": "unrecorded_cash_sale"}
    res, _ = agent.tool_calculate_remaining_gap(c, {"explanations": [EXPL, bad]}, seen={"N1"})
    assert res["proposals"][0]["accepted"] is True
    assert res["proposals"][1]["accepted"] is False and "wrong_direction" in res["proposals"][1]["reasons"][0]
    res, _ = agent.tool_calculate_remaining_gap(c, {"explanations": [EXPL]}, seen={"N1"})
    assert res["proposals"][0]["accepted"] is True and res["unresolved_if_final"] == "0.00"


def test_every_action_has_a_tool():
    for name in ACTIONS[:-1]:
        agent.run_tool(name, ctx(), {}, set(), [])


def test_agent_reuses_single_call_rules_verbatim():
    from investigate import SYSTEM_PROMPT
    assert SYSTEM_PROMPT[SYSTEM_PROMPT.index("Rules:"):] in agent.AGENT_SYSTEM


def _script():
    return ({"action": "search_shift_notes", "query": "leche"},
            {"action": "search_shift_notes", "query": "leche"},  # repeat
            "not json",  # invalid output, then recovers
            {"action": "finalize_investigation", "explanations": [EXPL]})


def test_on_step_streams_exactly_the_recorded_steps_without_changing_the_run():
    ticks = iter(range(1000))
    clock = lambda: next(ticks) * 0.5  # deterministic clock so both runs can be compared field by field
    plain = run_agent(Script(*_script()), ctx(), clock=clock)
    ticks = iter(range(1000))
    seen = []
    observed = run_agent(Script(*_script()), ctx(), clock=clock, on_step=seen.append)
    assert observed == plain  # identical AgentRun: the callback is observe-only
    assert tuple(seen) == observed.steps  # every step, in order, the same objects that are stored
    assert [s.note for s in seen] == [None, "repeat", "invalid_output", None]


def test_on_step_is_not_called_when_no_model_turn_happens():
    seen = []
    run = run_agent(Script(), ctx(counted="4600.00"), on_step=seen.append)
    assert run.status == "no_discrepancy" and seen == []
