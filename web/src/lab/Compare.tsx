import { useState } from "react";
import { CATEGORY, REJECTION, call, useI18n } from "../i18n";
import { money, pct, secs, size, tokens } from "../format";
import type { Assessment, Benchmark, Cause, Result, RunData, Step } from "../types";
import { Prov, useHover, useWidth } from "../ui";
import { cited, idsOf, revealed, summarize, toolName } from "./derive";

const $ = (s: string | null | undefined) => `$${money(s)}`;

// ---------------------------------------------------------------- verdict --

function verdict(run: RunData, t: ReturnType<typeof useI18n>["t"]): string[] {
  const total = $(run.view.ledger.variance.replace("-", ""));
  const s = run.single, a = run.agent, sc = run.scores;
  const out: string[] = [];
  if (s && a) {
    if (sc?.single && sc?.agent) {
      out.push(sc.single.exact && sc.agent.exact ? t.verdict.both_right
        : !sc.single.exact && !sc.agent.exact ? t.verdict.none_right
        : t.verdict.only({ who: sc.single.exact ? t.who_workflow : t.who_agent }));
    } else {
      out.push(t.verdict.unknown({ w: $(s.result.explained), a: $(a.result.explained) }));
    }
    if (s.called || a.steps.length) out.push(t.verdict.speed({ w: secs(s.latency_s), a: secs(a.latency_s), n: a.steps.length }));
  } else if (s || a) {
    const r = (s ?? a)!.result;
    out.push(t.verdict.single({ who: s ? t.who_workflow : t.who_agent, x: $(r.explained), total }));
  }
  return out;
}

export function Results({ run, now }: { run: RunData; now: number }) {
  const { t } = useI18n();
  const lines = run.phase === "running" ? [] : verdict(run, t);
  const scale = size(run.view.ledger.variance);
  const expected = run.view.scenario.expected;
  const has = (m: string) => run.methods.includes(m);
  return (
    <div className="results-main">
      {lines.length > 0 && <p className="verdict">{lines[0]} <span>{lines.slice(1).join(" ")}</span></p>}
      {scale === 0 ? <p className="fine">{t.nothing_to_split}</p> : (
        <div className="alloc">
          {expected && <Lane name={t.lane_correct} kind="ref" causes={expected} scale={scale} />}
          {has("single") && <Lane name={t.workflow} kind="single" causes={run.single ? accepted(run.single.result) : []} scale={scale}
            result={run.single?.result} pending={!run.single} />}
          {has("agent") && <Lane name={t.agent} kind="agent" causes={run.agent ? accepted(run.agent.result) : []} scale={scale}
            result={run.agent?.result} pending={!run.agent} />}
        </div>
      )}
      <div className="cols">
        {has("single") && <WorkflowCol run={run} now={now} />}
        {has("agent") && <AgentCol run={run} now={now} />}
      </div>
    </div>
  );
}

const accepted = (r: Result): Cause[] => r.accepted.map((a) => ({ category: a.category!, amount: a.amount!, evidence_ids: a.evidence_ids! }));

function Lane({ name, kind, causes, scale, result, pending }: {
  name: string; kind: "ref" | "single" | "agent"; causes: Cause[]; scale: number; result?: Result; pending?: boolean;
}) {
  const { t } = useI18n();
  const used = causes.reduce((s, c) => s + size(c.amount), 0); // drawing width only
  return (
    <div className={`lane lane-${kind}`}>
      <div className="lane-n">{name}</div>
      <div className="lane-bar">
        {causes.map((c, i) => <Seg key={i} c={c} pct={(size(c.amount) / scale) * 100} kind={kind} />)}
        {used < scale - 0.001 && (
          <div className={`seg rest ${pending ? "pending" : ""}`} style={{ flexBasis: `${Math.max(0, 100 - (used / scale) * 100)}%` }}>
            {!pending && <span title={`${result ? $(result.unresolved) : ""} ${t.unexplained}`}>{result ? $(result.unresolved) : ""}{100 - (used / scale) * 100 > 22 ? ` ${t.unexplained}` : ""}</span>}
          </div>
        )}
      </div>
    </div>
  );
}

