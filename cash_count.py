"""Physical cash count by denomination (Mexican pesos). Pure functions, no UI.

The calculator only helps the employee add up the drawer. The total it returns
is an ordinary counted-cash amount for reconcile.py; nothing else changes.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Mapping

MAX_PIECES = 10_000  # per denomination; more than this is almost certainly a typo


@dataclass(frozen=True)
class Denomination:
    key: str
    value: Decimal
    label: str  # Spanish, shown to staff
    kind: str  # "billete" or "moneda"


# Current Banco de México bills and the coins a café drawer actually holds.
# $20 exists as both bill and coin, so the keys carry the kind.
DENOMINATIONS: tuple[Denomination, ...] = (
    Denomination("b1000", Decimal("1000"), "Billete de $1,000", "billete"),
    Denomination("b500", Decimal("500"), "Billete de $500", "billete"),
    Denomination("b200", Decimal("200"), "Billete de $200", "billete"),
    Denomination("b100", Decimal("100"), "Billete de $100", "billete"),
    Denomination("b50", Decimal("50"), "Billete de $50", "billete"),
    Denomination("b20", Decimal("20"), "Billete de $20", "billete"),
    Denomination("m20", Decimal("20"), "Moneda de $20", "moneda"),
    Denomination("m10", Decimal("10"), "Moneda de $10", "moneda"),
    Denomination("m5", Decimal("5"), "Moneda de $5", "moneda"),
    Denomination("m2", Decimal("2"), "Moneda de $2", "moneda"),
    Denomination("m1", Decimal("1"), "Moneda de $1", "moneda"),
    Denomination("m050", Decimal("0.50"), "Moneda de 50¢", "moneda"),
)
BY_KEY = {d.key: d for d in DENOMINATIONS}


class CountError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


def _pieces(value: Any, label: str, errors: list[str]) -> int:
    if value is None or value == "":
        return 0
    if isinstance(value, bool):
        errors.append(f"{label}: cantidad no válida.")
        return 0
    if isinstance(value, float):
        if not value.is_integer():
            errors.append(f"{label}: la cantidad de piezas debe ser un número entero.")
            return 0
        value = int(value)
    if not isinstance(value, int):
        try:
            value = int(str(value).strip())
        except ValueError:
            errors.append(f"{label}: cantidad no válida.")
            return 0
    if value < 0:
        errors.append(f"{label}: la cantidad no puede ser negativa.")
        return 0
    if value > MAX_PIECES:
        errors.append(f"{label}: {value} piezas parece un error de captura.")
        return 0
    return value


def count_total(counts: Mapping[str, Any]) -> Decimal:
    """Total in pesos for {denomination key: number of pieces}. Raises CountError on bad input."""
    errors: list[str] = []
    unknown = sorted(set(counts) - set(BY_KEY))
    if unknown:
        errors.append(f"Denominaciones desconocidas: {', '.join(unknown)}.")
    total = Decimal("0")
    for d in DENOMINATIONS:
        total += d.value * _pieces(counts.get(d.key), d.label, errors)
    if errors:
        raise CountError(errors)
    return total.quantize(Decimal("0.01"))


def breakdown(counts: Mapping[str, Any]) -> list[tuple[Denomination, int, Decimal]]:
    """Non-zero lines (denomination, pieces, subtotal), for the report. Assumes count_total passed."""
    out = []
    for d in DENOMINATIONS:
        n = _pieces(counts.get(d.key), d.label, [])
        if n:
            out.append((d, n, (d.value * n).quantize(Decimal("0.01"))))
    return out
