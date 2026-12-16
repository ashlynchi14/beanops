import { useState } from "react";
import { CATEGORY, REJECTION, useI18n } from "../i18n";
import { money, pct, secs, size, tokens } from "../format";
import type { Assessment, Benchmark, Cause, Result, RunData, Step } from "../types";
import { Prov, useHover, useWidth } from "../ui";
import { cited, revealed, summarize, toolShort } from "./derive";

// ------------------------------------------------------------- timeline --

const LANE_H = 30, LABEL_W = 96, TOP = 18;

export function Timeline({ run, now }: { run: RunData; now: number }) {
  const { t } = useI18n();
  const [ref, w] = useWidth<HTMLDivElement>();
  const live = run.phase === "running";
  const singleDur = run.single?.latency_s ?? (live && run.singleStartedAt ? (now - run.singleStartedAt) / 1000 : 0);
  let cum = 0;
  const blocks = run.steps.map((s) => { const b = { s, x0: cum, x1: cum + s.latency_s }; cum += s.latency_s; return b; });
  const pending = live && run.agentStartedAt && !run.agent ? Math.max(0, (now - run.agentStartedAt) / 1000 - cum) : 0;
  const total = Math.max(singleDur, cum + pending, 5);
  const max = Math.ceil(total / 5) * 5;
  const span = Math.max(100, w - LABEL_W - 190); // room for the end labels
  const X = (s: number) => LABEL_W + (s / max) * span;
  const ticks = Array.from({ length: max / 5 + 1 }, (_, i) => i * 5);
  const hasSingle = run.methods.includes("single"), hasAgent = run.methods.includes("agent");
  const agentY = TOP + (hasSingle ? LANE_H + 26 : 0);
  const H = agentY + (hasAgent ? LANE_H + 26 : 0);

  return (
    <div ref={ref} className="tl">
      <svg width={w} height={H}>
        <defs>
          <pattern id="hatch" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="5" className="hatch-line" />
          </pattern>
        </defs>
        {ticks.map((s) => (
          <g key={s}>
            <line x1={X(s)} x2={X(s)} y1={12} y2={H} className="tick" />
            <text x={X(s)} y={9} className="tick-t" textAnchor="middle">{s}s</text>
          </g>
        ))}
        {hasSingle && (
          <g transform={`translate(0 ${TOP})`}>
            <text x={0} y={LANE_H / 2 + 4} className="lane-t">{t.single}</text>
            {singleDur > 0 && (
              <rect x={X(0)} y={0} width={Math.max(1, X(singleDur) - X(0))} height={LANE_H}
                className={run.single ? "blk single" : "blk pending"} />
            )}
            {run.single && (
              <text x={X(singleDur) + 6} y={LANE_H / 2 + 4} className="blk-after">
                {run.single.called ? `1 call · ${secs(run.single.latency_s)} · ${tokens(run.single.input_tokens)} tok in` : "no call needed"}
              </text>
            )}
          </g>
        )}
        {hasAgent && (
          <g transform={`translate(0 ${agentY})`}>
            <text x={0} y={LANE_H / 2 + 4} className="lane-t agent">{t.agent}</text>
            {blocks.map(({ s, x0, x1 }) => <StepBlock key={s.n} s={s} x={X(x0)} w={X(x1) - X(x0)} />)}
            {pending > 0 && <rect x={X(cum)} y={0} width={Math.max(1, X(cum + pending) - X(cum))} height={LANE_H} className="blk pending" />}
            {run.agent && (
              <text x={X(cum) + 6} y={LANE_H / 2 + 4} className="blk-after agent">
                {run.agent.steps.length} {t.steps} · {secs(run.agent.latency_s)} · {tokens(run.agent.input_tokens)} tok in
              </text>
            )}
          </g>
        )}
        {live && <line x1={X(Math.max(singleDur, cum + pending))} x2={X(Math.max(singleDur, cum + pending))} y1={12} y2={H} className="now" />}
      </svg>
    </div>
  );
}

function StepBlock({ s, x, w }: { s: Step; x: number; w: number }) {
  const ids = [...revealed(s), ...cited(s)];
  const h = useHover(ids);
  const odd = s.note === "repeat" || s.note === "invalid_output";
  const label = toolShort(s.action) + (s.note === "forced_final" ? "*" : "");
  return (
    <g {...h.bind} className={`step ${h.active ? "hot" : ""}`}>
      <title>{`${s.n}. ${s.action ?? "invalid output"} · ${secs(s.latency_s)}\n${summarize(s)}`}</title>
      <rect x={x + 1} y={0} width={Math.max(1, w - 2)} height={LANE_H} className={`blk agent ${odd ? "odd" : ""} ${s.action === "finalize_investigation" ? "fin" : ""}`} />
      {w > label.length * 6.6 + 12 && <text x={x + 6} y={LANE_H / 2 + 4} className="blk-t">{label}</text>}
      {revealed(s).length > 0 && <text x={x + 2} y={LANE_H + 13} className="blk-ids">+{revealed(s).join(" ")}</text>}
    </g>
  );
}

