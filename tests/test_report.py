from decimal import Decimal

from investigate import parse_evidence, validate_hypotheses
from reconcile import reconcile_dict
from report import ShiftInfo, build_report, money


def recon(counted="3600.00", next_float="1000"):
    return reconcile_dict({"opening_float": "1000", "total_sales": "7640.00", "card_payments": "4445.00",
                           "expenses": [{"id": "E1", "description": "Leche", "amount": "185.00", "receipt_ref": "R-1"},
                                        {"id": "E2", "description": "Hielo", "amount": "40.00"}],
                           "counted_cash": counted, "next_float": next_float})


INFO = ShiftInfo("16/12/2026", "Tarde", "Ana", counts=(Decimal("3550.00"), Decimal("3600.00")),
                 receipts={"E1": "R-ABC12345", "E2": None})


def test_money_format():
    assert money(Decimal("-65")) == "-$65.00" and money(Decimal("1234.5")) == "$1,234.50"


def test_report_contains_handover_amounts_and_counts():
    r = recon()
    text = build_report(r, INFO)
    assert f"Se queda en caja: {money(r.float_retained)}" in text
    assert f"Sobre del dueño: {money(r.envelope_amount)}" in text
    assert "$3,550.00 → $3,600.00 (2 conteos)" in text
    assert "recibo R-ABC12345" in text and "SIN RECIBO" in text
    assert "FALTANTE" in text and "No se investigó" in text


def test_report_lists_accepted_and_unresolved():
    r = recon()
    ev = parse_evidence([{"id": "N1", "text": "Di $50 de cambio de más", "amount": "50", "method": "efectivo"}], r)
    res = validate_hypotheses([{"evidence_ids": ["N1"], "category": "excess_change_given", "amount": "50.00",
                                "explanation": "x"}], r, ev)
    text = build_report(r, INFO, result=res)
    assert "Se entregó cambio de más: $50.00 (evidencia N1)" in text
    assert f"Sin explicar: *{money(res.unresolved)}*" in text
    assert "por verificar" in text


def test_balanced_report_has_no_investigation_section():
    r = recon(counted="3970.00")
    text = build_report(r, INFO)
    assert "CUADRA" in text and "Posibles causas" not in text


def test_float_shortfall_warned():
    text = build_report(recon(counted="800.00"), INFO)
    assert "No alcanzó para el fondo completo" in text


def test_simulated_results_labelled():
    r = recon()
    res = validate_hypotheses([], r, ())
    text = build_report(r, ShiftInfo("16/12/2026", "Tarde", "", simulated=True), result=res)
    assert "SIMULACIÓN" in text and "(sin nombre)" in text


def test_approvals_marked_and_totalled():
    r = recon()
    ev = parse_evidence([{"id": "N1", "text": "Di $50 de cambio de más", "amount": "50", "method": "efectivo"},
                         {"id": "N2", "text": "Pagué $30 de hielo", "amount": "30", "method": "efectivo"}], r)
    res = validate_hypotheses([
        {"evidence_ids": ["N1"], "category": "excess_change_given", "amount": "50.00", "explanation": "x"},
        {"evidence_ids": ["N2"], "category": "unrecorded_cash_expense", "amount": "30.00", "explanation": "x"}], r, ev)
    info = ShiftInfo("16/12/2026", "Tarde", "Ana", approved=frozenset({0}), method="agente local (experimental)")
    text = build_report(r, info, result=res)
    assert "$50.00 (evidencia N1) ✔ aprobada" in text and "$30.00 (evidencia N2) ⏳ sin aprobar" in text
    assert "Aprobado por el encargado: $50.00 de $80.00" in text and "agente local" in text
