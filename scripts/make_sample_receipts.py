"""Generate synthetic receipt images (invented stores, invented items) for demos and OCR tests.

Usage: python scripts/make_sample_receipts.py [out_dir]
Writes recibo_demo_*.png and receipts_truth.json (the true total of each image).
"""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONT = "/System/Library/Fonts/Supplemental/Courier New.ttf"

RECEIPTS = {
    "leche": ("ABARROTES LA ESQUINA", [("LECHE ENTERA 1L x4", "184.00")], "184.00", "200.00"),
    "hielo": ("HIELERA SAN JUAN", [("BOLSA HIELO 5KG x2", "70.00"), ("BOLSA HIELO 3KG", "25.00")], "95.00", "100.00"),
    "servilletas": ("PAPELERIA Y MAS", [("SERVILLETAS 500PZ", "62.50"), ("POPOTES 100PZ", "38.00"),
                                        ("VASOS 12OZ 50PZ", "89.90")], "190.40", "200.00"),
    "gas": ("GAS DEL VALLE SA", [("CILINDRO 20KG", "1,180.00")], "1,180.00", "1,200.00"),
}


def render(store, items, total, paid, scale=1.0):
    font = ImageFont.truetype(FONT, int(26 * scale))
    w, lh = int(520 * scale), int(36 * scale)
    lines = [store.center(28), "RFC XAXX010101000", "16/12/2026  14:32", "-" * 28]
    lines += [f"{n[:18]:<18}{('$' + p):>10}" for n, p in items]
    sub = total  # synthetic: prices already include IVA
    lines += ["-" * 28, f"{'SUBTOTAL':<18}{('$' + sub):>10}", f"{'IVA INCLUIDO':<18}{'':>10}",
              f"{'TOTAL':<18}{('$' + total):>10}", f"{'EFECTIVO':<18}{('$' + paid):>10}",
              "", "GRACIAS POR SU COMPRA".center(28)]
    img = Image.new("L", (w, lh * (len(lines) + 2)), 250)
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        d.text((int(20 * scale), lh * (i + 1)), line, font=font, fill=20)
    return img


def main(out_dir="datasets/samples"):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    truth = {}
    for name, (store, items, total, paid) in RECEIPTS.items():
        clean = render(store, items, total, paid)
        variants = {
            "": clean,
            "_rotado": clean.rotate(4, expand=True, fillcolor=200),
            "_borroso": clean.filter(ImageFilter.GaussianBlur(1.6)),
            "_baja_res": render(store, items, total, paid, scale=0.45),
        }
        for suffix, img in variants.items():
            fname = f"recibo_demo_{name}{suffix}.png"
            img.save(out / fname)
            truth[fname] = total.replace(",", "")
    (out / "receipts_truth.json").write_text(json.dumps(truth, indent=1) + "\n")
    print(f"wrote {len(truth)} images to {out}")


if __name__ == "__main__":
    main(*sys.argv[1:])
