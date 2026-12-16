import json
from decimal import Decimal
from pathlib import Path

import pytest

from receipts import TextBox, group_rows, ocr_available, read_receipt, receipt_ref, suggest_amount

SAMPLES = Path(__file__).resolve().parent.parent / "datasets" / "samples"


@pytest.mark.parametrize("lines,expected", [
    (["SUBTOTAL $184.00", "TOTAL $184.00", "EFECTIVO $200.00", "CAMBIO $16.00"], "184.00"),
    (["TOTAL", "$95.00"], "95.00"),                      # amount on the following line
    (["TOTAI $1,180.00"], "1180.00"),                    # OCR read L as I
    (["IMPORTE TOTAL: 62.50"], "62.50"),
    (["Total a pagar $1,234.50 MXN"], "1234.50"),
])
def test_suggest_amount_finds_total(lines, expected):
    amount, reason = suggest_amount(lines)
    assert amount == Decimal(expected) and "Se leyó" in reason


@pytest.mark.parametrize("lines", [
    ["SUBTOTAL $184.00", "EFECTIVO $200.00"],            # no TOTAL line → no guess
    ["TOTAL ARTICULOS 3"],                               # count, not money
    ["LECHE $184.00"],
    [],
])
def test_suggest_amount_abstains_when_unsure(lines):
    amount, reason = suggest_amount(lines)
    assert amount is None and "a mano" in reason


def test_group_rows_handles_tilted_photo():
    # Two rows tilted ~4°: on the raw y axis the right-hand amount of row 1 sits closer to row 2's label.
    rows = group_rows([
        TextBox("TOTAL", 20, 100, 120, 93, 20, 126),
        TextBox("$184.00", 380, 75, 500, 67, 380, 101),
        TextBox("EFECTIVO", 20, 136, 160, 126, 20, 162),
        TextBox("$200.00", 380, 111, 500, 103, 380, 137),
    ])
    assert rows == ["TOTAL $184.00", "EFECTIVO $200.00"]


def test_receipt_ref_is_stable():
    assert receipt_ref(b"abc") == receipt_ref(b"abc") != receipt_ref(b"abd")


@pytest.mark.skipif(not ocr_available(), reason="Apple Vision OCR only on macOS with pyobjc")
def test_ocr_reads_clean_synthetic_receipts():
    truth = json.loads((SAMPLES / "receipts_truth.json").read_text())
    for name in ("recibo_demo_leche.png", "recibo_demo_gas_rotado.png"):
        result = read_receipt((SAMPLES / name).read_bytes())
        assert result.suggested_amount == Decimal(truth[name]), (name, result.lines)


@pytest.mark.skipif(not ocr_available(), reason="Apple Vision OCR only on macOS with pyobjc")
def test_unreadable_image_falls_back_to_manual():
    result = read_receipt(b"not an image")
    assert result.suggested_amount is None and "a mano" in result.reason
