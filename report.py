"""Standardized WhatsApp closeout report for the owner (Spanish). Pure text, no UI.

WhatsApp formatting: *bold*, _italic_. No markdown tables. Kept short enough to
read on a phone: totals first, then what needs the owner's attention.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from investigate import InvestigationResult, Outcome
from reconcile import Reconciliation, Status
from transactions import Review


def money(value: Decimal) -> str:
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.2f}"


@dataclass(frozen=True)
class ShiftInfo:
    fecha: str  # e.g. "16/12/2026"
    turno: str  # Mañana / Tarde / Noche
    responsable: str
    counts: tuple[Decimal, ...] = ()  # every physical count, in order (first count, recounts)
    receipts: dict[str, str | None] = field(default_factory=dict)  # expense id → receipt ref or None
    simulated: bool = False  # investigation came from a hand-written simulated response
    approved: frozenset[int] | None = None  # indexes of accepted explanations the manager approved; None = not tracked
    method: str | None = None  # e.g. "agente local (experimental)"


_STATUS = {Status.BALANCED: "CUADRA ✅", Status.SHORTAGE: "FALTANTE ⚠️", Status.OVERAGE: "SOBRANTE ⚠️"}


def build_report(recon: Reconciliation, info: ShiftInfo, review: Review | None = None,
                 result: InvestigationResult | None = None) -> str:
    c = recon.closeout
    who = info.responsable.strip() or "(sin nombre)"
    out = [f"*Cierre de caja · {info.fecha} · {info.turno}*", f"Responsable: {who}", ""]

    out += ["*Ventas*",
            f"Tablet: {money(c.total_sales)}",
            f"Clip (tarjeta): {money(c.card_payments)}",
            f"Efectivo (tablet − Clip): {money(recon.cash_sales)}"]
    if review is not None:
        out.append(f"_Revisadas {len(review.sales)} ventas y {len(review.charges)} cobros de Clip; "
                   f"{len(review.matches)} cobros cuadran uno a uno._")
        if review.cancelled:
            out.append(f"Canceladas (fuera del total): {', '.join(s.folio for s in review.cancelled)}")
    out.append("")

    if c.expenses:
        out.append(f"*Gastos en efectivo* ({len(c.expenses)}): {money(recon.total_expenses)}")
        for e in c.expenses:
            ref = info.receipts.get(e.id, e.receipt_ref)
            tag = f"recibo {ref}" if ref else "SIN RECIBO"
            out.append(f"• {e.description}: {money(e.amount)} ({tag})")
        out.append("")

    out += ["*Caja*",
            f"Fondo inicial: {money(c.opening_float)}",
            f"Esperado: {money(recon.expected_cash)}",
            f"Contado: {money(c.counted_cash)}"]
    if len(info.counts) > 1:
        out.append("Conteos: " + " → ".join(money(x) for x in info.counts) + f" ({len(info.counts)} conteos)")
    out.append(f"Diferencia: {money(recon.variance)} {_STATUS[recon.status]}")
    out.append("")

    if recon.status is not Status.BALANCED:
        out.append("*Posibles causas* _(sugerencias, por verificar)_")
        if result is None:
            out.append("No se investigó la diferencia.")
        else:
            if info.simulated:
                out.append("_(SIMULACIÓN de demostración, no es resultado de un modelo)_")
            if info.method:
                out.append(f"_Investigación: {info.method}_")
            for i, a in enumerate(result.accepted):
                h = a.hypothesis
                mark = "" if info.approved is None else (" ✔ aprobada" if i in info.approved else " ⏳ sin aprobar")
                out.append(f"• {h.label}: {money(h.amount)} (evidencia {', '.join(h.evidence_ids)}){mark}")
            if not result.accepted:
                out.append("• Ninguna respaldada por la evidencia.")
            if result.rejected:
                out.append(f"_{len(result.rejected)} propuesta(s) de la IA descartada(s) por no cumplir las reglas._")
            if info.approved is not None and result.accepted:
                ok = sum((a.hypothesis.amount for i, a in enumerate(result.accepted) if i in info.approved), Decimal(0))
                out.append(f"Aprobado por el encargado: {money(ok)} de {money(result.explained)}")
            out.append(f"Sin explicar: *{money(result.unresolved)}*"
                       + (" ✅" if result.outcome is Outcome.FULLY_EXPLAINED else ""))
        if review is not None and review.findings:
            out.append(f"Revisar en ventas/Clip: {len(review.findings)} diferencia(s) detectada(s).")
        out.append("")

    out += ["*Entrega*",
            f"🏦 Se queda en caja: {money(recon.float_retained)}",
            f"✉️ Sobre del dueño: {money(recon.envelope_amount)}"]
    if recon.float_insufficient:
        out.append(f"⚠️ No alcanzó para el fondo completo de {money(c.next_float)}: faltan {money(recon.float_shortfall)}.")
    for w in recon.warnings:
        out.append(f"⚠️ {w}")
    return "\n".join(out)
