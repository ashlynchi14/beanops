"""BeanOps Streamlit interface (employee-facing, in Spanish).

This file only collects input and displays results. All arithmetic lives in
reconcile.py and all evidence rules live in investigate.py.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from investigate import (
    CATEGORIES,
    PAYMENT_METHODS,
    EvidenceError,
    InvestigationError,
    InvestigationResult,
    Outcome,
    build_user_message,
    investigate,
    parse_evidence,
    validate_hypotheses,
)
from models import DEFAULT_MODEL, EFFORT_LEVELS, MODELS
from providers import make_provider
from reconcile import (
    DEFAULT_NEXT_FLOAT,
    DEFAULT_OPENING_FLOAT,
    CloseoutError,
    Status,
    parse_closeout,
    reconcile,
)

load_dotenv()
ENV_MODEL = os.getenv("BEANOPS_MODEL") or os.getenv("ANTHROPIC_MODEL") or DEFAULT_MODEL
CASES_PATH = Path(__file__).parent / "datasets" / "dev.json"

st.set_page_config(page_title="BeanOps · Cierre de caja", page_icon="☕")


def mxn(value: Decimal) -> str:
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.2f} MXN"


def clean(value):
    """Turn spreadsheet-style empty cells (NaN, '') into None and numpy scalars into Python ones."""
    if value is None or value is pd.NA or (isinstance(value, float) and math.isnan(value)):
        return None
    if hasattr(value, "item"):  # numpy scalar -> plain Python
        value = value.item()
    if isinstance(value, str) and not value.strip():
        return None
    return value


def rows(df: pd.DataFrame) -> list[dict]:
    out = []
    for record in df.to_dict("records"):
        record = {k: clean(v) for k, v in record.items()}
        if any(v is not None for v in record.values()):
            out.append(record)
    return out


@st.cache_data
def load_cases() -> list[dict]:
    with CASES_PATH.open(encoding="utf-8") as fh:
        return json.load(fh)["cases"]


# ---------------------------------------------------------------- source ----
st.title("☕ BeanOps · Cierre de caja")
st.caption("Prototipo con datos sintéticos · Montos en pesos mexicanos (MXN) · "
           "Las explicaciones de la IA son sugerencias que el encargado debe verificar.")

with st.sidebar:
    st.subheader("Modelo de IA")
    model_ids = list(MODELS)
    def model_label(m: str) -> str:
        info = MODELS[m]
        if info.input_per_mtok == 0 and info.output_per_mtok == 0:
            return f"{info.label} · gratis"
        return f"{info.label} · de pago (${info.input_per_mtok}/${info.output_per_mtok} USD por millón de tokens)"

    MODEL = st.selectbox("Modelo", model_ids, index=model_ids.index(ENV_MODEL) if ENV_MODEL in MODELS else 0,
                         format_func=model_label)
    INFO = MODELS[MODEL]
    IS_PAID = INFO.input_per_mtok > 0 or INFO.output_per_mtok > 0
    EFFORT = None
    if INFO.default_effort is not None:  # only providers that support an effort setting
        EFFORT = st.selectbox("Esfuerzo (effort)", EFFORT_LEVELS, index=EFFORT_LEVELS.index(INFO.default_effort))
    if ENV_MODEL not in MODELS:
        st.warning(f"El modelo '{ENV_MODEL}' de .env no está en el registro de modelos; se usa {MODEL}.")

cases = load_cases()
labels = ["Cierre en blanco"] + [f"{c['id']}: {c['description']}" for c in cases]
choice = st.selectbox("Cargar un ejemplo", labels, index=1)
upload = st.file_uploader("…o suba un cierre en JSON", type=["json"])

case: dict | None = None
if upload is not None:
    try:
        raw = json.load(upload)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        st.error(f"El archivo no es JSON válido: {exc}")
        st.stop()
    case = raw if isinstance(raw, dict) and "closeout" in raw else {"closeout": raw, "evidence": []}
    source_key = "upload-" + hashlib.sha256(upload.getvalue()).hexdigest()[:12]
elif choice != labels[0]:
    case = cases[labels.index(choice) - 1]
    source_key = case["id"]
else:
    source_key = "blank"

if case is not None:
    # Validate the source before it reaches the widgets (widgets cannot show invalid values).
    try:
        src = parse_closeout(case["closeout"])
    except CloseoutError as exc:
        st.error("El cierre cargado no es válido:\n\n" + "\n".join(f"- {err}" for err in exc.errors))
        st.stop()
    src_expenses = [{"id": e.id, "description": e.description, "amount": float(e.amount),
                     "receipt_ref": e.receipt_ref} for e in src.expenses]
    src_evidence = case.get("evidence") or []
else:
    src = None
    src_expenses, src_evidence = [], []


def money_input(label: str, attr: str, default: Decimal = Decimal("0")) -> float:
    value = float(getattr(src, attr)) if src is not None else float(default)
    return st.number_input(label, min_value=0.0, value=value, step=50.0, format="%.2f", key=f"{attr}-{source_key}")


# ----------------------------------------------------------------- input ----
st.header("1. Ventas del turno")
c1, c2, c3 = st.columns(3)
with c1:
    opening = money_input("Fondo inicial (MXN)", "opening_float", DEFAULT_OPENING_FLOAT)
with c2:
    total_sales = money_input("Ventas totales en tablet (MXN)", "total_sales")
with c3:
    card = money_input("Pagos con tarjeta en Clip (MXN)", "card_payments")

st.header("2. Gastos pagados con efectivo de la caja")
expenses_df = st.data_editor(
    pd.DataFrame(src_expenses, columns=["id", "description", "amount", "receipt_ref"]).astype(
        {"id": "string", "description": "string", "amount": "float64", "receipt_ref": "string"}),
    num_rows="dynamic", width="stretch", key=f"expenses-{source_key}",
    column_config={
        "id": st.column_config.TextColumn("Clave", help="Ej. E1"),
        "description": st.column_config.TextColumn("Descripción"),
        "amount": st.column_config.NumberColumn("Monto (MXN)", min_value=0.0, step=0.01, format="%.2f"),
        "receipt_ref": st.column_config.TextColumn("Folio del recibo"),
    },
)

st.header("3. Conteo y fondo")
c1, c2 = st.columns(2)
with c1:
    counted = money_input("Efectivo contado al cierre (MXN)", "counted_cash")
with c2:
    next_float = money_input("Fondo para el siguiente turno (MXN)", "next_float", DEFAULT_NEXT_FLOAT)

st.header("4. Notas y evidencia")
st.caption("Describa cualquier cosa que pueda explicar una diferencia. Si conoce el monto exacto, escríbalo en la columna Monto.")
evidence_df = st.data_editor(
    pd.DataFrame(src_evidence, columns=["id", "text", "amount", "method", "expense_id"]).astype(
        {"id": "string", "text": "string", "amount": "float64", "method": "string", "expense_id": "string"}),
    num_rows="dynamic", width="stretch", key=f"evidence-{source_key}",
    column_config={
        "id": st.column_config.TextColumn("Clave", help="Ej. N1"),
        "text": st.column_config.TextColumn("Nota", width="large"),
        "amount": st.column_config.NumberColumn("Monto (MXN)", min_value=0.0, step=0.01, format="%.2f"),
        "method": st.column_config.SelectboxColumn("Método de pago", options=list(PAYMENT_METHODS)),
        "expense_id": st.column_config.TextColumn("Gasto ya registrado", help="Clave del gasto (E1…) si la nota se refiere a él"),
    },
)

# ------------------------------------------------------------- reconcile ----
closeout_data = {
    "opening_float": opening, "total_sales": total_sales, "card_payments": card,
    "expenses": rows(expenses_df), "counted_cash": counted, "next_float": next_float,
}
try:
    recon = reconcile(parse_closeout(closeout_data))
except CloseoutError as exc:
    st.error("Revise los datos del cierre:\n\n" + "\n".join(f"- {err}" for err in exc.errors))
    st.stop()

st.header("Resultado del cierre")
c1, c2, c3 = st.columns(3)
c1.metric("Ventas en efectivo", mxn(recon.cash_sales), help="Ventas totales − pagos con tarjeta")
c2.metric("Gastos registrados", mxn(recon.total_expenses))
c3.metric("Efectivo esperado", mxn(recon.expected_cash), help="Fondo inicial + ventas en efectivo − gastos")

c1, c2 = st.columns(2)
c1.metric("Efectivo contado", mxn(recon.closeout.counted_cash))
diff_label = {Status.BALANCED: "Diferencia: cuadra", Status.SHORTAGE: "Diferencia: FALTANTE",
              Status.OVERAGE: "Diferencia: SOBRANTE"}[recon.status]
c2.metric(diff_label, mxn(recon.variance))

c1, c2 = st.columns(2)
c1.metric("Se queda en caja (fondo)", mxn(recon.float_retained))
c2.metric("Va al sobre del dueño", mxn(recon.envelope_amount))
if recon.float_insufficient:
    st.warning(f"No hay suficiente efectivo para dejar el fondo completo de {mxn(recon.closeout.next_float)}. "
               f"Faltan {mxn(recon.float_shortfall)}. El sobre queda vacío; avise al dueño.")
for warning in recon.warnings:
    st.warning(warning)

# ----------------------------------------------------------- investigate ----
st.header("Investigación de la diferencia")
try:
    evidence = parse_evidence(rows(evidence_df), recon)
except EvidenceError as exc:
    st.error("Revise la evidencia:\n\n" + "\n".join(f"- {err}" for err in exc.errors))
    st.stop()


def show(result: InvestigationResult, simulated: bool) -> None:
    if simulated:
        st.info("SIMULACIÓN: estas propuestas fueron escritas a mano para la demostración; no vienen de un modelo.")
    banner = {
        Outcome.FULLY_EXPLAINED: st.success, Outcome.PARTIALLY_EXPLAINED: st.warning,
        Outcome.UNEXPLAINED: st.error, Outcome.NO_DISCREPANCY: st.success,
    }[result.outcome]
    banner({
        Outcome.FULLY_EXPLAINED: "La diferencia tiene explicaciones posibles. Requieren verificación del encargado.",
        Outcome.PARTIALLY_EXPLAINED: "Solo una parte de la diferencia tiene explicación posible.",
        Outcome.UNEXPLAINED: "No se encontró explicación respaldada por la evidencia.",
        Outcome.NO_DISCREPANCY: "La caja cuadra.",
    }[result.outcome])
    c1, c2 = st.columns(2)
    c1.metric("Posiblemente explicado", mxn(result.explained))
    c2.metric("Sin explicar", mxn(result.unresolved))

    if result.accepted:
        st.subheader("Explicaciones aceptadas (por verificar)")
        for a in result.accepted:
            h = a.hypothesis
            st.markdown(f"**{h.label}** · {mxn(h.amount)} · evidencia {', '.join(h.evidence_ids)}")
            st.text(h.explanation)  # plain text: model output is never rendered as markdown
    if result.rejected:
        with st.expander(f"Propuestas rechazadas ({len(result.rejected)})", expanded=True):
            for a in result.rejected:
                h = a.hypothesis
                title = f"{h.label} · {mxn(h.amount)}" if h else "Propuesta mal formada"
                st.markdown(f"**{title}**")
                if h:
                    st.text(h.explanation)
                for r in a.reasons:
                    st.text(f"✗ {r.message}")
    for note in result.notes:
        st.caption(note)
    st.download_button("Descargar investigación (JSON)",
                       json.dumps(result.to_dict(), ensure_ascii=False, indent=2),
                       file_name="investigacion.json", mime="application/json",
                       on_click="ignore")


if recon.status is Status.BALANCED:
    st.success("La caja cuadra. No hace falta investigar.")
else:
    # Cache by exact case content so reruns (downloads, widget clicks) never pay twice.
    cache_key = hashlib.sha256((MODEL + str(EFFORT) + build_user_message(recon, evidence)).encode()).hexdigest()
    store = st.session_state.setdefault("investigations", {})

    simulated = case.get("simulated_model_output") if case else None
    c1, c2 = st.columns(2)
    if simulated is not None and c1.button("Probar con respuesta simulada (sin costo)"):
        store["sim-" + cache_key] = validate_hypotheses(simulated, recon, evidence)
    label = "Investigar con IA (1 llamada de pago)" if IS_PAID else "Investigar con IA local (sin costo)"
    if c2.button(label, type="primary", disabled=cache_key in store, help=f"Modelo: {MODEL}"):
        try:
            with st.spinner("Consultando al modelo… (un modelo local puede tardar unos segundos)"):
                store[cache_key] = investigate(make_provider(MODEL), recon, evidence, EFFORT)
        except InvestigationError as exc:
            st.error(f"La investigación falló; no se registró ninguna conclusión. {exc}")
        except Exception as exc:  # network, auth, rate limit: report, never guess
            hint = "Revise ANTHROPIC_API_KEY en .env." if INFO.provider == "anthropic" else "¿Está abierta la app de Ollama?"
            st.error(f"No se pudo consultar el modelo ({type(exc).__name__}); no se registró ninguna conclusión. {hint}")

    if cache_key in store:
        show(store[cache_key], simulated=False)
    elif "sim-" + cache_key in store:
        show(store["sim-" + cache_key], simulated=True)
