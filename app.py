"""BeanOps: employee-facing cash closeout (Spanish, mobile-friendly).

This file only collects input and displays results:
- arithmetic         → reconcile.py
- evidence rules     → investigate.py
- denomination count → cash_count.py
- tablet/Clip review → transactions.py
- receipt OCR        → receipts.py (suggests; the employee confirms)
- WhatsApp text      → report.py
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
from decimal import Decimal
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from agent import MAX_STEPS, build_context, run_agent
from cash_count import DENOMINATIONS, CountError, count_total
from investigate import (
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
from receipts import ALLOWED_TYPES, ocr_available, read_receipt, receipt_ref
from reconcile import DEFAULT_NEXT_FLOAT, DEFAULT_OPENING_FLOAT, CloseoutError, Status, parse_closeout, reconcile
from report import ShiftInfo, build_report
from transactions import TransactionError, review_csv

load_dotenv()
ROOT = Path(__file__).parent
SAMPLES = ROOT / "datasets" / "samples"
ENV_MODEL = os.getenv("BEANOPS_MODEL") or os.getenv("ANTHROPIC_MODEL") or DEFAULT_MODEL
SHIFTS = ("Mañana", "Tarde", "Noche")
SALES_MODES = ("Capturar totales", "Importar CSV")
INV_MODES = ("Una llamada (predeterminado)", "Agente (experimental)")

st.set_page_config(page_title="BeanOps · Cierre de caja", page_icon="☕", layout="centered")
ss = st.session_state


def mxn(value: Decimal) -> str:
    sign = "-" if value < 0 else ""
    return f"{sign}${abs(value):,.2f} MXN"


def clean(value):
    """Spreadsheet-style empty cells (NaN, '') → None; numpy scalars → Python."""
    if value is None or value is pd.NA or (isinstance(value, float) and math.isnan(value)):
        return None
    if hasattr(value, "item"):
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


# ------------------------------------------------------------ scenarios ----

@st.cache_data
def dev_cases() -> list[dict]:
    return json.loads((ROOT / "datasets" / "dev.json").read_text(encoding="utf-8"))["cases"]


def demo_scenario() -> dict:
    """Synthetic afternoon shift using the sample CSVs and a sample receipt photo."""
    photo = (SAMPLES / "recibo_demo_leche.png").read_bytes()
    counts = {"b500": 3, "b200": 5, "b100": 6, "b50": 6, "b20": 5, "m10": 6, "m5": 6, "m1": 11}
    return {
        "turno": "Tarde", "responsable": "Ana (demo)",
        "sales_mode": "Importar CSV",
        "csv_tablet": (SAMPLES / "ventas_tablet_demo.csv").read_text(encoding="utf-8"),
        "csv_clip": (SAMPLES / "clip_demo.csv").read_text(encoding="utf-8"),
        "expenses": [{"id": "E1", "description": "Leche (4 L) para la barra", "amount": "184.00",
                      "receipt_ref": receipt_ref(photo), "source": "ocr", "ocr_suggestion": "184.00"}],
        "use_calc": True, "denoms": counts,
        "notes": [
            {"id": "N1", "text": "Le di $50 de cambio de más a un cliente; me di cuenta tarde.", "amount": 50.0,
             "method": "efectivo"},
            {"id": "N2", "text": "El cobro de $95 en Clip no pasó y el cliente pagó en efectivo.", "amount": 95.0,
             "method": "efectivo"},
        ],
        "simulated": [
            {"evidence_ids": ["T2"], "category": "non_cash_payment_outside_clip", "amount": "360.00",
             "explanation": "La venta F-0107 se pagó por transferencia; el dinero no está en la caja."},
            {"evidence_ids": ["N1"], "category": "excess_change_given", "amount": "50.00",
             "explanation": "Se entregó $50 de cambio de más."},
        ],
    }


def case_scenario(case: dict) -> dict:
    c = case["closeout"]
    return {
        "opening": float(c.get("opening_float", DEFAULT_OPENING_FLOAT)),
        "next_float": float(c.get("next_float", DEFAULT_NEXT_FLOAT)),
        "sales_mode": SALES_MODES[0],
        "total_sales": float(c["total_sales"]), "card_payments": float(c["card_payments"]),
        "expenses": [{**e, "source": "registrado"} for e in c.get("expenses", [])],
        "use_calc": False, "counted_manual": float(c["counted_cash"]),
        "notes": case.get("evidence", []),
        "simulated": case.get("simulated_model_output"),
    }


def defaults() -> dict:
    return {
        "fecha": dt.date.today(), "turno": "Tarde", "responsable": "",
        "opening": float(DEFAULT_OPENING_FLOAT), "next_float": float(DEFAULT_NEXT_FLOAT),
        "sales_mode": SALES_MODES[0], "total_sales": 0.0, "card_payments": 0.0,
        "csv_tablet": None, "csv_clip": None,
        "expenses": [], "exp_form": 0, "ocr": {},
        "use_calc": False, "counted_manual": 0.0, **{f"d_{d.key}": 0 for d in DENOMINATIONS},
        "notes": [], "notes_ver": 0, "simulated": None, "investigations": {},
    }


def apply_scenario(data: dict) -> None:
    """Button callback: runs before the script body, so widget keys can still be set."""
    ver = ss.get("notes_ver", 0) + 1
    for k, v in defaults().items():
        ss[k] = v
    for k in ("recount", "up_tablet", "up_clip"):
        ss.pop(k, None)
    for k, v in data.items():
        if k == "denoms":
            for dk, n in v.items():
                ss[f"d_{dk}"] = n
        else:
            ss[k] = v
    ss.notes_ver = ver  # new widget key → the notes editor reloads its rows


for key, value in defaults().items():
    ss.setdefault(key, value)

# -------------------------------------------------------------- sidebar ----
with st.sidebar:
    st.subheader("Escenario")
    cases = dev_cases()
    options = ["Turno en blanco", "Demo: turno de la tarde (CSV + recibo)"] + [f"Caso de prueba · {c['id']}" for c in cases]
    pick = st.selectbox("Cargar", options, key="scenario_pick")
    idx = options.index(pick)
    scenario = {} if idx == 0 else demo_scenario() if idx == 1 else case_scenario(cases[idx - 2])
    st.button("Cargar escenario", on_click=apply_scenario, args=(scenario,), width="stretch")
    st.caption("Datos sintéticos. Nada se guarda en disco: al cerrar la pestaña se pierde el cierre.")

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
    if INFO.default_effort is not None:
        EFFORT = st.selectbox("Esfuerzo (effort)", EFFORT_LEVELS, index=EFFORT_LEVELS.index(INFO.default_effort))

st.title("☕ Cierre de caja")
st.caption("Montos en pesos mexicanos (MXN). Las explicaciones de la IA son sugerencias que el encargado verifica.")

# ------------------------------------------------------ 1. shift + floats --
with st.container(border=True):
    st.subheader("1 · Turno y fondo")
    st.date_input("Fecha", key="fecha", format="DD/MM/YYYY")
    st.selectbox("Turno", SHIFTS, key="turno")
    st.text_input("Responsable del cierre", key="responsable", placeholder="Nombre")
    st.number_input("Fondo inicial en caja (MXN)", min_value=0.0, step=50.0, format="%.2f", key="opening",
                    help="Efectivo con el que abrió la caja. Normalmente $1,000.")
    st.number_input("Fondo que se deja para el siguiente turno (MXN)", min_value=0.0, step=50.0, format="%.2f",
                    key="next_float", help="Normalmente $1,000. El resto va al sobre del dueño.")

# ------------------------------------------------------------ 2. sales -----
rev = None
with st.container(border=True):
    st.subheader("2 · Ventas del turno")
    st.radio("¿Cómo captura las ventas?", SALES_MODES, key="sales_mode", horizontal=True)
    if ss.sales_mode == SALES_MODES[0]:
        st.number_input("Ventas totales en la tablet (MXN)", min_value=0.0, step=50.0, format="%.2f", key="total_sales")
        st.number_input("Pagos con tarjeta en Clip (MXN)", min_value=0.0, step=50.0, format="%.2f", key="card_payments")
        total_sales, card_payments = ss.total_sales, ss.card_payments
    else:
        up_t = st.file_uploader("Ventas de la tablet (CSV)", type=["csv"], key="up_tablet")
        up_c = st.file_uploader("Cobros de Clip (CSV)", type=["csv"], key="up_clip")

        def use_samples():
            ss.csv_tablet = (SAMPLES / "ventas_tablet_demo.csv").read_text(encoding="utf-8")
            ss.csv_clip = (SAMPLES / "clip_demo.csv").read_text(encoding="utf-8")

        st.button("Usar archivos de ejemplo", on_click=use_samples)
        st.caption("Formato: `folio,hora,total,metodo,estado` y `id,hora,monto,estado` (ver README).")
        try:
            t_text = up_t.getvalue().decode("utf-8-sig") if up_t else ss.csv_tablet
            c_text = up_c.getvalue().decode("utf-8-sig") if up_c else ss.csv_clip
        except UnicodeDecodeError:
            st.error("El archivo no está en UTF-8. Expórtelo de nuevo como CSV UTF-8.")
            st.stop()
        if not (t_text and c_text):
            st.info("Suba ambos archivos (o use los de ejemplo) para continuar.")
            st.stop()
        try:
            rev = review_csv(t_text, c_text)
        except TransactionError as exc:
            st.error("Revise los archivos:\n\n" + "\n".join(f"- {e}" for e in exc.errors))
            st.stop()
        total_sales, card_payments = str(rev.tablet_total), str(rev.clip_total)
        c1, c2 = st.columns(2)
        c1.metric("Ventas en tablet", mxn(rev.tablet_total), help=f"{len(rev.sales) - len(rev.cancelled)} ventas pagadas")
        c2.metric("Cobros aprobados en Clip", mxn(rev.clip_total), help=f"{len(rev.charges)} movimientos")

# ---------------------------------------------------------- 3. expenses ----
with st.container(border=True):
    st.subheader("3 · Gastos pagados con efectivo de la caja")
    for i, e in enumerate(ss.expenses):
        tag = {"ocr": "monto leído del recibo y confirmado", "corregido": "monto del recibo corregido a mano",
               "manual": "monto capturado a mano", "registrado": "registrado"}.get(e.get("source"), "")
        ref = f"recibo {e['receipt_ref']}" if e.get("receipt_ref") else "SIN RECIBO"
        c1, c2 = st.columns([5, 1])
        c1.markdown(f"**{e['id']}** · {e['description']} · {mxn(Decimal(str(e['amount'])))}  \n:gray[{ref} · {tag}]")
        if c2.button("Quitar", key=f"rm_{e['id']}"):
            ss.expenses.pop(i)
            st.rerun()

    with st.expander("➕ Agregar gasto", expanded=not ss.expenses):
        n = ss.exp_form
        desc = st.text_input("¿Qué se compró?", key=f"xd{n}", placeholder="Ej. leche, hielo, gas")
        photo = st.file_uploader("Foto del recibo (opcional)", type=list(ALLOWED_TYPES), key=f"xp{n}",
                                 help="En el celular puede tomar la foto con la cámara.")
        ref = suggestion = None
        if photo is not None:
            img = photo.getvalue()
            ref = receipt_ref(img)
            if ref not in ss.ocr:
                with st.spinner("Leyendo el recibo en este equipo…"):
                    ss.ocr[ref] = read_receipt(img)
            res = ss.ocr[ref]
            st.image(img, width=220)
            suggestion = res.suggested_amount
            if suggestion is not None:
                st.info(f"Monto sugerido: {mxn(suggestion)}. {res.reason} Verifíquelo contra el recibo.")
            else:
                st.warning(res.reason)
        elif not ocr_available():
            st.caption("El lector de recibos no está disponible en este equipo: capture el monto a mano.")
        amount = st.number_input("Monto pagado (MXN)", min_value=0.0, step=1.0, format="%.2f",
                                 value=float(suggestion or 0), key=f"xa{n}-{ref or 'manual'}")
        confirm = st.checkbox("Confirmo que el monto es correcto" + (" y coincide con el recibo" if photo else ""),
                              key=f"xc{n}")
        if st.button("Agregar gasto", disabled=not (desc.strip() and amount > 0 and confirm), key=f"xb{n}"):
            value = Decimal(f"{amount:.2f}")
            source = "manual" if suggestion is None else ("ocr" if value == suggestion else "corregido")
            next_id = 1 + max([int(e["id"][1:]) for e in ss.expenses if e["id"][1:].isdigit()] or [0])
            ss.expenses.append({"id": f"E{next_id}", "description": desc.strip(), "amount": str(value),
                                "receipt_ref": ref, "source": source,
                                "ocr_suggestion": str(suggestion) if suggestion is not None else None})
            ss.exp_form += 1
            st.rerun()

# ------------------------------------------------------------- 4. count ----
with st.container(border=True):
    st.subheader("4 · Conteo físico del efectivo")
    st.toggle("Contar por billetes y monedas", key="use_calc")
    if ss.use_calc:
        c1, c2 = st.columns(2)
        for col, kind in ((c1, "billete"), (c2, "moneda")):
            with col:
                for d in DENOMINATIONS:
                    if d.kind == kind:
                        st.number_input(f"{d.label} (piezas)", min_value=0, step=1, key=f"d_{d.key}")
        try:
            first_count = count_total({d.key: ss[f"d_{d.key}"] for d in DENOMINATIONS})
        except CountError as exc:
            st.error("\n".join(exc.errors))
            st.stop()
        st.metric("Total contado", mxn(first_count))
    else:
        st.number_input("Efectivo contado en la caja (MXN)", min_value=0.0, step=50.0, format="%.2f",
                        key="counted_manual")
        first_count = Decimal(f"{ss.counted_manual:.2f}")


def closeout_input(counted: Decimal) -> dict:
    return {
        "opening_float": ss.opening, "total_sales": total_sales, "card_payments": card_payments,
        "expenses": [{k: e.get(k) for k in ("id", "description", "amount", "receipt_ref")} for e in ss.expenses],
        "counted_cash": str(counted), "next_float": ss.next_float,
    }


def reconcile_or_stop(counted: Decimal):
    try:
        return reconcile(parse_closeout(closeout_input(counted)))
    except CloseoutError as exc:
        st.error("Revise los datos del cierre:\n\n" + "\n".join(f"- {err}" for err in exc.errors))
        st.stop()


first = reconcile_or_stop(first_count)

# ----------------------------------------------------------- 5. recount ----
counts = [first_count]
if first.status is not Status.BALANCED:
    with st.container(border=True):
        word = "FALTAN" if first.status is Status.SHORTAGE else "SOBRAN"
        st.subheader("5 · Recuento")
        st.warning(f"Según el sistema {word} {mxn(abs(first.variance))}. Antes de reportar, vuelva a contar.")
        for i, step in enumerate(("Separé los billetes por denominación y los volví a contar",
                                  "Conté las monedas por separado",
                                  "Revisé debajo de la charola, el cajón y la bolsa de monedas",
                                  "Revisé que los vouchers de Clip no estén mezclados con el efectivo",
                                  "Confirmé que cada gasto del paso 3 tiene su recibo")):
            st.checkbox(step, key=f"chk{i}")
        recount = st.number_input("Resultado del recuento (MXN)", min_value=0.0, step=50.0, format="%.2f",
                                  value=None, key="recount", placeholder="Total del segundo conteo")
        if recount is not None:
            second = Decimal(f"{recount:.2f}")
            counts.append(second)
            st.info("El recuento confirma el primer conteo." if second == first_count
                    else f"El recuento cambió el total: se usa {mxn(second)}.")

recon = reconcile_or_stop(counts[-1])

with st.container(border=True):
    st.subheader("Resultado del cierre")
    c1, c2 = st.columns(2)
    c1.metric("Efectivo esperado", mxn(recon.expected_cash),
              help="Fondo inicial + (ventas tablet − Clip) − gastos en efectivo")
    c2.metric("Efectivo contado", mxn(recon.closeout.counted_cash))
    label = {Status.BALANCED: "Diferencia: cuadra", Status.SHORTAGE: "Diferencia: FALTANTE",
             Status.OVERAGE: "Diferencia: SOBRANTE"}[recon.status]
    st.metric(label, mxn(recon.variance))
    for w in recon.warnings:
        st.warning(w)

# ------------------------------------------------ 6. transaction review ----
with st.container(border=True):
    st.subheader("6 · Revisión de ventas y cobros")
    if rev is None:
        st.caption("Importe los CSV en el paso 2 para revisar cada venta contra los cobros de Clip.")
    else:
        matched = {s.folio: c.id for s, c in rev.matches}
        flagged = {ref for f in rev.findings for ref in f.refs}
        table = pd.DataFrame([{
            "Folio": s.folio, "Hora": s.hora, "Total": float(s.total), "Método": s.metodo, "Estado": s.estado,
            "Clip": matched.get(s.folio, "⚠️ revisar" if s.folio in flagged else "—"),
        } for s in rev.sales])
        if rev.findings:
            st.warning(f"{len(rev.findings)} diferencia(s) entre la tablet y Clip. Se agregan como evidencia:")
            for i, f in enumerate(rev.findings, start=1):
                st.text(f"T{i} · {f.text}")
        else:
            st.success("Cada venta con tarjeta tiene su cobro en Clip.")
        only_flagged = st.toggle("Mostrar solo las ventas a revisar", value=bool(rev.findings), key="only_flagged")
        st.dataframe(table[table["Clip"] == "⚠️ revisar"] if only_flagged else table, hide_index=True,
                     width="stretch", column_config={"Total": st.column_config.NumberColumn(format="$%.2f")})
        if rev.cancelled:
            st.caption("Canceladas (no cuentan en el total): " + ", ".join(s.folio for s in rev.cancelled))

# ------------------------------------------------------ 7. investigation ---
result: InvestigationResult | None = None
simulated_shown = False
method: str | None = None
approved: set[int] | None = None
with st.container(border=True):
    st.subheader("7 · Investigación de la diferencia")
    st.caption("Anote cualquier cosa que pueda explicar la diferencia. Si conoce el monto, escríbalo en Monto.")
    notes_df = st.data_editor(
        pd.DataFrame(ss.notes, columns=["id", "text", "amount", "method", "expense_id"]).astype(
            {"id": "string", "text": "string", "amount": "float64", "method": "string", "expense_id": "string"}),
        num_rows="dynamic", width="stretch", key=f"notes_{ss.notes_ver}",
        column_config={
            "id": st.column_config.TextColumn("Clave", help="Ej. N1"),
            "text": st.column_config.TextColumn("Nota", width="large"),
            "amount": st.column_config.NumberColumn("Monto (MXN)", min_value=0.0, step=0.01, format="%.2f"),
            "method": st.column_config.SelectboxColumn("Método", options=list(PAYMENT_METHODS)),
            "expense_id": st.column_config.TextColumn("Gasto ya registrado", help="E1… si la nota se refiere a él"),
        },
    )
    try:
        evidence = parse_evidence(rows(notes_df) + (rev.evidence() if rev else []), recon)
    except EvidenceError as exc:
        st.error("Revise las notas:\n\n" + "\n".join(f"- {err}" for err in exc.errors))
        st.stop()

    if recon.status is Status.BALANCED:
        st.success("La caja cuadra. No hace falta investigar.")
    else:
        key = hashlib.sha256((MODEL + str(EFFORT) + build_user_message(recon, evidence)).encode()).hexdigest()
        store = ss.investigations
        mode = st.radio("Modo de investigación", INV_MODES, key="inv_mode", horizontal=True,
                        help="La llamada única es la opción probada. El agente consulta herramientas paso a paso.")
        agent_mode = mode == INV_MODES[1]
        c1, c2 = st.columns(2)
        if ss.simulated is not None and not agent_mode and c1.button("Probar con respuesta simulada (sin IA)"):
            store["sim-" + key] = validate_hypotheses(ss.simulated, recon, evidence)

        def run_single():
            try:
                with st.spinner("Consultando al modelo… (un modelo local tarda unos segundos)"):
                    store[key] = investigate(make_provider(MODEL), recon, evidence, EFFORT)
            except InvestigationError as exc:
                st.error(f"La investigación falló; no se registró ninguna conclusión. {exc}")
            except Exception as exc:  # network, auth: report, never guess
                hint = "Revise ANTHROPIC_API_KEY en .env." if INFO.provider == "anthropic" else "¿Está abierta la app de Ollama?"
                st.error(f"No se pudo consultar el modelo ({type(exc).__name__}). {hint}")

        if not agent_mode:
            label = "Investigar con IA (1 llamada de pago)" if IS_PAID else "Investigar con IA local (sin costo)"
            if c2.button(label, type="primary", disabled=key in store, help=f"Modelo: {MODEL}"):
                run_single()
            if key in store:
                result, method = store[key], "una llamada"
            elif "sim-" + key in store:
                result, simulated_shown = store["sim-" + key], True
        elif INFO.provider != "ollama":
            st.caption("El agente experimental solo funciona con el modelo local (Ollama), sin costo.")
        else:
            akey = "agent-" + key
            if c2.button("Investigar con agente local (sin costo)", type="primary", disabled=akey in store):
                ctx = build_context(recon, evidence, rev, {e["id"]: e.get("source") for e in ss.expenses})
                with st.spinner(f"El agente está investigando (máximo {MAX_STEPS} pasos)…"):
                    store[akey] = run_agent(make_provider(MODEL), ctx)
            run = store.get(akey)
            if run is not None:
                if run.failed:
                    st.error(f"El agente no terminó ({run.failure_reason}). No se registró ninguna conclusión del agente.")
                    if st.button("Usar la investigación de una llamada como respaldo", disabled=key in store):
                        run_single()
                    if key in store:
                        result, method = store[key], "una llamada (respaldo tras falla del agente)"
                else:
                    result, method = run.result, "agente local (experimental)"
                    if run.status == "abstained":
                        st.info(f"El agente se abstuvo: {run.abstain_reason or 'evidencia insuficiente'}")
                st.caption(f"{len(run.steps)} pasos · {run.latency_s:.1f} s · herramientas: "
                           + ", ".join(f"{k} ×{v}" for k, v in run.tool_counts().items()))
                with st.expander("Traza de ejecución (llamadas reales a herramientas)"):
                    st.caption("Solo lo que el modelo pidió y lo que el código devolvió. No se muestra 'razonamiento'.")
                    for s_ in run.steps:
                        tag = f" · {s_.note}" if s_.note else ""
                        st.markdown(f"**#{s_.n} {s_.action or '(respuesta inválida)'}**{tag} · {s_.latency_s:.1f} s")
                        if s_.args:
                            st.json(s_.args, expanded=False)
                        if s_.result is not None:
                            st.json(s_.result, expanded=False)
                if run.questions:
                    st.markdown("**Preguntas del agente para usted** · su respuesta se agrega como nota; "
                                "después puede volver a investigar")
                    for i, q in enumerate(run.questions):
                        st.text(f"❓ {q}")
                        ans = st.text_input("Respuesta", key=f"ans_{akey[:12]}_{i}", label_visibility="collapsed",
                                            placeholder="Escriba la respuesta (incluya el monto si lo sabe)")
                        if st.button("Agregar como nota", key=f"ansb_{akey[:12]}_{i}", disabled=not ans.strip()):
                            current = rows(notes_df)
                            nums = [int(n["id"][1:]) for n in current if str(n.get("id", ""))[1:].isdigit()]
                            current.append({"id": f"N{max(nums, default=0) + 1}",
                                            "text": f"Respuesta a «{q}»: {ans.strip()}"})
                            ss.notes, ss.notes_ver = current, ss.notes_ver + 1
                            st.rerun()

        if result is not None:
            if simulated_shown:
                st.info("SIMULACIÓN: propuestas escritas a mano para la demostración; no vienen de un modelo.")
            banner = {Outcome.FULLY_EXPLAINED: st.success, Outcome.PARTIALLY_EXPLAINED: st.warning,
                      Outcome.UNEXPLAINED: st.error, Outcome.NO_DISCREPANCY: st.success}[result.outcome]
            banner({Outcome.FULLY_EXPLAINED: "Toda la diferencia tiene explicaciones posibles (por verificar).",
                    Outcome.PARTIALLY_EXPLAINED: "Solo una parte de la diferencia tiene explicación.",
                    Outcome.UNEXPLAINED: "Ninguna explicación está respaldada por la evidencia.",
                    Outcome.NO_DISCREPANCY: "La caja cuadra."}[result.outcome])
            c1, c2 = st.columns(2)
            c1.metric("Posiblemente explicado", mxn(result.explained))
            c2.metric("Sin explicar", mxn(result.unresolved))
            st.markdown(f"**✅ Aceptadas ({len(result.accepted)})** · cumplen las reglas; apruebe solo las que verificó")
            rkey = hashlib.sha256(json.dumps(result.to_dict(), sort_keys=True).encode()).hexdigest()[:10]
            approved = set()
            for i, a in enumerate(result.accepted):
                h = a.hypothesis
                st.markdown(f"- **{h.label}** · {mxn(h.amount)} · evidencia {', '.join(h.evidence_ids)}")
                st.text(h.explanation)  # model text is never rendered as markdown
                if st.checkbox("Apruebo esta explicación", key=f"ap_{rkey}_{i}"):
                    approved.add(i)
            st.markdown(f"**❌ Rechazadas ({len(result.rejected)})** · no cumplen las reglas")
            for a in result.rejected:
                h = a.hypothesis
                st.markdown(f"- **{h.label + ' · ' + mxn(h.amount) if h else 'Propuesta mal formada'}**")
                for r in a.reasons:
                    st.text(f"   ✗ {r.message}")
            if result.unresolved > 0:
                st.markdown(f"**❓ Sin resolver:** {mxn(result.unresolved)} quedan pendientes para el dueño.")
            for note in result.notes:
                st.caption(note)

# ------------------------------------------------- 8. handover + report ----
with st.container(border=True):
    st.subheader("8 · Entrega y reporte")
    c1, c2 = st.columns(2)
    c1.metric("🏦 Dejar en la caja", mxn(recon.float_retained))
    c2.metric("✉️ Poner en el sobre del dueño", mxn(recon.envelope_amount))
    if recon.float_insufficient:
        st.warning(f"No alcanza para dejar el fondo completo de {mxn(recon.closeout.next_float)}: "
                   f"faltan {mxn(recon.float_shortfall)}. El sobre queda vacío; avise al dueño.")
    info = ShiftInfo(fecha=ss.fecha.strftime("%d/%m/%Y"), turno=ss.turno, responsable=ss.responsable,
                     counts=tuple(counts), receipts={e["id"]: e.get("receipt_ref") for e in ss.expenses},
                     simulated=simulated_shown, method=method,
                     approved=frozenset(approved) if approved is not None else None)
    report_text = build_report(recon, info, rev, result)
    st.markdown("**Reporte para WhatsApp** · toque el ícono de copiar en la esquina del recuadro")
    st.code(report_text, language=None, wrap_lines=True)
    export = {
        "turno": {"fecha": info.fecha, "turno": info.turno, "responsable": info.responsable},
        "closeout": closeout_input(counts[-1]), "conteos": [str(x) for x in counts],
        "gastos": ss.expenses,
        "resultado": {"expected_cash": str(recon.expected_cash), "variance": str(recon.variance),
                      "status": recon.status.value, "float_retained": str(recon.float_retained),
                      "envelope": str(recon.envelope_amount), "float_shortfall": str(recon.float_shortfall)},
        "investigacion": result.to_dict() if result else None, "simulada": simulated_shown, "metodo": method,
        "aprobadas": sorted(approved) if approved is not None else None,
        "agente": (ss.investigations.get("agent-" + key).to_dict()
                   if recon.status is not Status.BALANCED and ss.investigations.get("agent-" + key) else None),
    }
    c1, c2 = st.columns(2)
    c1.download_button("Descargar reporte (.txt)", report_text, file_name=f"cierre_{ss.fecha:%Y%m%d}.txt",
                       mime="text/plain", on_click="ignore", width="stretch")
    c2.download_button("Descargar cierre (JSON)", json.dumps(export, ensure_ascii=False, indent=2, default=str),
                       file_name=f"cierre_{ss.fecha:%Y%m%d}.json", mime="application/json",
                       on_click="ignore", width="stretch")
