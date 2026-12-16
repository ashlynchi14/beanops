from decimal import Decimal

import pytest

from cash_count import DENOMINATIONS, CountError, breakdown, count_total


def test_empty_count_is_zero():
    assert count_total({}) == Decimal("0.00")


def test_mixed_bills_and_coins_exact():
    counts = {"b500": 3, "b200": 5, "b100": 6, "b50": 6, "b20": 5, "m10": 6, "m5": 6, "m1": 10}
    assert count_total(counts) == Decimal("3600.00")


def test_fifty_cent_coins_are_exact_decimal():
    assert count_total({"m050": 3}) == Decimal("1.50")


def test_twenty_bill_and_coin_are_separate():
    assert count_total({"b20": 1, "m20": 2}) == Decimal("60.00")


def test_widget_floats_and_strings_accepted_when_whole():
    assert count_total({"b100": 2.0, "m5": "3", "m1": None, "m2": ""}) == Decimal("215.00")


@pytest.mark.parametrize("bad", [-1, 1.5, "dos", True, 10_001])
def test_invalid_piece_counts_rejected(bad):
    with pytest.raises(CountError):
        count_total({"b100": bad})


def test_unknown_denomination_rejected():
    with pytest.raises(CountError, match="desconocidas"):
        count_total({"b2000": 1})


def test_all_errors_reported_together():
    with pytest.raises(CountError) as exc:
        count_total({"b100": -1, "m5": 0.5})
    assert len(exc.value.errors) == 2


def test_breakdown_lists_nonzero_lines():
    lines = breakdown({"b100": 2, "m5": 0})
    assert [(d.key, n, sub) for d, n, sub in lines] == [("b100", 2, Decimal("200.00"))]


def test_denomination_keys_unique():
    assert len({d.key for d in DENOMINATIONS}) == len(DENOMINATIONS)
