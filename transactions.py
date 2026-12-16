"""Individual sales (tablet) and card charges (Clip) from CSV exports. Pure, no UI.

The CSV formats are BeanOps' own synthetic formats, documented in the README.
They are NOT the real export formats of any POS or of Clip.

    ventas_tablet.csv   folio,hora,total,metodo,estado
                        metodo: efectivo | tarjeta | transferencia
                        estado: pagada | cancelada
    clip.csv            id,hora,monto,estado
                        estado: aprobado | rechazado | cancelado

What this module does:
1. Parse both files strictly; every problem is reported with its row number.
2. Compute the totals the closeout needs: tablet total (paid sales only) and
   Clip total (approved charges only).
3. Review: pair each tablet card sale with an approved Clip charge of the same
   amount close in time. Whatever does not pair up, plus transfers, becomes a
   structured evidence record for the investigation. The review never changes
   any total; it only explains where to look.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from decimal import Decimal

from reconcile import CloseoutError, to_money

SALE_METHODS = ("efectivo", "tarjeta", "transferencia")
SALE_STATES = ("pagada", "cancelada")
CLIP_STATES = ("aprobado", "rechazado", "cancelado")
MATCH_WINDOW_MIN = 20  # a Clip charge and its tablet sale are usually minutes apart
MAX_ROWS = 5_000
_HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class TransactionError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = list(errors)
        super().__init__("; ".join(self.errors))


@dataclass(frozen=True)
class Sale:
    folio: str
    hora: str
    total: Decimal
    metodo: str
    estado: str

    @property
    def minutes(self) -> int:
        return _minutes(self.hora)


@dataclass(frozen=True)
class ClipCharge:
    id: str
    hora: str
    monto: Decimal
    estado: str

    @property
    def minutes(self) -> int:
        return _minutes(self.hora)


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _read(text: str, required: tuple[str, ...], name: str) -> list[tuple[int, dict]]:
    if not isinstance(text, str) or not text.strip():
        raise TransactionError([f"{name}: el archivo está vacío."])
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    header = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [c for c in required if c not in header]
    if missing:
        raise TransactionError([f"{name}: faltan columnas {', '.join(missing)} (se esperaba: {','.join(required)})."])
    rows = []
    for line, raw in enumerate(reader, start=2):  # line 1 is the header
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw.items() if k is not None}
        if not any(row.values()):
            continue
        rows.append((line, row))
        if len(rows) > MAX_ROWS:
            raise TransactionError([f"{name}: más de {MAX_ROWS} filas; ¿es el archivo correcto?"])
    return rows


def _hora(value: str, where: str, errors: list[str]) -> str | None:
    m = _HHMM.match(value)
    if not m:
        errors.append(f"{where}: hora '{value}' no válida (use HH:MM).")
        return None
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _money(value: str, where: str, errors: list[str]) -> Decimal | None:
    try:
        return to_money(value, where, positive=True)
    except CloseoutError as exc:
        errors.extend(exc.errors)
        return None


def parse_sales(text: str) -> tuple[Sale, ...]:
    name = "Ventas de la tablet"
    errors: list[str] = []
    out: list[Sale] = []
    seen: set[str] = set()
    for line, row in _read(text, ("folio", "hora", "total", "metodo", "estado"), name):
        where = f"{name}, fila {line}"
        folio = row["folio"]
        if not folio:
            errors.append(f"{where}: falta el folio.")
        elif folio in seen:
            errors.append(f"{where}: el folio '{folio}' está repetido.")
        seen.add(folio)
        hora = _hora(row["hora"], where, errors)
        total = _money(row["total"], f"{where} (total)", errors)
        metodo, estado = row["metodo"].lower(), row["estado"].lower()
        if metodo not in SALE_METHODS:
            errors.append(f"{where}: método '{row['metodo']}' no válido ({', '.join(SALE_METHODS)}).")
        if estado not in SALE_STATES:
            errors.append(f"{where}: estado '{row['estado']}' no válido ({', '.join(SALE_STATES)}).")
        if folio and hora and total is not None and metodo in SALE_METHODS and estado in SALE_STATES:
            out.append(Sale(folio, hora, total, metodo, estado))
    if errors:
        raise TransactionError(errors)
    return tuple(out)


def parse_clip(text: str) -> tuple[ClipCharge, ...]:
    name = "Cobros de Clip"
    errors: list[str] = []
    out: list[ClipCharge] = []
    seen: set[str] = set()
    for line, row in _read(text, ("id", "hora", "monto", "estado"), name):
        where = f"{name}, fila {line}"
        cid = row["id"]
        if not cid:
            errors.append(f"{where}: falta el id.")
        elif cid in seen:
            errors.append(f"{where}: el id '{cid}' está repetido.")
        seen.add(cid)
        hora = _hora(row["hora"], where, errors)
        monto = _money(row["monto"], f"{where} (monto)", errors)
        estado = row["estado"].lower()
        if estado not in CLIP_STATES:
            errors.append(f"{where}: estado '{row['estado']}' no válido ({', '.join(CLIP_STATES)}).")
        if cid and hora and monto is not None and estado in CLIP_STATES:
            out.append(ClipCharge(cid, hora, monto, estado))
    if errors:
        raise TransactionError(errors)
    return tuple(out)


@dataclass(frozen=True)
class Finding:
    kind: str  # card_sale_without_clip | clip_without_card_sale | transfer
    text: str  # Spanish, neutral, becomes the evidence text
    amount: Decimal
    method: str | None
    refs: tuple[str, ...]


@dataclass(frozen=True)
class Review:
    sales: tuple[Sale, ...]
    charges: tuple[ClipCharge, ...]
    tablet_total: Decimal  # paid sales, any method
    tablet_by_method: dict[str, Decimal]
    clip_total: Decimal  # approved charges only
    cancelled: tuple[Sale, ...]
    matches: tuple[tuple[Sale, ClipCharge], ...]
    findings: tuple[Finding, ...] = field(default=())

    def evidence(self, prefix: str = "T") -> list[dict]:
        """Findings as evidence records for investigate.parse_evidence (ids T1, T2, …)."""
        return [{"id": f"{prefix}{i}", "text": f.text, "amount": str(f.amount), "method": f.method}
                for i, f in enumerate(self.findings, start=1)]


def _sum(values) -> Decimal:
    return sum(values, Decimal("0")).quantize(Decimal("0.01"))


def review(sales: tuple[Sale, ...], charges: tuple[ClipCharge, ...]) -> Review:
    paid = [s for s in sales if s.estado == "pagada"]
    approved = [c for c in charges if c.estado == "aprobado"]
    card_sales = [s for s in paid if s.metodo == "tarjeta"]

    # Pair same-amount sale/charge within the window, closest in time first.
    # Sorting every candidate pair makes the result independent of file order.
    pairs = sorted(
        (abs(s.minutes - c.minutes), s.folio, c.id, s, c)
        for s in card_sales for c in approved
        if s.total == c.monto and abs(s.minutes - c.minutes) <= MATCH_WINDOW_MIN
    )
    used_s: set[str] = set()
    used_c: set[str] = set()
    matches = []
    for _, folio, cid, s, c in pairs:
        if folio not in used_s and cid not in used_c:
            used_s.add(folio)
            used_c.add(cid)
            matches.append((s, c))
    matches.sort(key=lambda m: (m[0].minutes, m[0].folio))

    findings: list[Finding] = []
    for s in card_sales:
        if s.folio in used_s:
            continue
        declined = [c for c in charges if c.estado != "aprobado" and c.monto == s.total
                    and abs(c.minutes - s.minutes) <= MATCH_WINDOW_MIN]
        extra = (f" Clip muestra un cobro {declined[0].estado.upper()} de ${s.total:,.2f} a las {declined[0].hora}."
                 if declined else "")
        findings.append(Finding(
            "card_sale_without_clip",
            f"La tablet registra la venta {s.folio} de ${s.total:,.2f} ({s.hora}) como pagada con tarjeta, "
            f"pero no hay un cobro aprobado por ese monto en Clip.{extra}",
            s.total, None, (s.folio,) + ((declined[0].id,) if declined else ()),
        ))
    for c in approved:
        if c.id not in used_c:
            findings.append(Finding(
                "clip_without_card_sale",
                f"Clip registra un cobro aprobado {c.id} de ${c.monto:,.2f} ({c.hora}) que no corresponde "
                "a ninguna venta con tarjeta en la tablet.",
                c.monto, None, (c.id,),
            ))
    for s in paid:
        if s.metodo == "transferencia":
            findings.append(Finding(
                "transfer",
                f"La venta {s.folio} de ${s.total:,.2f} ({s.hora}) se cobró por transferencia: "
                "está en el total de la tablet pero ese dinero no entra a la caja ni a Clip.",
                s.total, "transferencia", (s.folio,),
            ))

    by_method = {m: _sum(s.total for s in paid if s.metodo == m) for m in SALE_METHODS}
    return Review(
        sales=tuple(sales), charges=tuple(charges),
        tablet_total=_sum(s.total for s in paid), tablet_by_method=by_method,
        clip_total=_sum(c.monto for c in approved),
        cancelled=tuple(s for s in sales if s.estado == "cancelada"),
        matches=tuple(matches), findings=tuple(findings),
    )


def review_csv(sales_csv: str, clip_csv: str) -> Review:
    """Parse both files (reporting errors from both at once) and review them."""
    errors: list[str] = []
    sales: tuple[Sale, ...] = ()
    charges: tuple[ClipCharge, ...] = ()
    try:
        sales = parse_sales(sales_csv)
    except TransactionError as exc:
        errors += exc.errors
    try:
        charges = parse_clip(clip_csv)
    except TransactionError as exc:
        errors += exc.errors
    if errors:
        raise TransactionError(errors)
    return review(sales, charges)