// ----------------------------------------------------------- allocation --

export function Allocation({ run }: { run: RunData }) {
  const { t } = useI18n();
  const scale = size(run.view.ledger.variance);
  if (scale === 0) return <p className="fine">{t.nothing_to_allocate}</p>;
  const expected = run.view.scenario.expected;
  return (
    <div className="alloc">
      <div className="alloc-scale"><span>0</span><span>{money(run.view.ledger.variance.replace("-", ""))} = |{t.gap}|</span></div>
      {expected && <Lane name={t.lane_ref} kind="ref" causes={expected} scale={scale} />}
      {run.single && <Lane name={t.single} kind="single" causes={accepted(run.single.result)} scale={scale} result={run.single.result} />}
      {run.agent && <Lane name={t.agent} kind="agent" causes={accepted(run.agent.result)} scale={scale} result={run.agent.result} />}
      {run.phase === "running" && !run.agent && run.methods.includes("agent") && <Lane name={t.agent} kind="agent" causes={[]} scale={scale} pending />}
    </div>
  );
}

const accepted = (r: Result): Cause[] => r.accepted.map((a) => ({ category: a.category!, amount: a.amount!, evidence_ids: a.evidence_ids! }));

function Lane({ name, kind, causes, scale, result, pending }: {
  name: string; kind: "ref" | "single" | "agent"; causes: Cause[]; scale: number; result?: Result; pending?: boolean;
}) {
  const { t, lang } = useI18n();
  const used = causes.reduce((s, c) => s + size(c.amount), 0); // drawing width only
  return (
    <div className={`lane lane-${kind}`}>
      <div className="lane-n">{name}</div>
      <div className="lane-bar">
        {causes.map((c, i) => <Seg key={i} c={c} pct={(size(c.amount) / scale) * 100} kind={kind} />)}
        {used < scale - 0.001 && (
          <div className={`seg rest ${pending ? "pending" : ""}`} style={{ flexBasis: `${Math.max(0, 100 - (used / scale) * 100)}%` }}>
            {result && <span>{t.unresolved} {money(result.unresolved)}</span>}
          </div>
        )}
      </div>
      {result && result.rejected.length > 0 && (
        <ul className="rej">
          {result.rejected.map((a, i) => <Rejected key={i} a={a} lang={lang} />)}
        </ul>
      )}
    </div>
  );
}

function Seg({ c, pct: p, kind }: { c: Cause; pct: number; kind: string }) {
  const { lang } = useI18n();
  const h = useHover(c.evidence_ids);
  return (
    <div className={`seg seg-${kind} ${h.active ? "hot" : ""}`} style={{ flexBasis: `${p}%` }} {...h.bind}
      title={`${CATEGORY[lang][c.category] ?? c.category} · ${money(c.amount)} · ${c.evidence_ids.join(", ")}`}>
      <span className="seg-c">{CATEGORY[lang][c.category] ?? c.category}</span>
      <span className="seg-a">{money(c.amount)} · {c.evidence_ids.join(" ")}</span>
    </div>
  );
}

function Rejected({ a, lang }: { a: Assessment; lang: "en" | "es" }) {
  const p = a.proposal as Record<string, any>;
  const ids: string[] = (a.evidence_ids ?? p?.evidence_ids ?? []).map(String);
  const h = useHover(ids);
  const cat = String(a.category ?? p?.category ?? "?");
  return (
    <li className={h.active ? "hot" : ""} {...h.bind}>
      <s>{CATEGORY[lang][cat] ?? cat} {money(String(a.amount ?? p?.amount ?? ""))} [{ids.join(",")}]</s>
      <em>{a.rejection_reasons.map((r) => (lang === "es" ? r.message : REJECTION.en[r.code] ?? r.code)).join("; ")}</em>
    </li>
  );
}

// ------------------------------------------------------------- outcomes --

