"""Local API: thin adapter over the engine; live runs stream real agent steps; only free models."""
import json

import pytest
from fastapi.testclient import TestClient

import api.main as api
from providers import Completion

EXPL = {"evidence_ids": ["N2"], "category": "unrecorded_cash_expense", "amount": "120.00",
        "explanation": "Hielo pagado con efectivo."}


class Fake:
    name, model = "fake", "qwen2.5:7b"

    def __init__(self, replies):
        self.replies = list(replies)

    def complete(self, req):
        r = self.replies.pop(0)
        return Completion(text=json.dumps(r), stop_reason="end", input_tokens=100, output_tokens=10,
                          provider="fake", model=self.model, settings={})


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "RUNS", tmp_path / "runs")
    return TestClient(api.app)


def events(resp):
    return [json.loads(line) for line in resp.iter_lines() if line]


def test_compose_returns_ledger_evidence_findings_and_availability(client):
    v = client.post("/api/lab/compose", json={"base_id": "clean", "changes": [{"kind": "hidden_expense"}]}).json()
    assert v["ledger"]["variance"] == "-120.00" and v["ledger"]["status"] == "shortage"
    assert [e["id"] for e in v["evidence"]] == ["N1", "N2"] and v["evidence"][1]["source"] == "note"
    assert v["availability"]["duplicate_receipt"].startswith("needs a recorded receipt")
    assert v["availability"]["hidden_expense"] is None
    assert v["scenario"]["origin"] == "synthetic"


def test_compose_errors_are_422(client):
    r = client.post("/api/lab/compose", json={"base_id": "clean", "changes": [{"kind": "duplicate_receipt"}]})
    assert r.status_code == 422


def test_paid_models_are_refused(client):
    r = client.post("/api/lab/run", json={"base_id": "clean", "model": "claude-opus-5-5"})
    assert r.status_code == 400


def test_live_run_streams_real_steps_scores_and_saves(client, monkeypatch):
    fake = Fake([{"hypotheses": [EXPL]},  # single call
                 {"action": "search_shift_notes", "query": ""},
                 {"action": "finalize_investigation", "explanations": [EXPL]}])
    monkeypatch.setattr(api, "provider_factory", lambda model: fake)
    with client.stream("POST", "/api/lab/run", json={"base_id": "clean", "changes": [{"kind": "hidden_expense"}]}) as r:
        evs = events(r)
    types = [e["type"] for e in evs]
    assert types == ["start", "single.start", "single.done", "agent.start", "agent.step", "agent.step",
                     "agent.done", "scores", "done"]
    step1 = evs[4]["step"]
    assert step1["action"] == "search_shift_notes" and step1["result"]["results"][1]["id"] == "N2"
    assert evs[6]["steps"][0] == step1  # live step == stored step
    assert evs[7]["single"]["exact"] and evs[7]["agent"]["exact"]
    saved = client.get(f"/api/lab/runs/{evs[-1]['run_id']}").json()
    assert saved["origin"] == "live" and saved["agent"]["status"] == "finalized"
    assert client.get("/api/lab/runs").json()[0]["single"]["exact"] is True


def test_provider_failure_is_reported_not_hidden(client, monkeypatch):
    class Down:
        name, model = "fake", "qwen2.5:7b"

        def complete(self, req):
            from providers import ProviderError
            raise ProviderError("Ollama is not running")

    monkeypatch.setattr(api, "provider_factory", lambda model: Down())
    with client.stream("POST", "/api/lab/run", json={"base_id": "clean", "changes": [{"kind": "hidden_expense"}]}) as r:
        evs = events(r)
    single = next(e for e in evs if e["type"] == "single.done")
    agent = next(e for e in evs if e["type"] == "agent.done")
    assert "Ollama is not running" in single["error"]
    assert agent["status"] == "failed" and agent["failure_reason"].startswith("provider_error")


def test_benchmarks_are_historical_and_match_saved_reports(client):
    b = {x["key"]: x for x in client.get("/api/benchmarks").json()}
    assert b["heldout_v2"]["origin"] == "historical"
    saved = json.load(open("reports/2026-12-16_heldout_v2_agent/summary.json"))["summary"]["qwen2.5:7b"]
    assert b["heldout_v2"]["variants"]["agent_validated"]["exact_case_accuracy"] == saved["agent_validated"]["exact_case_accuracy"]


def test_run_record_ids_are_validated(client):
    assert client.get("/api/lab/runs/..%2F..%2Fetc").status_code == 404
