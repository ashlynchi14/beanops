import { useEffect, useState } from "react";
import { METHOD, call, useI18n } from "../i18n";
import { money } from "../format";
import type { RunData, View } from "../types";
import { More, Prov, Section, useHover } from "../ui";
import { citations, firstSeen } from "./derive";

/** The cash difference: the first thing the eye lands on. */
export function CashHero({ view }: { view: View }) {
  const { t } = useI18n();
  const l = view.ledger;
  const abs = l.variance.replace("-", "");
  return (
    <div className={`hero hero-${l.status}`}>
      <div className="hero-k">{t.cash_diff} <Prov kind="synthetic" /></div>
      <div className="hero-v">
        {l.status === "balanced" ? <span className="hero-amt">{t.balances}</span>
          : <><span className="hero-amt">${money(abs)}</span><span className="hero-dir">{l.status === "shortage" ? t.short : t.over}</span></>}
      </div>
      <div className="hero-sub">
        <span>{t.should_have} <b>${money(l.expected_cash)}</b></span>
        <span>{t.counted} <b>${money(l.counted_cash)}</b></span>
      </div>
      <More title={t.how_expected}>
        <div className="eq">
          <Term v={l.opening_float} k={t.eq.float} />
          <Op o="+" /><Term v={l.total_sales} k={t.eq.sales} />
          <Op o="−" /><Term v={l.card_payments} k={t.eq.card} />
          <Op o="−" /><Term v={l.expenses} k={t.eq.expenses} />
          <Op o="=" /><Term v={l.expected_cash} k={t.eq.expected} strong />
        </div>
        {view.transactions && <p className="fine">{t.exports_line(view.transactions)}</p>}
      </More>
    </div>
  );
}
const Term = ({ v, k, strong }: { v: string; k: string; strong?: boolean }) => (
  <div className={`term ${strong ? "strong" : ""}`}><b>${money(v)}</b><span>{k}</span></div>
);
const Op = ({ o }: { o: string }) => <span className="op">{o}</span>;

/** Shift records, Spanish originals with optional English translations, plus automatic (non-AI) checks. */
export function Records({ view }: { view: View }) {
  const { t, lang } = useI18n();
  const [showEn, setShowEn] = useState(lang === "en");
  useEffect(() => setShowEn(lang === "en"), [lang]);
  const f = view.findings;
  const addedBy = new Map<string, number>();
  view.changes.forEach((c, i) => c.added.forEach((id) => addedBy.set(id, i + 1)));
  const flags = (id: string): string[] => {
    const out: string[] = [];
    for (const [a, bs] of f.contradictions) if (a === id) out.push(call(t.flag.contradicts, { ids: bs.join(", ") }));
    for (const r of f.reversed) if (r.notes.includes(id)) out.push(call(t.flag.returned));
    for (const d of f.possible_duplicates) if (d.note === id) out.push(call(t.flag.duplicate, { id: d.expense }));
    for (const x of f.transactions) if (x.id === id) out.push(call(t.flag[x.kind] ?? x.kind));
    return out;
  };

  return (
    <Section title={t.records} note={t.records_note}
      aside={<label className="toggle"><input type="checkbox" checked={showEn} onChange={() => setShowEn(!showEn)} />{t.show_en}</label>}>
      <table className="ev">
        <thead>
          <tr><th className="c-id">ID</th><th>{t.col_record}</th><th className="num">{t.col_amount}</th><th className="c-flags">{t.col_checks}</th></tr>
        </thead>
        <tbody>
          {view.expenses.map((e) => (
            <Row key={e.id} id={e.id} className="exp">
              <td className="c-id">{e.id}<small>{t.src.receipt}</small></td>
              <td className="txt"><span lang="es">{e.description}</span>{showEn && e.description_en && <span className="tr-en" lang="en">{e.description_en}</span>}</td>
              <td className="num">${money(e.amount)}</td>
              <td className="flags"><span className="muted">{t.recorded_receipt}</span></td>
            </Row>
          ))}
          {view.evidence.map((e) => (
            <Row key={e.id} id={e.id} className={addedBy.has(e.id) ? "added" : ""}>
              <td className="c-id">{e.id}<small>{t.src[e.source]}</small>
                {addedBy.has(e.id) && <small className="by">{call(t.added_by, { n: addedBy.get(e.id) })}</small>}</td>
              <td className="txt"><span lang="es">{e.text}</span>{showEn && e.text_en && <span className="tr-en" lang="en">{e.text_en}</span>}</td>
              <td className="num">{e.amount ? `$${money(e.amount)}` : ""}{e.method && <small>{METHOD[lang][e.method] ?? e.method}</small>}</td>
              <td className="flags">{flags(e.id).map((x) => <span key={x}>{x}</span>)}</td>
            </Row>
          ))}
        </tbody>
      </table>
    </Section>
  );
}

function Row({ id, className, children }: { id: string; className?: string; children: React.ReactNode }) {
  const h = useHover([id]);
  return <tr className={`${className ?? ""} ${h.active ? "hot" : ""}`} {...h.bind}>{children}</tr>;
}

/** Advanced: which records each approach looked at and cited. */
export function UsageMatrix({ view, run }: { view: View; run: RunData }) {
  const { t } = useI18n();
  const single = citations(run.single?.result);
  const agent = citations(run.agent?.result);
  const seen = firstSeen(run.steps);
  const ref = new Set((view.scenario.expected ?? []).flatMap((c) => c.evidence_ids));
  const mark = (k?: "accepted" | "rejected") => k === "accepted" ? <span className="g-ok">● {t.used}</span> : k === "rejected" ? <span className="g-no">× {t.used_rej}</span> : null;
  return (
    <table className="mx">
      <thead><tr><th>ID</th><th>{t.correct}</th><th>{t.workflow}</th><th className="agent">{t.agent}</th></tr></thead>
      <tbody>
        {view.evidence.map((e) => (
          <MxRow key={e.id} id={e.id}>
            <td className="c-id">{e.id}</td>
            <td>{ref.has(e.id) ? "●" : ""}</td>
            <td>{mark(single.get(e.id))}</td>
            <td className="agent">{seen.has(e.id) && <span className="seen">{t.looked} ({seen.get(e.id)})</span>} {mark(agent.get(e.id))}</td>
          </MxRow>
        ))}
      </tbody>
    </table>
  );
}
function MxRow({ id, children }: { id: string; children: React.ReactNode }) {
  const h = useHover([id]);
  return <tr className={h.active ? "hot" : ""} {...h.bind}>{children}</tr>;
}
