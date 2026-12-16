"""Run every synthetic case in datasets/dev.json through the REAL business logic.

Nothing here re-implements a formula: the test imports reconcile.py and
investigate.py and compares their output with hand-computed expectations.
'simulated_model_output' stands in for Claude so no API call is made.
"""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from investigate import parse_evidence, validate_hypotheses
from reconcile import reconcile_dict

DATA = json.loads((Path(__file__).resolve().parent.parent / "datasets" / "dev.json").read_text(encoding="utf-8"))
CASES = DATA["cases"]
IDS = [c["id"] for c in CASES]


def test_case_ids_unique():
    assert len(IDS) == len(set(IDS))


def test_fixtures_cover_required_scenarios():
    statuses = {c["expected"]["status"] for c in CASES}
    outcomes = {c["expected"]["outcome"] for c in CASES}
    assert statuses == {"balanced", "shortage", "overage"}
    assert outcomes == {"no_discrepancy", "unexplained", "partially_explained", "fully_explained"}
    assert any(len(c["expected"]["accepted"]) > 1 for c in CASES), "need a multiple-cause case"
    assert any(c["expected"]["float_shortfall"] != "0.00" for c in CASES), "need a float-shortfall case"


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_reconciliation(case):
    r = reconcile_dict(case["closeout"])
    exp = case["expected"]
    assert r.cash_sales == Decimal(exp["cash_sales"])
    assert r.expected_cash == Decimal(exp["expected_cash"])
    assert r.variance == Decimal(exp["variance"])
    assert r.status.value == exp["status"]
    assert r.float_retained == Decimal(exp["float_retained"])
    assert r.envelope_amount == Decimal(exp["envelope"])
    assert r.float_shortfall == Decimal(exp["float_shortfall"])


@pytest.mark.parametrize("case", CASES, ids=IDS)
def test_investigation(case):
    r = reconcile_dict(case["closeout"])
    evidence = parse_evidence(case["evidence"], r)
    proposals = case["simulated_model_output"]
    res = validate_hypotheses(proposals, r, evidence)
    exp = case["expected"]

    assert res.outcome.value == exp["outcome"]
    assert res.explained == Decimal(exp["explained"])
    assert res.unresolved == Decimal(exp["unresolved"])
    # Never forced to balance: explained + unresolved always equals the real gap.
    assert res.explained + res.unresolved == r.discrepancy

    accepted_idx = sorted(i for i, p in enumerate(proposals) if any(a.raw is p for a in res.accepted))
    assert accepted_idx == exp["accepted"]

    got_rejected = {
        str(i): sorted(r.code.value for r in a.reasons)
        for i, p in enumerate(proposals) for a in res.rejected if a.raw is p
    }
    want_rejected = {k: sorted(v) for k, v in exp["rejected"].items()}
    assert got_rejected == want_rejected