function Seg({ c, pct: p, kind }: { c: Cause; pct: number; kind: string }) {
  const { lang } = useI18n();
  const h = useHover(c.evidence_ids);
  const label = CATEGORY[lang][c.category] ?? c.category;
  return (
    <div className={`seg seg-${kind} ${h.active ? "hot" : ""}`} style={{ flexBasis: `${p}%` }} {...h.bind}
      title={`${label} · ${$(c.amount)} · ${c.evidence_ids.join(", ")}`}>
      <span className="seg-c">{label}</span>
      <span className="seg-a">{$(c.amount)} · {c.evidence_ids.join(" ")}</span>
    </div>
  );
}

// ---------------------------------------------------------------- columns --

function Score({ run, m }: { run: RunData; m: "single" | "agent" }) {
  const { t } = useI18n();
  const sc = run.scores?.[m];
  if (!sc) return null;
  return <div className={`score ${sc.exact ? "yes" : "no"}`}>{sc.exact ? `✓ ${t.right}` : `× ${t.wrong}`}</div>;
}

function WorkflowCol({ run, now }: { run: RunData; now: number }) {
  const { t } = useI18n();
  const s = run.single;
  const total = $(run.view.ledger.variance.replace("-", ""));
  return (
    <div className="col col-single">
      <div className="col-h"><h3>{t.workflow}</h3><p>{t.workflow_desc}</p></div>
      {!s ? (
        <p className="live-line">{run.singleStartedAt ? `${t.waiting_ai} ${secs((now - run.singleStartedAt) / 1000)}` : "…"}</p>
      ) : (
        <>
          <div className="big">{t.explained_of({ x: $(s.result.explained), total })}</div>
          <div className="status">{t.status[s.result.outcome] ?? s.result.outcome}</div>
          <Score run={run} m="single" />
          {s.error && <p className="err">{s.error}</p>}
          <Explanations r={s.result} />
          <p className="meta">{secs(s.latency_s)} · {s.called ? t.one_request : "—"}</p>
        </>
      )}
    </div>
  );
}

function AgentCol({ run, now }: { run: RunData; now: number }) {
  const { t, lang } = useI18n();
  const a = run.agent;
  const total = $(run.view.ledger.variance.replace("-", ""));
  const last = run.steps[run.steps.length - 1];
  return (
    <div className="col col-agent">
      <div className="col-h"><h3>{t.agent}</h3><p>{t.agent_desc}</p></div>
      {!a ? (
        run.agentStartedAt ? (
          <ol className="live-steps">
            {run.steps.map((s) => <li key={s.n}><span>{s.n}</span>{toolName(s, lang)}</li>)}
            <li className="now"><span>{run.steps.length + 1}</span>{t.waiting_ai} {secs((now - run.agentStartedAt) / 1000)}</li>
          </ol>
        ) : <p className="live-line">{last ? toolName(last, lang) : "…"}</p>
      ) : (
        <>
          <div className="big">{t.explained_of({ x: $(a.result.explained), total })}</div>
          <div className="status">{t.status[a.status] ?? a.status}
            {a.failure_reason && <> · {t.failed_reason[a.failure_reason] ?? a.failure_reason}</>}</div>
          <Score run={run} m="agent" />
          <Explanations r={a.result} />
          {a.abstain_reason && <p className="quote"><span>{t.in_its_words}</span>“{a.abstain_reason}”</p>}
          {a.questions.length > 0 && <div className="quote"><span>{t.asked}</span>{a.questions.map((q) => <p key={q}>“{q}”</p>)}</div>}
          <p className="meta">{secs(a.latency_s)} · {call(t.n_steps, { n: a.steps.length })}: {a.steps.map((s) => toolName(s, lang).toLowerCase()).join(" → ")}</p>
        </>
      )}
    </div>
  );
}

function Explanations({ r }: { r: Result }) {
  const { t } = useI18n();
  return (
    <>
      <div className="lbl">{t.accepted_h}</div>
      {r.accepted.length === 0 ? <p className="fine">{t.none_accepted}</p> : (
        <ul className="expl">{r.accepted.map((a, i) => <Expl key={i} a={a} ok />)}</ul>
      )}
      {r.rejected.length > 0 && (
        <>
          <div className="lbl">{t.rejected_h}</div>
          <ul className="expl rej">{r.rejected.map((a, i) => <Expl key={i} a={a} />)}</ul>
        </>
      )}
    </>
  );
}

