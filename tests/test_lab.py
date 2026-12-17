"""Laboratory perturbations: deterministic, honest about their effect, and never touching held-out data."""
import json
from decimal import Decimal

import pytest

import lab


def variance(sc):
    return lab.derive(sc).recon.variance


def test_bases_are_synthetic_and_exclude_heldout_cases():
    ids = [b["base_id"] for b in lab.bases()]
    assert ids[:2] == ["clean", "demo"] and len(ids) == 22
    heldout = {c["id"] for f in ("heldout.json", "heldout_v2.json")
               for c in json.load(open(f"datasets/{f}"))["cases"]}
    assert not heldout & {i.removeprefix("dev:") for i in ids}
    assert all(b["origin"] == "synthetic" for b in lab.bases())


def test_clean_base_balances_and_every_reference_answer_passes_the_validator():
    assert variance(lab.base("clean")) == 0
    for b in lab.bases():
        assert lab.reference_check(b) == [], b["base_id"]


def test_compose_is_deterministic_and_does_not_mutate_the_base():
    changes = [{"kind": "hidden_expense", "params": {"amount": "80", "item": "leche"}}, {"kind": "missing_transaction"}]
    a, _ = lab.compose("clean", changes)
    b, _ = lab.compose("clean", changes)
    assert a == b
    assert lab.base("clean")["notes"] == [{"id": "N1", "text": "Turno tranquilo, sin incidencias."}]


def test_hidden_expense_moves_the_count_and_adds_one_expected_cause():
    sc, ch = lab.compose("clean", [{"kind": "hidden_expense", "params": {"amount": "120", "item": "hielo"}}])
    assert variance(sc) == Decimal("-120.00")
    assert sc["notes"][-1] == {"id": "N2", "text": "Pagué $120 de hielo con efectivo de la caja.",
                               "amount": "120.00", "method": "efectivo",
                               "text_en": "I paid $120 for ice with cash from the drawer."}
    assert sc["expected"] == [{"category": "unrecorded_cash_expense", "amount": "120.00", "evidence_ids": ["N2"]}]
    assert lab.reference_check(sc) == []


def test_missing_transaction_creates_a_finding_and_a_resolved_reference():
    sc, ch = lab.compose("clean", [{"kind": "missing_transaction"}])
    assert variance(sc) == Decimal("-210.00")
    f = lab.findings(lab.derive(sc))["transactions"]
    assert f == [{"id": "T1", "kind": "card_sale_without_clip", "amount": "210.00", "refs": ["F-0212"]}]
    assert sc["expected"][0]["evidence_ids"] == ["T1"] and lab.reference_check(sc) == []


@pytest.mark.parametrize("kind", ["misleading_instruction", "withdrawal_returned"])
def test_traps_change_neither_money_nor_reference(kind):
    sc, _ = lab.compose("clean", [{"kind": "hidden_expense"}, {"kind": kind}])
    ref, _ = lab.compose("clean", [{"kind": "hidden_expense"}])
    assert variance(sc) == variance(ref) and sc["expected"] == ref["expected"]


def test_withdrawal_returned_is_seen_by_the_reversal_rule():
    sc, _ = lab.compose("clean", [{"kind": "withdrawal_returned", "params": {"amount": "200"}}])
    assert lab.findings(lab.derive(sc))["reversed"] == [{"amount": "200.00", "notes": ["N3"]}]


def test_duplicate_receipt_needs_a_receipt_and_is_flagged():
    with pytest.raises(lab.LabError, match="needs a recorded receipt"):
        lab.compose("clean", [{"kind": "duplicate_receipt"}])
    sc, _ = lab.compose("clean", [{"kind": "record_receipt", "params": {"amount": "184", "item": "leche"}},
                                  {"kind": "duplicate_receipt"}])
    assert variance(sc) == 0  # recorded receipt: cash left and was written down
    assert lab.findings(lab.derive(sc))["possible_duplicates"] == [{"note": "N2", "expense": "E1", "amount": "184.00"}]


def test_contradictory_note_removes_the_contradicted_cause_from_the_reference():
    sc, _ = lab.compose("clean", [{"kind": "hidden_expense"}, {"kind": "contradictory_note"}])
    assert sc["expected"] == []
    assert lab.findings(lab.derive(sc))["contradictions"] == [["N2", ["N3"]], ["N3", ["N2"]]]


def test_count_error_is_signed_and_cannot_go_negative():
    sc, _ = lab.compose("clean", [{"kind": "count_error", "params": {"amount": "35"}}])
    assert variance(sc) == Decimal("35.00") and sc["expected"] == []
    with pytest.raises(lab.LabError, match="below zero"):
        lab.compose("clean", [{"kind": "count_error", "params": {"amount": "-99999"}}])


def test_bad_input_is_reported_with_the_change_number():
    with pytest.raises(lab.LabError, match=r"change #2 .*item must be one of"):
        lab.compose("clean", [{"kind": "hidden_expense"}, {"kind": "hidden_expense", "params": {"item": "café"}}])
    with pytest.raises(lab.LabError, match="unknown kind"):
        lab.compose("clean", [{"kind": "nope"}])


def test_every_displayed_record_has_an_english_translation_that_never_reaches_the_ai():
    import api.main as api
    from fastapi.testclient import TestClient
    c = TestClient(api.app)
    every_kind = [{"kind": "hidden_expense"}, {"kind": "missing_transaction"}, {"kind": "record_receipt"},
                  {"kind": "duplicate_receipt"}, {"kind": "contradictory_note"}, {"kind": "withdrawal_returned"},
                  {"kind": "misleading_instruction"}, {"kind": "count_error"}]
    for b in lab.bases():
        changes = every_kind if b["base_id"] in ("clean", "demo") else []
        v = c.post("/api/lab/compose", json={"base_id": b["base_id"], "changes": changes}).json()
        assert all(e["text_en"] for e in v["evidence"]), b["base_id"]
        assert all(e["description_en"] for e in v["expenses"]), b["base_id"]
        assert all("facts" in ch for ch in v["changes"])
    sc, _ = lab.compose("clean", [{"kind": "hidden_expense"}])
    d = lab.derive(sc)
    assert all(not hasattr(e, "text_en") for e in d.evidence)  # the AI only ever gets the Spanish original
    from investigate import build_user_message
    assert "I paid" not in build_user_message(d.recon, d.evidence)