export function Outcomes({ run }: { run: RunData }) {
  const { t } = useI18n();
  const s = run.single, a = run.agent;
  const statusWord = (st: string) => (t as any)[`status_${st}`] ?? st;
  const exact = (m: string) => {
    const sc = run.scores?.[m];
    if (!sc) return run.view.scenario.expected == null ? "—" : "";
    return <span className={sc.exact ? "yes" : "no"}>{sc.exact ? `✓ ${t.exact}` : `× ${t.not_exact}`}</span>;
  };
  const rows: [string, React.ReactNode, React.ReactNode][] = [
    [t.verdict, s ? (s.error ? <span className="no">error</span> : s.result.outcome.replace(/_/g, " ")) : "…",
      a ? <>{statusWord(a.status)}{a.failure_reason && <em> · {a.failure_reason}</em>}</> : "…"],
    [t.effect, exact("single"), exact("agent")],
    [t.explained, s ? money(s.result.explained) : "…", a ? money(a.result.explained) : "…"],
    [t.unresolved, s ? money(s.result.unresolved) : "…", a ? money(a.result.unresolved) : "…"],
    [t.calls, s ? (s.called ? "1" : "0") : "…", a ? `${a.steps.length}` : `${run.steps.length}…`],
    ["tokens in / out", s ? `${tokens(s.input_tokens)} / ${tokens(s.output_tokens)}` : "…", a ? `${tokens(a.input_tokens)} / ${tokens(a.output_tokens)}` : "…"],
    ["latency", s ? secs(s.latency_s) : "…", a ? secs(a.latency_s) : "…"],
  ];
  return (
    <div className="outcomes">
      <table className="oc">
        <thead><tr><th /><th>{t.single}</th><th className="agent">{t.agent}</th></tr></thead>
        <tbody>
          {rows.filter(() => true).map(([k, x, y]) => (
            <tr key={k}><th>{k}</th><td>{run.methods.includes("single") ? x : "—"}</td><td>{run.methods.includes("agent") ? y : "—"}</td></tr>
          ))}
        </tbody>
      </table>
      {s?.error && <p className="err">{s.error}</p>}
      {a?.abstain_reason && <p className="quote"><span>{t.abstain_reason}</span>“{a.abstain_reason}”</p>}
      {a && a.questions.length > 0 && (
        <div className="quote"><span>{t.questions}</span>{a.questions.map((q) => <p key={q} lang="es">“{q}”</p>)}</div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- trace --

export function Trace({ steps, live }: { steps: Step[]; live: boolean }) {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <ol className="trace">
      {steps.map((s) => <TraceRow key={s.n} s={s} open={open === s.n} toggle={() => setOpen(open === s.n ? null : s.n)} />)}
      {live && <li className="tr pending"><span className="tr-n">{String(steps.length + 1).padStart(2, "0")}</span><span className="tr-a">waiting for the model…</span></li>}
    </ol>
  );
}

function TraceRow({ s, open, toggle }: { s: Step; open: boolean; toggle: () => void }) {
  const h = useHover([...revealed(s), ...cited(s)]);
  return (
    <li className={`tr ${h.active ? "hot" : ""} ${s.note ? "noted" : ""}`} {...h.bind}>
      <button className="tr-line" onClick={toggle}>
        <span className="tr-n">{String(s.n).padStart(2, "0")}</span>
        <span className="tr-a">{s.action ?? "—"}{s.note && <em> {s.note}</em>}</span>
        <span className="tr-s">{summarize(s)}</span>
        <span className="tr-m">{secs(s.latency_s)} · {tokens(s.input_tokens)}</span>
      </button>
      {open && (
        <div className="tr-d">
          <div><div className="lbl">args (model)</div><pre>{JSON.stringify(s.args, null, 1)}</pre></div>
          <div><div className="lbl">result (code)</div><pre>{s.result ? JSON.stringify(s.result, null, 1) : "— (finalize: validated after the loop)"}</pre></div>
        </div>
      )}
    </li>
  );
}

// ----------------------------------------------------------- historical --

export function HistoricalLine({ b }: { b: Benchmark | undefined }) {
  const { t } = useI18n();
  if (!b) return null;
  const sv = b.variants.pipeline_validated, av = b.variants.agent_validated;
  return (
    <div className="hist">
      <Prov kind="historical" />
      <span className="hist-l">{b.label} · {b.model}</span>
      <span>{t.hist_line({
        single: pct(sv?.exact_case_accuracy as number), agent: pct(av?.exact_case_accuracy as number),
        ms: secs(b.usage.pipeline?.median_s), ma: secs(b.usage.agent?.median_s),
      })}</span>
      <code>{b.source}</code>
    </div>
  );
}
