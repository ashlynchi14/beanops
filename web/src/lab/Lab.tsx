import { useCallback, useEffect, useState } from "react";
import { api, streamRun } from "../api";
import { useI18n } from "../i18n";
import { money, secs } from "../format";
import type { Base, Benchmark, Catalog, Change, RunData, RunSummary, View } from "../types";
import { Prov, Section } from "../ui";
import { Composer } from "./Composer";
import { Allocation, HistoricalLine, Outcomes, Timeline, Trace } from "./Compare";
import { EvidenceMatrix, LedgerStrip } from "./Scenario";

const sig = (baseId: string, changes: Change[]) => JSON.stringify({ b: baseId, c: changes });

export function Lab({ ready }: { ready: boolean }) {
  const { t } = useI18n();
  const [bases, setBases] = useState<Base[]>([]);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [benchmarks, setBenchmarks] = useState<Benchmark[]>([]);
  const [history, setHistory] = useState<RunSummary[]>([]);
  const [baseId, setBaseId] = useState("clean");
  const [changes, setChanges] = useState<Change[]>([{ kind: "hidden_expense", params: { amount: "120", item: "hielo" } }]);
  const [view, setView] = useState<View | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [methods, setMethods] = useState<string[]>(["single", "agent"]);
  const [run, setRun] = useState<RunData | null>(null);
  const [now, setNow] = useState(Date.now());

  useEffect(() => {
    api.bases().then(setBases);
    api.catalog().then(setCatalog);
    api.benchmarks().then(setBenchmarks);
    api.runs().then(setHistory);
    const id = new URLSearchParams(location.search).get("run");
    if (id) load(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let live = true;
    api.compose(baseId, changes)
      .then((v) => { if (live) setView(v); })
      .catch((e) => { if (live) { setError(String(e.message ?? e)); setChanges(changes.slice(0, -1)); } });
    return () => { live = false; };
  }, [baseId, changes]);

  const running = run?.phase === "running";
  useEffect(() => {
    if (!running) return;
    const id = setInterval(() => setNow(Date.now()), 100);
    return () => clearInterval(id);
  }, [running]);

  const start = useCallback(async () => {
    if (!view) return;
    const base: RunData = { model: "", signature: sig(baseId, changes), view, methods, phase: "running", steps: [] };
    setRun(base);
    const update = (f: (r: RunData) => RunData) => setRun((r) => (r ? f(r) : r));
    try {
      await streamRun({ base_id: baseId, changes, methods }, (e) => {
        switch (e.type) {
          case "start": return update((r) => ({ ...r, run_id: e.run_id, model: e.model }));
          case "single.start": return update((r) => ({ ...r, singleStartedAt: Date.now() }));
          case "single.done": return update((r) => ({ ...r, single: e as any }));
          case "agent.start": return update((r) => ({ ...r, agentStartedAt: Date.now() }));
          case "agent.step": return update((r) => ({ ...r, steps: [...r.steps, e.step] }));
          case "agent.done": return update((r) => ({ ...r, agent: e as any, steps: e.steps }));
          case "scores": return update((r) => ({ ...r, scores: { single: e.single, agent: e.agent } }));
          case "done": return update((r) => ({ ...r, phase: "done" }));
          case "error": return update((r) => ({ ...r, phase: "error", error: e.message }));
        }
      });
    } catch (err: any) {
      update((r) => ({ ...r, phase: "error", error: String(err.message ?? err) }));
    }
    update((r) => (r.phase === "running" ? { ...r, phase: "done" } : r));
    api.runs().then(setHistory);
  }, [view, baseId, changes, methods]);

  async function load(id: string) {
    const rec = await api.run(id);
    window.history.replaceState(null, "", `?run=${id}`);
    setBaseId(rec.base_id);
    setChanges(rec.changes);
    setRun({
      run_id: rec.run_id, model: rec.model, signature: sig(rec.base_id, rec.changes), view: rec.view,
      methods: ["single", "agent"].filter((m) => m in rec), phase: "done",
      single: rec.single, agent: rec.agent, steps: rec.agent?.steps ?? [], scores: rec.scores,
    });
  }

  const stale = run && run.signature !== sig(baseId, changes);
  const v2 = benchmarks.find((b) => b.key === "heldout_v2");

  return (
    <main className="lab">
      <Composer bases={bases} catalog={catalog} baseId={baseId} setBaseId={setBaseId}
        changes={changes} setChanges={(c) => { setError(null); setChanges(c); }} view={view} error={error} />
      <div className="lab-main">
        {view && (
          <>
            <div className="title-row">
              <Prov kind="synthetic" />
              <h1>{view.scenario.title}</h1>
            </div>
            <LedgerStrip view={view} />
            <Section n="A" title={t.evidence} note={t.originals}
              aside={view.transactions && <span className="fine">exports: {view.transactions.sales} sales · {view.transactions.charges} Clip charges · {view.transactions.matched} matched</span>}>
              <EvidenceMatrix view={view} run={stale ? null : run} />
            </Section>
          </>
        )}

        <div className="runbar">
          <button className="go" disabled={!view || running || !ready || methods.length === 0} onClick={start}>
            {running ? t.running : t.run}
          </button>
          <div className="methods">
            {(["single", "agent"] as const).map((m) => (
              <label key={m} className={m}>
                <input type="checkbox" checked={methods.includes(m)} disabled={running}
                  onChange={() => setMethods(methods.includes(m) ? methods.filter((x) => x !== m) : [...methods, m].sort().reverse())} />
                {m === "single" ? t.single : t.agent}
              </label>
            ))}
          </div>
          <p className="fine">{run ? (stale ? t.stale : run.run_id ? <>run <code>{run.run_id}</code></> : "") : t.idle}</p>
          {run && <span className="runprov"><Prov kind="live" /></span>}
        </div>

        {run && (
          <div className={`results ${stale ? "is-stale" : ""} ${running ? "is-live" : ""}`}>
            {run.error && <p className="err">{run.error}</p>}
            <HistoricalLine b={v2} />
            <Section n="B" title={t.timeline} note={t.timeline_note}><Timeline run={run} now={now} /></Section>
            <Section n="C" title={t.allocation} note={t.allocation_note}><Allocation run={run} /></Section>
            <Section n="D" title={t.verdict}><Outcomes run={run} /></Section>
            {run.methods.includes("agent") && (
              <Section n="E" title={t.trace} note={t.trace_note}><Trace steps={run.steps} live={running && !run.agent && !!run.agentStartedAt} /></Section>
            )}
          </div>
        )}

        <Section n={run ? "F" : "B"} title={t.history}>
          {history.length === 0 ? <p className="fine">{t.history_empty}</p> : (
            <table className="hist-t">
              <tbody>
                {history.map((h) => (
                  <tr key={h.run_id} className={run?.run_id === h.run_id ? "cur" : ""} onClick={() => load(h.run_id)}>
                    <td><Prov kind="live" /></td>
                    <td className="mono">{h.created_at.slice(5, 16).replace("T", " ")}</td>
                    <td className="mono">{h.base_id}{h.changes.length ? ` +${h.changes.length}` : ""}</td>
                    <td className="mono num">{money(h.variance, true)}</td>
                    <td>{h.single && <Mini label={t.single} r={h.single} />}</td>
                    <td>{h.agent && <Mini label={t.agent} r={h.agent} agent />}</td>
                    <td className="link">{t.load}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Section>
      </div>
    </main>
  );
}

function Mini({ label, r, agent }: { label: string; r: { explained: string; latency_s: number; exact: boolean | null; status?: string }; agent?: boolean }) {
  return (
    <span className={`mini ${agent ? "agent" : ""}`}>
      <b>{label}</b> {r.exact == null ? "" : r.exact ? "✓" : "×"} {money(r.explained)} · {secs(r.latency_s)}{r.status ? ` · ${r.status}` : ""}
    </span>
  );
}
