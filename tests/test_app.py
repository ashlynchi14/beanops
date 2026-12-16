"""Headless tests of the real Streamlit page. Never clicks the AI button (no model calls)."""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "datasets" / "dev.json").read_text(encoding="utf-8"))["cases"]
DEMO = "Demo: turno de la tarde (CSV + recibo)"


def app() -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    return at.run()


def load(at: AppTest, option: str) -> AppTest:
    at.selectbox(key="scenario_pick").select(option).run()
    next(b for b in at.button if b.label == "Cargar escenario").click().run()
    return at


def metric(at, label_part):
    return next(m.value for m in at.metric if label_part in m.label)


def click(at, label_part):
    next(b for b in at.button if label_part in b.label).click().run()
    return at


OUTCOME_BANNER = "Ninguna explicación está respaldada"  # a legitimate result shown in red, not an app error


def ok(at):
    assert not at.exception, at.exception
    errors = [e.value for e in at.error if not e.value.startswith(OUTCOME_BANNER)]
    assert not errors, errors


def test_blank_page_renders_with_default_floats():
    at = app()
    ok(at)
    assert at.number_input(key="opening").value == 1000.0
    assert at.number_input(key="next_float").value == 1000.0
    assert metric(at, "Dejar en la caja") == "$0.00 MXN"  # nothing counted yet → float shortfall
    assert any("No alcanza" in w.value for w in at.warning)


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_each_dev_case_loads_and_simulates(case):
    at = load(app(), f"Caso de prueba · {case['id']}")
    ok(at)
    exp = case["expected"]
    assert metric(at, "sobre del dueño") == f"${float(exp['envelope']):,.2f} MXN"
    sim = [b for b in at.button if "simulada" in b.label]
    if exp["status"] == "balanced":
        assert not sim
        return
    click(at, "simulada")
    ok(at)
    assert metric(at, "Sin explicar") == f"${float(exp['unresolved']):,.2f} MXN"
    assert "SIMULACIÓN" in at.code[0].value  # the WhatsApp report says so too


def test_demo_full_flow():
    at = load(app(), DEMO)
    ok(at)
    # Step 2/6: CSV import and transaction review
    assert metric(at, "Ventas en tablet") == "$7,640.00 MXN"
    assert metric(at, "Cobros aprobados en Clip") == "$4,445.00 MXN"
    assert any("2 diferencia(s)" in w.value for w in at.warning)
    # Step 4: denomination calculator
    assert metric(at, "Total contado") == "$3,601.00 MXN"
    # Step 5: guided recount appears because of the shortage
    assert any("FALTAN $410.00" in w.value for w in at.warning)
    at.number_input(key="recount").set_value(3601.0).run()
    assert any("confirma" in i.value for i in at.info)
    # Step 7: investigation (simulated, no model)
    click(at, "simulada")
    ok(at)
    assert metric(at, "Posiblemente explicado") == "$410.00 MXN"
    assert metric(at, "Sin explicar") == "$0.00 MXN"
    # Step 8: handover + WhatsApp report
    assert metric(at, "Dejar en la caja") == "$1,000.00 MXN"
    assert metric(at, "sobre del dueño") == "$2,601.00 MXN"
    report = at.code[0].value
    for part in ("Cierre de caja", "Ana (demo)", "Sobre del dueño: $2,601.00", "Se queda en caja: $1,000.00",
                 "$3,601.00 → $3,601.00 (2 conteos)", "Pago no en efectivo fuera de Clip: $360.00"):
        assert part in report, part


def test_recount_changes_the_count_used():
    at = load(app(), DEMO)
    at.number_input(key="recount").set_value(3651.0).run()
    assert any("cambió" in i.value for i in at.info)
    assert metric(at, "Efectivo contado") == "$3,651.00 MXN"


