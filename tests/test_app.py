"""Smoke tests: render the real Streamlit page headlessly. Never clicks the paid button."""
import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
CASES = json.loads((ROOT / "datasets" / "dev.json").read_text(encoding="utf-8"))["cases"]


def run(choice_index: int) -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30)
    at.run()
    at.selectbox[0].select_index(choice_index).run()
    return at


def metric(at, label_prefix):
    return next(m.value for m in at.metric if m.label.startswith(label_prefix))


def test_default_page_renders_without_errors():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=30).run()
    assert not at.exception
    assert not at.error


@pytest.mark.parametrize("index,case", list(enumerate(CASES, start=1)), ids=[c["id"] for c in CASES])
def test_each_fixture_renders_and_simulates(index, case):
    at = run(index)
    assert not at.exception, at.exception
    assert not at.error, [e.value for e in at.error]
    exp = case["expected"]
    assert metric(at, "Va al sobre") == f"${float(exp['envelope']):,.2f} MXN"

    sim = [b for b in at.button if "simulada" in b.label]
    if exp["status"] == "balanced":
        assert not sim  # nothing to investigate
        return
    sim[0].click().run()
    assert not at.exception
    assert metric(at, "Sin explicar") == f"${float(exp['unresolved']):,.2f} MXN"


def test_blank_closeout_rejects_card_over_sales():
    at = run(0)
    at.number_input(key="card_payments-blank").set_value(500.0).run()
    assert any("tarjeta" in e.value for e in at.error)
