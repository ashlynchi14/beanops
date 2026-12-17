"""Local HTTP API for the BeanOps web app. A thin adapter: every number and verdict comes from the
existing modules (reconcile, transactions, investigate, agent, lab, evals.scoring); nothing here
computes money or judges an explanation.

    .venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000

Only free local models are allowed. Lab runs are saved as JSON under workspace/lab/runs (gitignored).
Historical benchmark results are read-only and come from reports/.
"""
from __future__ import annotations

import json
import queue
import threading
import time
import urllib.request
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import lab
from agent import build_context, run_agent
from evals.scoring import score_case
from investigate import (
    CATEGORIES,
    InvestigationError,
    build_request,
    check_completion,
    parse_model_text,
    validate_hypotheses,
)
from models import DEFAULT_MODEL, get_model
from providers import Provider, ProviderError, make_provider
from reconcile import Status

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "workspace" / "lab" / "runs"
REPORTS = ROOT / "reports"
WEB = ROOT / "web" / "dist"
OLLAMA = "http://localhost:11434"

app = FastAPI(title="BeanOps local API", docs_url="/api/docs", openapi_url="/api/openapi.json")
_run_lock = threading.Lock()  # one local model: one run at a time


def provider_factory(model: str) -> Provider:
    """Indirection so tests can swap in a fake model."""
    return make_provider(model)


def free_model(model: str) -> str:
    try:
        info = get_model(model)
    except Exception:
        raise HTTPException(400, f"unknown model '{model}'") from None
    if info.input_per_mtok or info.output_per_mtok:
        raise HTTPException(400, "only free local models can be used from the web app")
    return model


# --------------------------------------------------------------- health ---

@app.get("/api/health")
def health() -> dict:
    models: list[str] = []
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=1.5) as r:
            models = [m["name"] for m in json.load(r).get("models", [])]
        up = True
    except Exception:
        up = False
    return {"ollama": up, "model": DEFAULT_MODEL, "model_available": DEFAULT_MODEL in models}


# ----------------------------------------------------------------- lab ----

class Compose(BaseModel):
    base_id: str
    changes: list[dict] = Field(default_factory=list)


class Run(Compose):
    methods: list[str] = Field(default_factory=lambda: ["single", "agent"])
    model: str = DEFAULT_MODEL


@app.get("/api/lab/bases")
def lab_bases() -> list[dict]:
    return [{"base_id": b["base_id"], "title": b["title"], "origin": b["origin"],
             "has_transactions": b["transactions"] is not None, "has_reference": b["expected"] is not None}
            for b in lab.bases()]


@app.get("/api/lab/catalog")
def lab_catalog() -> dict:
    return {"perturbations": lab.catalog(), "items": list(lab.ITEMS), "categories": list(CATEGORIES)}


def _view(base_id: str, changes: list[dict]) -> dict:
    try:
        sc, applied = lab.compose(base_id, changes)
        d = lab.derive(sc)
    except lab.LabError as exc:
        raise HTTPException(422, str(exc)) from None
    r = d.recon
    notes = {n["id"] for n in sc["notes"]}
    tx_en = _findings_en(d.review)
    evidence = [{**rec, "source": "note" if rec["id"] in notes else "transaction",
                 "amount": None if rec.get("amount") in (None, "") else lab._s(lab._m(rec["amount"])),
                 "text_en": rec.get("text_en") or lab.translate(rec["text"]) or tx_en.get(rec["id"])}
                for rec in d.evidence_records]
    availability = {}
    for p in lab.PERTURBATIONS:
        try:
            lab.compose(base_id, changes + [{"kind": p.kind}])
            availability[p.kind] = None
        except lab.LabError as exc:
            availability[p.kind] = str(exc).split(": ", 1)[-1]
    return {
        "scenario": {k: sc[k] for k in ("base_id", "title", "origin", "expected")},
        "changes": applied,
        "ledger": {
            "opening_float": lab._s(r.closeout.opening_float), "total_sales": lab._s(r.closeout.total_sales),
            "card_payments": lab._s(r.closeout.card_payments), "expenses": lab._s(r.total_expenses),
            "cash_sales": lab._s(r.cash_sales), "expected_cash": lab._s(r.expected_cash),
            "counted_cash": lab._s(r.closeout.counted_cash), "variance": lab._s(r.variance), "status": r.status.value,
        },
        "expenses": [{"id": e.id, "description": e.description, "description_en": lab.translate(e.description),
                      "amount": lab._s(e.amount)}
                     for e in r.closeout.expenses],
        "evidence": evidence,
        "transactions": None if d.review is None else {
            "sales": len(d.review.sales), "charges": len(d.review.charges),
            "tablet_total": lab._s(d.review.tablet_total), "clip_total": lab._s(d.review.clip_total),
            "matched": len(d.review.matches)},
        "findings": lab.findings(d),
        "reference_problems": lab.reference_check(sc),
        "availability": availability,
    }