def test_manual_expense_requires_confirmation():
    at = app()
    at.text_input(key="xd0").set_value("Hielo").run()
    at.number_input(key="xa0-manual").set_value(45.0).run()
    add = next(b for b in at.button if b.label == "Agregar gasto")
    assert add.disabled  # not confirmed yet
    at.checkbox(key="xc0").check().run()
    click(at, "Agregar gasto")
    ok(at)
    assert any("E1** · Hielo" in m.value and "SIN RECIBO" in m.value for m in at.markdown)
    assert any("Hielo: $45.00 (SIN RECIBO)" in c.value for c in at.code)


def test_card_over_sales_is_rejected():
    at = app()
    at.number_input(key="card_payments").set_value(500.0).run()
    assert any("tarjeta" in e.value for e in at.error)


def test_denomination_calculator_total():
    at = app()
    at.toggle(key="use_calc").set_value(True).run()
    at.number_input(key="d_b200").set_value(3).run()
    at.number_input(key="d_m050").set_value(3).run()
    assert metric(at, "Total contado") == "$601.50 MXN"


# ------------------------------------------------------------------ agent mode (fake model, no Ollama)

class FakeModel:
    """Single-call requests: proposes the milk. Agent turns: scripted by `mode`."""
    name, model = "fake", "qwen2.5:7b"

    def __init__(self, mode):
        self.mode = mode

    def complete(self, req):
        from providers import Completion
        expl = {"evidence_ids": ["N1"], "category": "unrecorded_cash_expense", "amount": "185.00", "explanation": "leche"}
        if "action" not in req.schema["properties"]:
            return Completion(json.dumps({"hypotheses": [expl]}), "end", 1, 1, "fake", self.model, {})
        if self.mode == "broken":
            text = "no es json"
        elif not req.history:
            text = json.dumps({"action": "search_shift_notes", "query": "leche"} if self.mode == "good" else
                              {"action": "request_clarification", "question": "¿Cuánto costó el hielo?"})
        elif self.mode == "good":
            text = json.dumps({"action": "finalize_investigation", "explanations": [expl]})
        else:
            text = json.dumps({"action": "finalize_investigation", "explanations": [], "abstain_reason": "falta info"})
        return Completion(text, "end", 1, 1, "fake", self.model, {})


def agent_app(monkeypatch, mode):
    import providers
    monkeypatch.setattr(providers, "make_provider", lambda model, **kw: FakeModel(mode))
    at = load(app(), "Caso de prueba · case-02-unrecorded-milk")
    at.radio(key="inv_mode").set_value("Agente (experimental)").run()
    return click(at, "agente local")


def test_agent_mode_trace_and_human_approval(monkeypatch):
    at = agent_app(monkeypatch, "good")
    ok(at)
    assert any("Traza de ejecución" in e.label for e in at.expander)
    assert any("search_shift_notes" in m.value for m in at.markdown)
    assert metric(at, "Sin explicar") == "$0.00 MXN"
    assert "⏳ sin aprobar" in at.code[0].value and "agente local" in at.code[0].value
    next(c for c in at.checkbox if c.label == "Apruebo esta explicación").check().run()
    assert "✔ aprobada" in at.code[0].value and "Aprobado por el encargado: $185.00" in at.code[0].value


def test_agent_clarification_becomes_a_note(monkeypatch):
    at = agent_app(monkeypatch, "clarify")
    ok(at)
    assert any("se abstuvo" in i.value for i in at.info)
    assert any("¿Cuánto costó el hielo?" in t.value for t in at.text)
    box = next(t for t in at.text_input if t.key.startswith("ans_"))
    box.set_value("Fueron $80 de hielo").run()
    click(at, "Agregar como nota")
    ok(at)
    notes = at.session_state["notes"]
    assert notes[-1]["text"] == "Respuesta a «¿Cuánto costó el hielo?»: Fueron $80 de hielo"
    assert notes[-1]["id"] == "N2"


def test_agent_failure_offers_single_call_fallback(monkeypatch):
    at = agent_app(monkeypatch, "broken")
    assert any("no terminó (invalid_output)" in e.value for e in at.error)
    click(at, "respaldo")
    assert metric(at, "Sin explicar") == "$0.00 MXN"
    assert "respaldo tras falla del agente" in at.code[0].value
