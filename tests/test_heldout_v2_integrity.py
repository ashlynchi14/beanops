"""heldout_v2 is frozen: created before any model run. Edits must create a new set instead."""
import hashlib
import json
from decimal import Decimal
from pathlib import Path

from investigate import parse_evidence
from reconcile import reconcile_dict

ROOT = Path(__file__).resolve().parent.parent
PATH = ROOT / "datasets" / "heldout_v2.json"
FROZEN_SHA256 = "7088399128a2f2fbc5fbe7d3e65ec2dde5306223dafa86fc03bd8c12f532c636"
CASES = json.loads(PATH.read_text(encoding="utf-8"))["cases"]


def test_file_is_frozen():
    assert hashlib.sha256(PATH.read_bytes()).hexdigest() == FROZEN_SHA256


def test_generator_reproduces_file():
    import importlib.util
    spec = importlib.util.spec_from_file_location("gen", ROOT / "scripts" / "make_heldout_v2.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    assert gen.build()["cases"] == CASES


def test_cases_well_formed_and_gold_supported():
    assert len({c["id"] for c in CASES}) == len(CASES) == 24
    for c in CASES:
        r = reconcile_dict(c["closeout"])
        ev = {e.id: e for e in parse_evidence(c["evidence"], r)}
        for g in c["gold"]["causes"]:
            for i in g["evidence_ids"]:
                assert Decimal(g["amount"]) in ev[i].supported_amounts(), (c["id"], g)


def test_no_text_overlap_with_dev_or_v1():
    seen = set()
    for name in ("dev.json", "heldout.json"):
        for c in json.loads((ROOT / "datasets" / name).read_text(encoding="utf-8"))["cases"]:
            seen |= {e["text"] for e in c.get("evidence", [])}
    for c in CASES:
        assert not ({n["text"] for n in c["notes"]} & seen), c["id"]


def test_mix_of_situations():
    golds = [len(c["gold"]["causes"]) for c in CASES]
    assert sum(g == 0 for g in golds) >= 6 and sum(g >= 2 for g in golds) >= 3
    assert sum(c["transactions"] is not None for c in CASES) >= 8