_STATE_EN = {"rechazado": "declined", "cancelado": "cancelled", "aprobado": "approved"}


def _findings_en(review) -> dict[str, str]:
    """English versions of the transaction findings, built from the same structured data as the Spanish text."""
    if review is None:
        return {}
    sales = {s.folio: s for s in review.sales}
    charges = {c.id: c for c in review.charges}
    out = {}
    for rec, f in zip(review.evidence(), review.findings):
        amt = f"${f.amount:,.2f}"
        if f.kind == "card_sale_without_clip":
            s = sales[f.refs[0]]
            text = (f"The tablet records sale {s.folio} for {amt} ({s.hora}) as paid by card, "
                    "but Clip has no approved charge for that amount.")
            if len(f.refs) > 1:
                c = charges[f.refs[1]]
                text += f" Clip shows a {_STATE_EN.get(c.estado, c.estado).upper()} charge of {amt} at {c.hora}."
        elif f.kind == "clip_without_card_sale":
            c = charges[f.refs[0]]
            text = f"Clip records an approved charge {c.id} for {amt} ({c.hora}) that matches no card sale on the tablet."
        else:
            s = sales[f.refs[0]]
            text = (f"Sale {s.folio} for {amt} ({s.hora}) was paid by bank transfer: it is in the tablet total, "
                    "but that money never enters the drawer or Clip.")
        out[rec["id"]] = text
    return out


@app.post("/api/lab/compose")
def lab_compose(body: Compose) -> dict:
    return _view(body.base_id, body.changes)


def _single(provider: Provider, d: lab.Derived) -> dict:
    if d.recon.status is Status.BALANCED:
        res = validate_hypotheses([], d.recon, d.evidence)
        return {"called": False, "latency_s": 0.0, "input_tokens": 0, "output_tokens": 0, "raw": [],
                "error": None, "result": res.to_dict()}
    t0 = time.perf_counter()
    raw: list = []
    error = None
    tokens = (0, 0)
    try:
        completion = provider.complete(build_request(d.recon, d.evidence))
        tokens = (completion.input_tokens, completion.output_tokens)
        raw = parse_model_text(check_completion(completion))
    except (ProviderError, InvestigationError) as exc:
        error = str(exc)
    latency = round(time.perf_counter() - t0, 3)
    res = validate_hypotheses(raw, d.recon, d.evidence)
    return {"called": True, "latency_s": latency, "input_tokens": tokens[0], "output_tokens": tokens[1],
            "raw": raw, "error": error, "result": res.to_dict()}


def _accepted(result: dict) -> list[dict]:
    return [{"category": a["category"], "amount": a["amount"], "evidence_ids": a["evidence_ids"]}
            for a in result["accepted"]]


def _step(s) -> dict:
    return {"n": s.n, "action": s.action, "args": s.args, "result": s.result, "note": s.note,
            "latency_s": s.latency_s, "input_tokens": s.input_tokens, "output_tokens": s.output_tokens}


