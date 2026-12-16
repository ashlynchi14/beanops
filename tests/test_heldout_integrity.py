"""Integrity checks for the held-out set ONLY.

These check that each case is well-formed and internally consistent. They do
NOT compare BeanOps' validator against the gold labels: that comparison is the
evaluation itself and must not become a unit test we tune against.
"""
import json
from decimal import Decimal
from pathlib import Path

import pytest

from investigate import CATEGORIES, parse_evidence
from reconcile import Status, reconcile_dict

ROOT = Path(__file__).resolve().parent.parent
HELDOUT = json.loads((ROOT / "datasets" / "heldout.json").read_text(encoding="utf-8"))["cases"]
DEV = json.loads((ROOT / "datasets" / "dev.json").read_text(encoding="utf-8"))["cases"]


def test_no_overlap_with_dev():
    dev_texts = {e["text"] for c in DEV for e in c["evidence"]}
    held_texts = {e["text"] for c in HELDOUT for e in c["evidence"]}
    assert not dev_texts & held_texts
    assert not {c["id"] for c in DEV} & {c["id"] for c in HELDOUT}


def test_heldout_has_no_model_outputs_or_expected_validator_results():
    for c in HELDOUT:
        assert "simulated_model_output" not in c and "expected" not in c


@pytest.mark.parametrize("case", HELDOUT, ids=[c["id"] for c in HELDOUT])
def test_case_is_consistent(case):
    r = reconcile_dict(case["closeout"])  # raises if invalid
    evidence = parse_evidence(case["evidence"], r)
    ids = {e.id for e in evidence}
    causes = case["gold"]["causes"]
    used = [i for c in causes for i in c["evidence_ids"]]
    assert len(used) == len(set(used)), "gold causes must not share evidence"
    total = Decimal(0)
    for c in causes:
        assert c["category"] in CATEGORIES
        assert set(c["evidence_ids"]) <= ids
        assert CATEGORIES[c["category"]].effect is r.status, "gold cause must match variance direction"
        total += Decimal(c["amount"])
    assert total <= r.discrepancy
    if r.status is Status.BALANCED:
        assert not causes
    assert case["gold"]["rationale"]
