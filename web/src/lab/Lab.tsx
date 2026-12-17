import { useCallback, useEffect, useState } from "react";
import { api, streamRun } from "../api";
import { SCENARIO, useI18n } from "../i18n";
import { money, secs } from "../format";
import type { Base, Benchmark, Catalog, Change, RunData, RunSummary, View } from "../types";
import { More, Prov } from "../ui";
import { Composer } from "./Composer";
import { Bench, Results, Tech, Timeline, Trace } from "./Compare";
import { CashHero, Records, UsageMatrix } from "./Scenario";

const sig = (baseId: string, changes: Change[]) => JSON.stringify({ b: baseId, c: changes });

export function Lab({ ready }: { ready: boolean }) {
  const { t, lang } = useI18n();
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
    setRun({ model: "", signature: sig(baseId, changes), view, methods, phase: "running", steps: [] });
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
    window.scrollTo({ top: 0 });
  }

  const stale = !!run && run.signature !== sig(baseId, changes);
  const v2 = benchmarks.find((b) => b.key === "heldout_v2");
  const both = methods.length === 2;

  return (
    <main className="lab">
      <Composer bases={bases} catalog={catalog} baseId={baseId} setBaseId={setBaseId}
        changes={changes} setChanges={(c) => { setError(null); setChanges(c); }} view={view} error={error} />
      <div className="lab-main">
        <section className="intro">
          <h1>{t.intro_title}</h1>
          <p>{t.intro}</p>
          <ol>{t.intro_steps.map((s, i) => <li key={i}><span>{i + 1}</span>{s}</li>)}</ol>
          <p className="intro-rule">{t.intro_rule}</p>
        </section>

        {view && <CashHero view={view} />}

        <div className="runbar">
          <button className="go" disabled={!view || running || !ready || methods.length === 0} onClick={start}>
            {running ? t.running : both ? t.run : `${t.run_one}: ${methods[0] === "single" ? t.workflow : t.agent}`}
          </button>
          <div className="methods">
            {(["single", "agent"] as const).map((m) => (
              <label key={m} className={m}>
                <input type="checkbox" checked={methods.includes(m)} disabled={running}
                  onChange={() => setMethods(methods.includes(m) ? methods.filter((x) => x !== m) : [...methods, m].sort().reverse())} />
                {m === "single" ? t.workflow : t.agent}
              </label>
            ))}
          </div>
          <p className="fine">{!ready ? t.engine_off : t.run_note}</p>
        </div>

        {run && (
          <section className={`results ${stale ? "is-stale" : ""} ${running ? "is-live" : ""}`}>
            <header className="sec-h">
              <h2>{t.results}</h2>
              <div className="sec-aside"><Prov kind="live" /></div>
            </header>
            {stale && <p className="warn">{t.stale}</p>}
            {run.error && <p className="err">{run.error}</p>}
            <Results run={run} now={now} />
          </section>
        )}

        {view && <Records view={view} />}

        <section className="advanced">
          <div className="lbl">{t.more}</div>
          {run && <More title={t.adv_timeline} note={t.adv_timeline_note}><Timeline run={run} now={now} /></More>}
          {run?.methods.includes("agent") && (
            <More title={t.adv_trace} note={t.adv_trace_note}>
              <Trace steps={run.steps} live={running && !run.agent && !!run.agentStartedAt} />
            </More>
          )}
          {run && <More title={t.adv_matrix} note={t.adv_matrix_note}><UsageMatrix view={run.view} run={run} /></More>}
          <More title={t.adv_bench}><Bench b={v2} /></More>
          <More title={t.adv_history}>
            {history.length === 0 ? <p className="fine">{t.history_empty}</p> : (
              <table className="hist-t">
                <tbody>
                  {history.map((h) => (
                    <tr key={h.run_id} className={run?.run_id === h.run_id ? "cur" : ""} onClick={() => load(h.run_id)}>
                      <td className="mono">{h.created_at.slice(5, 16).replace("T", " ")}</td>
                      <td>{SCENARIO[lang][h.base_id]?.[0] ?? h.base_id}{h.changes.length ? ` +${h.changes.length}` : ""}</td>
                      <td className="mono num">${money(h.variance.replace("-", ""))}</td>
                      <td>{h.single && <Mini label={t.workflow} r={h.single} />}</td>
                      <td>{h.agent && <Mini label={t.agent} r={h.agent} agent />}</td>
                      <td className="link">{t.open}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </More>
          {run && <More title={t.adv_tech}><Tech run={run} /></More>}
        </section>
      </div>
    </main>
  );
}

function Mini({ label, r, agent }: { label: string; r: { explained: string; latency_s: number; exact: boolean | null }; agent?: boolean }) {
  return (
    <span className={`mini ${agent ? "agent" : ""}`}>
      <b>{label}</b> {r.exact == null ? "" : r.exact ? "✓" : "×"} ${money(r.explained)} · {secs(r.latency_s)}
    </span>
  );
}
