"""Unit tests for reconcile.py: the deterministic money logic.

Expected values are written out by hand (worked arithmetic in comments), never
recomputed with the same formula, so a formula bug cannot hide itself.
"""
from decimal import Decimal

import pytest

from reconcile import (
    CloseoutError,
    Status,
    parse_closeout,
    reconcile_dict,
    to_money,
)

D = Decimal


def base(**overrides):
    data = {
        "opening_float": "1000.00",
        "total_sales": "8450.00",
        "card_payments": "5200.00",
        "expenses": [],
        "counted_cash": "4250.00",
        "next_float": "1000.00",
    }
    data.update(overrides)
    return data


# ---------- core arithmetic ----------

def test_balanced_closeout():
    r = reconcile_dict(base())
    # 8450 - 5200 = 3250 cash sales; 1000 + 3250 = 4250 expected
    assert r.cash_sales == D("3250.00")
    assert r.expected_cash == D("4250.00")
    assert r.variance == D("0.00")
    assert r.status is Status.BALANCED
    assert r.float_retained == D("1000.00")
    assert r.envelope_amount == D("3250.00")
    assert r.float_shortfall == D("0.00")


def test_shortage_with_recorded_expense():
    r = reconcile_dict(base(
        total_sales="7900.00", card_payments="4300.00",
        expenses=[{"id": "E1", "description": "Hielo", "amount": "80.00", "receipt_ref": "R-101"}],
        counted_cash="4335.00",
    ))
    # 1000 + (7900 - 4300) - 80 = 4520 expected; 4335 - 4520 = -185
    assert r.total_expenses == D("80.00")
    assert r.expected_cash == D("4520.00")
    assert r.variance == D("-185.00")
    assert r.status is Status.SHORTAGE
    assert r.discrepancy == D("185.00")
    assert r.envelope_amount == D("3335.00")


def test_overage():
    r = reconcile_dict(base(total_sales="6200.00", card_payments="3900.00", counted_cash="3420.00"))
    # 1000 + 2300 = 3300 expected; 3420 - 3300 = +120
    assert r.variance == D("120.00")
    assert r.status is Status.OVERAGE
    assert r.envelope_amount == D("2420.00")


def test_centavos_are_exact():
    r = reconcile_dict(base(total_sales="0.30", card_payments="0.10", opening_float="0.00",
                            next_float="0.00", counted_cash="0.20"))
    # Classic float trap: 0.3 - 0.1 = 0.19999999999999998 as floats. Decimal gives 0.20.
    assert r.cash_sales == D("0.20")
    assert r.status is Status.BALANCED


def test_float_inputs_from_ui_are_converted_safely():
    r = reconcile_dict(base(total_sales=8450.1, card_payments=5200.0, counted_cash=4250.1))
    assert r.expected_cash == D("4250.10")
    assert r.status is Status.BALANCED


def test_defaults_to_1000_float_when_omitted():
    data = base()
    del data["opening_float"], data["next_float"]
    r = reconcile_dict(data)
    assert r.closeout.opening_float == D("1000.00")
    assert r.closeout.next_float == D("1000.00")


def test_configurable_next_float():
    r = reconcile_dict(base(next_float="1500.00"))
    assert r.float_retained == D("1500.00")
    assert r.envelope_amount == D("2750.00")  # 4250 - 1500


# ---------- insufficient cash for the float ----------

def test_insufficient_cash_to_replenish_float():
    r = reconcile_dict(base(
        total_sales="1800.00", card_payments="1500.00",
        expenses=[{"id": "E1", "description": "Leche y pan", "amount": "450.00"}],
        counted_cash="850.00",
    ))
    # 1000 + 300 - 450 = 850 expected, counted 850 → balanced, but < 1000 float
    assert r.status is Status.BALANCED
    assert r.float_retained == D("850.00")
    assert r.envelope_amount == D("0.00")
    assert r.float_shortfall == D("150.00")
    assert r.float_insufficient


def test_exactly_enough_for_float():
    r = reconcile_dict(base(total_sales="0", card_payments="0", counted_cash="1000.00"))
    assert r.envelope_amount == D("0.00")
    assert r.float_shortfall == D("0.00")
    assert not r.float_insufficient


def test_zero_counted_cash():
    r = reconcile_dict(base(counted_cash="0"))
    assert r.variance == D("-4250.00")
    assert r.float_shortfall == D("1000.00")
    assert r.envelope_amount == D("0.00")


# ---------- invalid input ----------

@pytest.mark.parametrize("bad", [
    "-1", -1, "NaN", "nan", "Infinity", float("nan"), float("inf"), True, None,
    "abc", "1e3", "1,000.00", "12.345", 12.345, "", " ", [], {},
])
def test_to_money_rejects(bad):
    with pytest.raises(CloseoutError):
        to_money(bad, "Monto")


@pytest.mark.parametrize("good,expected", [
    ("1250.50", "1250.50"), (1250, "1250.00"), (D("3.1"), "3.10"), (0.1, "0.10"), (" 7 ", "7.00"), (-0.0, "0.00"),
])
def test_to_money_accepts(good, expected):
    assert to_money(good, "Monto") == D(expected)


def test_card_payments_cannot_exceed_total_sales():
    with pytest.raises(CloseoutError, match="tarjeta"):
        parse_closeout(base(total_sales="1000", card_payments="1200"))


def test_expenses_cannot_exceed_available_cash():
    with pytest.raises(CloseoutError, match="superan el efectivo"):
        parse_closeout(base(total_sales="100", card_payments="100",
                            expenses=[{"id": "E1", "description": "Gas", "amount": "1500"}]))


def test_missing_required_field():
    data = base()
    del data["counted_cash"]
    with pytest.raises(CloseoutError, match="Efectivo contado"):
        parse_closeout(data)


def test_reports_all_errors_at_once():
    with pytest.raises(CloseoutError) as exc:
        parse_closeout(base(total_sales="-5", counted_cash="NaN", next_float="abc"))
    assert len(exc.value.errors) == 3


def test_not_a_dict():
    with pytest.raises(CloseoutError):
        parse_closeout([1, 2, 3])


def test_expense_must_be_positive():
    with pytest.raises(CloseoutError, match="mayor que cero"):
        parse_closeout(base(expenses=[{"id": "E1", "description": "Leche", "amount": "0"}]))


def test_duplicate_expense_ids_rejected():
    with pytest.raises(CloseoutError, match="repetido"):
        parse_closeout(base(expenses=[
            {"id": "E1", "description": "Leche", "amount": "50"},
            {"id": "E1", "description": "Pan", "amount": "60"},
        ]))


def test_same_receipt_on_two_expenses_rejected():
    with pytest.raises(CloseoutError, match="gasto duplicado"):
        parse_closeout(base(expenses=[
            {"id": "E1", "description": "Leche", "amount": "50", "receipt_ref": "R-9"},
            {"id": "E2", "description": "Leche", "amount": "50", "receipt_ref": "R-9"},
        ]))


def test_expense_missing_description_rejected():
    with pytest.raises(CloseoutError, match="descripción"):
        parse_closeout(base(expenses=[{"id": "E1", "amount": "50"}]))


def test_same_description_and_amount_is_warning_not_error():
    r = reconcile_dict(base(
        expenses=[
            {"id": "E1", "description": "Leche", "amount": "50"},
            {"id": "E2", "description": "leche", "amount": "50"},
        ],
        counted_cash="4150.00",
    ))
    assert r.status is Status.BALANCED
    assert len(r.warnings) == 1 and "duplicado" in r.warnings[0]