function Expl({ a, ok }: { a: Assessment; ok?: boolean }) {
  const { lang } = useI18n();
  const p = a.proposal as Record<string, any>;
  const ids = idsOf(a);
  const h = useHover(ids);
  const cat = String(a.category ?? p?.category ?? "?");
  return (
    <li className={h.active ? "hot" : ""} {...h.bind}>
      <span className="e-c">{CATEGORY[lang][cat] ?? cat}</span>
      <span className="e-a">{$(String(a.amount ?? p?.amount ?? ""))}</span>
      <span className="e-i">{ids.join(" ")}</span>
      {!ok && <span className="e-why">{a.rejection_reasons.map((r) => REJECTION[lang][r.code] ?? r.code).join("; ")}</span>}
    </li>
  );
}

// ------------------------------------------------------- advanced: timing --

const LANE_H = 28, LABEL_W = 150, TOP = 18;

export function Timeline({ run, now }: { run: RunData; now: number }) {
  const { t, lang } = useI18n();
  const [ref, w] = useWidth<HTMLDivElement>();
  const live = run.phase === "running";
  const singleDur = run.single?.latency_s ?? (live && run.singleStartedAt ? (now - run.singleStartedAt) / 1000 : 0);
  let cum = 0;
  const blocks = run.steps.map((s) => { const b = { s, x0: cum, x1: cum + s.latency_s }; cum += s.latency_s; return b; });
  const pending = live && run.agentStartedAt && !run.agent ? Math.max(0, (now - run.agentStartedAt) / 1000 - cum) : 0;
  const max = Math.ceil(Math.max(singleDur, cum + pending, 5) / 5) * 5;
  const span = Math.max(100, w - LABEL_W - 90);
  const X = (s: number) => LABEL_W + (s / max) * span;
  const ticks = Array.from({ length: max / 5 + 1 }, (_, i) => i * 5);
  const hasSingle = run.methods.includes("single"), hasAgent = run.methods.includes("agent");
  const agentY = TOP + (hasSingle ? LANE_H + 24 : 0);
  const H = agentY + (hasAgent ? LANE_H + 24 : 0);
  return (
    <div ref={ref} className="tl">
      <svg width={w} height={H} role="img" aria-label={t.adv_timeline}>
        <defs>
          <pattern id="hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="5" className="hatch-line" />
          </pattern>
        </defs>
        {ticks.map((s) => (
          <g key={s}><line x1={X(s)} x2={X(s)} y1={12} y2={H} className="tick" /><text x={X(s)} y={9} className="tick-t" textAnchor="middle">{s}s</text></g>
        ))}
        {hasSingle && (
          <g transform={`translate(0 ${TOP})`}>
            <text x={0} y={LANE_H / 2 + 4} className="lane-t">{t.workflow}</text>
            {singleDur > 0 && <rect x={X(0)} y={0} width={Math.max(1, X(singleDur) - X(0))} height={LANE_H} className={run.single ? "blk single" : "blk pending"} />}
            {run.single && <text x={X(singleDur) + 6} y={LANE_H / 2 + 4} className="blk-after">{secs(run.single.latency_s)}</text>}
          </g>
        )}
        {hasAgent && (
          <g transform={`translate(0 ${agentY})`}>
            <text x={0} y={LANE_H / 2 + 4} className="lane-t agent">{t.agent}</text>
            {blocks.map(({ s, x0, x1 }) => <StepBlock key={s.n} s={s} x={X(x0)} w={X(x1) - X(x0)} label={toolName(s, lang)} />)}
            {pending > 0 && <rect x={X(cum)} y={0} width={Math.max(1, X(cum + pending) - X(cum))} height={LANE_H} className="blk pending" />}
            {run.agent && <text x={X(cum) + 6} y={LANE_H / 2 + 4} className="blk-after agent">{secs(run.agent.latency_s)}</text>}
          </g>
        )}
      </svg>
    </div>
  );
}

