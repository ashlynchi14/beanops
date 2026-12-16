from decimal import Decimal
from pathlib import Path

import pytest

from investigate import parse_evidence
from reconcile import reconcile_dict
from transactions import TransactionError, parse_clip, parse_sales, review, review_csv

SAMPLES = Path(__file__).resolve().parent.parent / "datasets" / "samples"
H_SALES = "folio,hora,total,metodo,estado\n"
H_CLIP = "id,hora,monto,estado\n"


def test_totals_only_count_paid_sales_and_approved_charges():
    r = review_csv(H_SALES + "F1,10:00,100.00,efectivo,pagada\nF2,10:05,50.00,tarjeta,pagada\n"
                   "F3,10:10,80.00,efectivo,cancelada\n",
                   H_CLIP + "C1,10:06,50.00,aprobado\nC2,10:20,70.00,rechazado\n")
    assert r.tablet_total == Decimal("150.00")
    assert r.clip_total == Decimal("50.00")
    assert [s.folio for s in r.cancelled] == ["F3"]
    assert len(r.matches) == 1 and r.findings == ()


def test_unmatched_card_sale_mentions_declined_charge():
    r = review_csv(H_SALES + "F1,10:00,95.00,tarjeta,pagada\n", H_CLIP + "C1,10:01,95.00,rechazado\n")
    (f,) = r.findings
    assert f.kind == "card_sale_without_clip" and f.amount == Decimal("95.00")
    assert "RECHAZADO" in f.text and f.refs == ("F1", "C1")


def test_clip_charge_without_tablet_sale():
    r = review_csv(H_SALES + "F1,10:00,40.00,efectivo,pagada\n", H_CLIP + "C9,11:00,120.00,aprobado\n")
    assert [f.kind for f in r.findings] == ["clip_without_card_sale"]


def test_transfer_becomes_transfer_evidence():
    r = review_csv(H_SALES + "F7,13:25,360.00,transferencia,pagada\n", H_CLIP)
    (ev,) = r.evidence()
    assert ev["id"] == "T1" and ev["method"] == "transferencia" and ev["amount"] == "360.00"


def test_match_requires_time_window():
    r = review_csv(H_SALES + "F1,10:00,50.00,tarjeta,pagada\n", H_CLIP + "C1,11:00,50.00,aprobado\n")
    assert not r.matches and len(r.findings) == 2


def test_matching_is_order_independent_and_closest_first():
    sales = H_SALES + "F1,10:00,50.00,tarjeta,pagada\nF2,10:10,50.00,tarjeta,pagada\n"
    a = review_csv(sales, H_CLIP + "C1,10:01,50.00,aprobado\nC2,10:11,50.00,aprobado\n")
    b = review_csv(sales, H_CLIP + "C2,10:11,50.00,aprobado\nC1,10:01,50.00,aprobado\n")
    pairs = lambda r: sorted((s.folio, c.id) for s, c in r.matches)
    assert pairs(a) == pairs(b) == [("F1", "C1"), ("F2", "C2")]


def test_parse_errors_reported_with_rows_from_both_files():
    with pytest.raises(TransactionError) as exc:
        review_csv(H_SALES + "F1,25:00,-5,cheque,pagada\nF1,10:00,10.00,efectivo,pagada\n",
                   H_CLIP + "C1,10:00,abc,aprobado\n")
    msg = " ".join(exc.value.errors)
    for part in ("fila 2", "hora", "negativo", "cheque", "repetido", "Cobros de Clip, fila 2"):
        assert part in msg, part


def test_missing_columns_and_empty_file():
    with pytest.raises(TransactionError, match="faltan columnas"):
        parse_sales("folio,total\nF1,10\n")
    with pytest.raises(TransactionError, match="vacío"):
        parse_clip("   ")


def test_bom_and_header_case_tolerated():
    (s,) = parse_sales("﻿Folio,Hora,Total,Metodo,Estado\nF1,9:05,10.50,EFECTIVO,Pagada\n")
    assert s.hora == "09:05" and s.metodo == "efectivo" and s.total == Decimal("10.50")


def test_demo_samples_review_and_feed_investigation():
    r = review_csv((SAMPLES / "ventas_tablet_demo.csv").read_text(), (SAMPLES / "clip_demo.csv").read_text())
    assert r.tablet_total == Decimal("7640.00") and r.clip_total == Decimal("4445.00")
    assert {f.kind for f in r.findings} == {"card_sale_without_clip", "transfer"}
    recon = reconcile_dict({"total_sales": r.tablet_total, "card_payments": r.clip_total, "expenses": [],
                            "counted_cash": "3600.00"})
    assert len(parse_evidence(r.evidence(), recon)) == 2  # findings are valid evidence records


def test_review_never_changes_inputs():
    sales = parse_sales(H_SALES + "F1,10:00,50.00,tarjeta,pagada\n")
    assert review(sales, ()).sales == sales
