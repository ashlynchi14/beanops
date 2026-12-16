"""Sanity checks for the synthetic fixtures in cases.json.

These tests make no API calls. They check that each fixture is internally
consistent: its expected answer adds up to the cash gap it describes.

Limitation: app.py cannot be imported (importing it runs the Streamlit UI),
so the reconciliation formula is duplicated here. Once the arithmetic is
extracted into its own module, these tests should import it instead.
"""
import json
from decimal import Decimal
from pathlib import Path

import pytest

CASES_PATH = Path(__file__).resolve().parent.parent / "cases.json"
CASES = json.loads(CASES_PATH.read_text(encoding="utf-8"))


def d(value):
    # Same conversion as app.py: go through str() so floats don't leak binary error.
    return Decimal(str(value))


def test_fixture_count():
    assert len(CASES) == 20


def test_case_ids_unique():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_expected_values_sum_to_gap(case):
    co = case["closeout"]
    expected_cash = d(co["opening"]) + d(co["cash_sales"]) - d(co["recorded_outflows"])
    gap = expected_cash - d(co["actual"])  # positive = shortage
    explained = d(case["expected_potentially_explained"])
    unresolved = d(case["expected_unresolved"])
    assert explained + unresolved == gap


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_expected_values_non_negative(case):
    assert d(case["expected_potentially_explained"]) >= 0
    assert d(case["expected_unresolved"]) >= 0


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_evidence_ids_unique_within_case(case):
    ids = [r["id"] for r in case["closeout"]["records"]]
    assert ids and len(ids) == len(set(ids))