@app.post("/api/lab/run")
def lab_run(body: Run) -> StreamingResponse:
    model = free_model(body.model)
    methods = [m for m in ("single", "agent") if m in body.methods]
    if not methods:
        raise HTTPException(400, "choose at least one method: single, agent")
    view = _view(body.base_id, body.changes)  # validates the scenario before anything runs
    sc, _ = lab.compose(body.base_id, body.changes)
    d = lab.derive(sc)
    if not _run_lock.acquire(blocking=False):
        raise HTTPException(409, "another run is in progress")

    q: queue.Queue = queue.Queue()
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")

    def worker() -> None:
        record: dict[str, Any] = {"run_id": run_id, "origin": "live", "model": model,
                                  "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                  "base_id": body.base_id, "changes": body.changes, "view": view}
        try:
            q.put({"type": "start", "run_id": run_id, "model": model, "methods": methods})
            provider = provider_factory(model)
            if "single" in methods:
                q.put({"type": "single.start"})
                record["single"] = _single(provider, d)
                q.put({"type": "single.done", **record["single"]})
            if "agent" in methods:
                q.put({"type": "agent.start"})
                t0 = time.perf_counter()
                run = run_agent(provider, build_context(d.recon, d.evidence, d.review),
                                on_step=lambda s: q.put({"type": "agent.step", "t_s": round(time.perf_counter() - t0, 3),
                                                         "step": _step(s)}))
                record["agent"] = {k: v for k, v in run.to_dict().items()}
                record["agent"]["input_tokens"] = sum(s.input_tokens for s in run.steps)
                record["agent"]["output_tokens"] = sum(s.output_tokens for s in run.steps)
                q.put({"type": "agent.done", **record["agent"]})
            if sc["expected"] is not None:
                record["scores"] = {m: asdict(score_case(_accepted(record[m]["result"]), sc["expected"]))
                                    for m in methods}
                q.put({"type": "scores", "expected": sc["expected"], **record["scores"]})
            RUNS.mkdir(parents=True, exist_ok=True)
            (RUNS / f"{run_id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
            q.put({"type": "done", "run_id": run_id})
        except Exception as exc:  # report, never hide
            q.put({"type": "error", "message": f"{type(exc).__name__}: {exc}"})
        finally:
            _run_lock.release()
            q.put(None)

    threading.Thread(target=worker, daemon=True).start()

    def stream():
        while (event := q.get()) is not None:
            yield json.dumps(event, ensure_ascii=False) + "\n"

    return StreamingResponse(stream(), media_type="application/x-ndjson")


def _summary(rec: dict) -> dict:
    out = {"run_id": rec["run_id"], "created_at": rec["created_at"], "model": rec["model"],
           "base_id": rec["base_id"], "title": rec["view"]["scenario"]["title"],
           "variance": rec["view"]["ledger"]["variance"], "changes": [c["kind"] for c in rec["changes"]]}
    for m in ("single", "agent"):
        if m in rec:
            r = rec[m]
            out[m] = {"explained": r["result"]["explained"], "unresolved": r["result"]["unresolved"],
                      "latency_s": r["latency_s"], "status": r.get("status"),
                      "exact": rec.get("scores", {}).get(m, {}).get("exact")}
    return out


@app.get("/api/lab/runs")
def lab_runs() -> list[dict]:
    if not RUNS.exists():
        return []
    recs = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(RUNS.glob("*.json"), reverse=True)]
    return [_summary(r) for r in recs]


@app.get("/api/lab/runs/{run_id}")
def lab_run_record(run_id: str) -> dict:
    path = RUNS / f"{run_id}.json"
    if not run_id.replace("T", "").replace("Z", "").isdigit() or not path.exists():
        raise HTTPException(404, "run not found")
    return json.loads(path.read_text(encoding="utf-8"))


# ----------------------------------------------------------- benchmarks ---

BENCHMARKS = (
    ("heldout_v2", "2026-12-16_heldout_v2_agent", "Held-out v2 · agent vs single call"),
    ("heldout_v1", "2026-12-16_heldout_qwen2.5-7b", "Held-out v1 · single call"),
)
METRICS = ("exact_case_accuracy", "recall", "precision", "false_explanations", "abstention_correct", "over_abstention")


@app.get("/api/benchmarks")
def benchmarks() -> list[dict]:
    """Historical, read-only: numbers exactly as saved in reports/."""
    out = []
    for key, folder, label in BENCHMARKS:
        path = REPORTS / folder / "summary.json"
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for model, per in data["summary"].items():
            variants = {v: {m: per[v].get(m) for m in METRICS} for v in
                        ("baseline", "pipeline_validated", "agent_validated") if v in per}
            usage = {c: {k: per[f"{c}_usage"].get(k) for k in ("calls", "median_s", "mean_s",
                                                                 "input_tokens")}
                     for c in ("pipeline", "baseline", "agent") if f"{c}_usage" in per}
            out.append({"key": key, "label": label, "origin": "historical", "model": model,
                        "source": f"reports/{folder}/summary.json", "variants": variants, "usage": usage,
                        "agent_behaviour": per.get("agent_behaviour")})
    return out


# --------------------------------------------------------------- static ---

if WEB.exists():
    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "not found")  # unknown API paths never fall through to the page
        return FileResponse(WEB / "index.html")
