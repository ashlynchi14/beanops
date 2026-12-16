"""Deterministic cash reconciliation for a café closing shift.

This module contains no AI and no user interface. Every number the owner sees
comes from here, so it is small, strict and fully unit-tested.

Workflow modelled (Mexico City specialty café):
    cash_sales    = total_sales (tablet) - card_payments (Clip)
    expected_cash = opening_float + cash_sales - recorded cash expenses
    variance      = counted_cash - expected_cash
                    (negative = shortage / faltante, positive = overage / sobrante)
    The counted cash is then split into the next shift's float and the owner's
    envelope. If there is not enough cash to rebuild the float, that is reported
    explicitly instead of producing a negative envelope.

All money is Decimal, quantized to centavos. Floats are never used for
arithmetic. User-facing error messages are in Spanish because they are shown
to café employees; code and comments are in English.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Any, Iterable

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
DEFAULT_OPENING_FLOAT = Decimal("1000.00")
DEFAULT_NEXT_FLOAT = Decimal("1000.00")
# Sanity ceiling: a single café shift will never handle 10 million pesos.
# Anything larger is almost certainly a typing error (extra zeros).
MAX_AMOUNT = Decimal("10000000.00")

_PLAIN_DECIMAL = re.compile(r"^\d+(\.\d{1,2})?$")

FIELD_LABELS = {
    "opening_float": "Fondo inicial",
    "total_sales": "Ventas totales (tablet)",
    "card_payments": "Pagos con tarjeta (Clip)",
    "counted_cash": "Efectivo contado al cierre",
    "next_float": "Fondo para el siguiente turno",
}


class CloseoutError(ValueError):
    """Raised when closeout input is invalid. Holds every problem found, not just the first."""

    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


class Status(str, Enum):
    BALANCED = "balanced"
    SHORTAGE = "shortage"
    OVERAGE = "overage"


@dataclass(frozen=True)
class Expense:
    """A cash expense paid from the register and recorded during the shift."""

    id: str
    description: str
    amount: Decimal
    receipt_ref: str | None = None


@dataclass(frozen=True)
class Closeout:
    """Validated input for one closing shift."""

    total_sales: Decimal
    card_payments: Decimal
    counted_cash: Decimal
    expenses: tuple[Expense, ...] = ()
    opening_float: Decimal = DEFAULT_OPENING_FLOAT
    next_float: Decimal = DEFAULT_NEXT_FLOAT


@dataclass(frozen=True)
class Reconciliation:
    """Every derived figure for a closeout. Produced only by reconcile()."""

    closeout: Closeout
    cash_sales: Decimal
    total_expenses: Decimal
    expected_cash: Decimal
    variance: Decimal  # counted - expected; negative = shortage
    status: Status
    float_retained: Decimal  # cash physically left in the drawer for next shift
    envelope_amount: Decimal  # cash that goes to the owner's envelope
    float_shortfall: Decimal  # how much the next float is missing (0 if fully covered)
    warnings: tuple[str, ...] = field(default=())

    @property
    def discrepancy(self) -> Decimal:
        """Size of the variance, always >= 0."""
        return abs(self.variance)

    @property
    def float_insufficient(self) -> bool:
        return self.float_shortfall > 0


def to_money(value: Any, label: str, *, positive: bool = False) -> Decimal:
    """Convert one input value to a Decimal amount in pesos, or raise CloseoutError.

    Accepted: int, Decimal, plain decimal strings like "1250.50", and floats
    (Streamlit number inputs return floats; they are converted through str()
    so binary rounding noise never reaches the arithmetic).
    Rejected: booleans, NaN/Infinity, negatives, more than 2 decimal places,
    scientific notation, thousands separators, absurdly large values.
    """
    if isinstance(value, bool) or value is None:
        raise CloseoutError([f"{label}: falta el monto o no es un número."])
    if isinstance(value, Decimal):
        amount = value
    elif isinstance(value, int):
        amount = Decimal(value)
    elif isinstance(value, float):
        amount = Decimal(str(value))
    elif isinstance(value, str):
        text = value.strip()
        if text.startswith("-"):
            raise CloseoutError([f"{label}: el monto no puede ser negativo."])
        if not _PLAIN_DECIMAL.match(text):
            raise CloseoutError([f"{label}: '{value}' no es un monto válido (use por ejemplo 1250.50)."])
        amount = Decimal(text)
    else:
        raise CloseoutError([f"{label}: tipo de dato no válido."])

    try:
        if not amount.is_finite():
            raise CloseoutError([f"{label}: el monto debe ser un número finito."])
        if amount < 0:
            raise CloseoutError([f"{label}: el monto no puede ser negativo."])
        if amount != amount.quantize(CENT):
            raise CloseoutError([f"{label}: máximo dos decimales (centavos)."])
    except InvalidOperation:
        raise CloseoutError([f"{label}: monto no válido."]) from None
    if amount > MAX_AMOUNT:
        raise CloseoutError([f"{label}: el monto es demasiado grande; revise si hay ceros de más."])
    if positive and amount == 0:
        raise CloseoutError([f"{label}: el monto debe ser mayor que cero."])
    amount = amount.quantize(CENT)
    return ZERO if amount == 0 else amount  # normalizes -0.00


def _collect(errors: list[str], fn, *args, **kwargs):
    """Run a validator, appending its errors instead of stopping at the first one."""
    try:
        return fn(*args, **kwargs)
    except CloseoutError as exc:
        errors.extend(exc.errors)
        return None


def _parse_expenses(raw: Any, errors: list[str]) -> tuple[Expense, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        errors.append("Gastos: debe ser una lista.")
        return ()
    expenses: list[Expense] = []
    seen_ids: set[str] = set()
    seen_receipts: dict[str, str] = {}
    for index, item in enumerate(raw, start=1):
        where = f"Gasto #{index}"
        if not isinstance(item, dict):
            errors.append(f"{where}: formato no válido.")
            continue
        expense_id = str(item.get("id") or "").strip()
        description = str(item.get("description") or "").strip()
        receipt = str(item.get("receipt_ref") or "").strip() or None
        if not expense_id:
            errors.append(f"{where}: falta el identificador.")
        elif expense_id in seen_ids:
            errors.append(f"{where}: el identificador '{expense_id}' está repetido.")
        if not description:
            errors.append(f"{where}: falta la descripción.")
        amount = _collect(errors, to_money, item.get("amount"), f"{where} ({description or 'sin descripción'})", positive=True)
        if receipt is not None:
            if receipt in seen_receipts:
                # The same physical receipt cannot pay for two expenses.
                errors.append(
                    f"{where}: el recibo '{receipt}' ya se usó en el gasto '{seen_receipts[receipt]}' (gasto duplicado)."
                )
            else:
                seen_receipts[receipt] = expense_id or where
        if expense_id:
            seen_ids.add(expense_id)
        if expense_id and description and amount is not None:
            expenses.append(Expense(expense_id, description, amount, receipt))
    return tuple(expenses)


def parse_closeout(data: Any) -> Closeout:
    """Validate raw input (e.g. from JSON or the UI) and build a Closeout.

    Raises CloseoutError listing every problem found.
    """
    if not isinstance(data, dict):
        raise CloseoutError(["El cierre debe ser un objeto con campos (JSON)."])
    errors: list[str] = []

    def money(key: str, default: Decimal | None = None) -> Decimal | None:
        value = data.get(key, default)
        return _collect(errors, to_money, value, FIELD_LABELS[key])

    opening = money("opening_float", DEFAULT_OPENING_FLOAT)
    total_sales = money("total_sales")
    card = money("card_payments")
    counted = money("counted_cash")
    next_float = money("next_float", DEFAULT_NEXT_FLOAT)
    expenses = _parse_expenses(data.get("expenses", []), errors)

    if total_sales is not None and card is not None and card > total_sales:
        errors.append(
            f"Los pagos con tarjeta (${card:,.2f}) no pueden ser mayores que las ventas totales (${total_sales:,.2f})."
        )
    if not errors:
        available = opening + (total_sales - card)
        spent = sum((e.amount for e in expenses), ZERO)
        if spent > available:
            errors.append(
                f"Los gastos registrados (${spent:,.2f}) superan el efectivo disponible en caja "
                f"(${available:,.2f}). Revise los montos."
            )
    if errors:
        raise CloseoutError(errors)
    return Closeout(
        total_sales=total_sales,
        card_payments=card,
        counted_cash=counted,
        expenses=expenses,
        opening_float=opening,
        next_float=next_float,
    )


def _duplicate_warnings(expenses: Iterable[Expense]) -> list[str]:
    """Same description and amount twice is allowed (two milk runs happen) but flagged."""
    seen: dict[tuple[str, Decimal], str] = {}
    warnings = []
    for e in expenses:
        key = (e.description.casefold(), e.amount)
        if key in seen:
            warnings.append(
                f"Posible gasto duplicado: '{e.id}' y '{seen[key]}' tienen la misma descripción y monto (${e.amount:,.2f})."
            )
        else:
            seen[key] = e.id
    return warnings


def reconcile(closeout: Closeout) -> Reconciliation:
    """Compute every derived figure. Pure function: same input, same output."""
    cash_sales = closeout.total_sales - closeout.card_payments
    total_expenses = sum((e.amount for e in closeout.expenses), ZERO)
    expected = closeout.opening_float + cash_sales - total_expenses
    variance = closeout.counted_cash - expected
    if variance == 0:
        status = Status.BALANCED
    elif variance < 0:
        status = Status.SHORTAGE
    else:
        status = Status.OVERAGE

    # Split the physical cash. The float is rebuilt first; only the remainder
    # goes to the owner. Never produce a negative envelope.
    if closeout.counted_cash >= closeout.next_float:
        float_retained = closeout.next_float
        envelope = closeout.counted_cash - closeout.next_float
        shortfall = ZERO
    else:
        float_retained = closeout.counted_cash
        envelope = ZERO
        shortfall = closeout.next_float - closeout.counted_cash

    return Reconciliation(
        closeout=closeout,
        cash_sales=cash_sales,
        total_expenses=total_expenses,
        expected_cash=expected,
        variance=variance,
        status=status,
        float_retained=float_retained,
        envelope_amount=envelope,
        float_shortfall=shortfall,
        warnings=tuple(_duplicate_warnings(closeout.expenses)),
    )


def reconcile_dict(data: Any) -> Reconciliation:
    """Convenience: validate raw input and reconcile in one step."""
    return reconcile(parse_closeout(data))