function StepBlock({ s, x, w, label }: { s: Step; x: number; w: number; label: string }) {
  const { lang } = useI18n();
  const h = useHover([...revealed(s), ...cited(s)]);
  const odd = s.note === "repeat" || s.note === "invalid_output";
  return (
    <g {...h.bind} className={`step ${h.active ? "hot" : ""}`}>
      <title>{`${s.n}. ${label} · ${secs(s.latency_s)}\n${summarize(s, lang)}`}</title>
      <rect x={x + 1} y={0} width={Math.max(1, w - 2)} height={LANE_H} className={`blk agent ${odd ? "odd" : ""}`} />
      <text x={x + 5} y={LANE_H / 2 + 4} className="blk-t">{w > 22 ? s.n : ""}</text>
      {revealed(s).length > 0 && <text x={x + 2} y={LANE_H + 13} className="blk-ids">+{revealed(s).join(" ")}</text>}
    </g>
  );
}

// -------------------------------------------------------- advanced: trace --

export function Trace({ steps, live }: { steps: Step[]; live: boolean }) {
  const { t } = useI18n();
  const [open, setOpen] = useState<number | null>(null);
  return (
    <ol className="trace">
      {steps.map((s) => <TraceRow key={s.n} s={s} open={open === s.n} toggle={() => setOpen(open === s.n ? null : s.n)} />)}
      {live && <li className="tr pending">{t.waiting_ai}</li>}
    </ol>
  );
}

function TraceRow({ s, open, toggle }: { s: Step; open: boolean; toggle: () => void }) {
  const { t, lang } = useI18n();
  const h = useHover([...revealed(s), ...cited(s)]);
  return (
    <li className={`tr ${h.active ? "hot" : ""}`} {...h.bind}>
      <button className="tr-line" onClick={toggle} aria-expanded={open}>
        <span className="tr-n">{s.n}</span>
        <span className="tr-a">{toolName(s, lang)}<code>{s.action ?? "—"}{s.note ? ` · ${s.note}` : ""}</code></span>
        <span className="tr-s">{summarize(s, lang)}</span>
        <span className="tr-m">{secs(s.latency_s)}</span>
      </button>
      {open && (
        <div className="tr-d">
          <div><div className="lbl">{t.args}</div><pre>{JSON.stringify(s.args, null, 1)}</pre></div>
          <div><div className="lbl">{t.result}</div><pre>{s.result ? JSON.stringify(s.result, null, 1) : t.finalize_note}</pre></div>
        </div>
      )}
    </li>
  );
}

// ------------------------------------------------- advanced: benchmark, tech --

export function Bench({ b }: { b: Benchmark | undefined }) {
  const { t } = useI18n();
  if (!b) return null;
  const sv = b.variants.pipeline_validated, av = b.variants.agent_validated;
  return (
    <div className="hist">
      <Prov kind="historical" />
      <p>{t.bench_line({ w: pct(sv?.exact_case_accuracy as number), a: pct(av?.exact_case_accuracy as number),
        ws: secs(b.usage.pipeline?.median_s), as: secs(b.usage.agent?.median_s) })}</p>
      <p className="fine">{t.bench_source}: <code>{b.source}</code> · {b.model}</p>
    </div>
  );
}

export function Tech({ run }: { run: RunData }) {
  const { t } = useI18n();
  const codes = (r?: Result) => r?.rejected.flatMap((a) => a.rejection_reasons.map((x) => x.code)).join(", ") || "—";
  return (
    <table className="oc">
      <thead><tr><th /><th>{t.workflow}</th><th className="agent">{t.agent}</th></tr></thead>
      <tbody>
        <tr><th>{t.tokens}</th><td>{run.single ? `${tokens(run.single.input_tokens)} / ${tokens(run.single.output_tokens)}` : "—"}</td>
          <td>{run.agent ? `${tokens(run.agent.input_tokens)} / ${tokens(run.agent.output_tokens)}` : "—"}</td></tr>
        <tr><th>outcome / status</th><td>{run.single?.result.outcome ?? "—"}</td><td>{run.agent ? `${run.agent.status}${run.agent.failure_reason ? ` (${run.agent.failure_reason})` : ""}` : "—"}</td></tr>
        <tr><th>{t.rule_codes}</th><td>{codes(run.single?.result)}</td><td>{codes(run.agent?.result)}</td></tr>
        <tr><th>{t.model}</th><td colSpan={2}>{run.model}</td></tr>
        <tr><th>{t.run_id}</th><td colSpan={2}><code>{run.run_id ?? "—"}</code></td></tr>
      </tbody>
    </table>
  );
}
