import { useI18n } from "../i18n";
import { money } from "../format";
import type { RunData, View } from "../types";
import { useHover } from "../ui";
import { citations, firstSeen } from "./derive";

export function LedgerStrip({ view }: { view: View }) {
  const { t } = useI18n();
  const l = view.ledger;
  const status = { balanced: t.balanced, shortage: t.shortage, overage: t.overage }[l.status];
  return (
    <div className="ledger">
      <Term v={l.opening_float} k={t.opening} />
      <Op o="+" /><Term v={l.total_sales} k={t.sales} />
      <Op o="−" /><Term v={l.card_payments} k={t.card} />
      <Op o="−" /><Term v={l.expenses} k={t.expenses} />
      <Op o="=" /><Term v={l.expected_cash} k={t.expected} strong />
      <span className="ledger-sep" />
      <Term v={l.counted_cash} k={t.counted} strong />
      <span className="ledger-sep" />
      <div className={`term gap gap-${l.status}`}>
        <b>{money(l.variance, true)}</b><span>{t.gap} · {status}</span>
      </div>
    </div>
  );
}
const Term = ({ v, k, strong }: { v: string; k: string; strong?: boolean }) => (
  <div className={`term ${strong ? "strong" : ""}`}><b>{money(v)}</b><span>{k}</span></div>
);
const Op = ({ o }: { o: string }) => <span className="op">{o}</span>;

export function EvidenceMatrix({ view, run }: { view: View; run: RunData | null }) {
  const { t } = useI18n();
  const f = view.findings;
  const addedBy = new Map<string, number>();
  view.changes.forEach((c, i) => c.added.forEach((id) => addedBy.set(id, i + 1)));
  const flags = (id: string): string[] => {
    const out: string[] = [];
    for (const [a, bs] of f.contradictions) if (a === id) out.push(`${t.f_contra} ${bs.join(",")}`);
    for (const r of f.reversed) if (r.notes.includes(id)) out.push(`${t.f_rev} ${money(r.amount)}`);
    for (const d of f.possible_duplicates) if (d.note === id) out.push(`${t.f_dup} ${d.expense}`);
    for (const x of f.transactions) if (x.id === id) out.push(`${t.f_tx[x.kind] ?? x.kind} · ${x.refs.join(" ")}`);
    return out;
  };
  const ref = new Set((view.scenario.expected ?? []).flatMap((c) => c.evidence_ids));
  const single = citations(run?.single?.result);
  const agent = citations(run?.agent?.result);
  const seen = firstSeen(run?.steps ?? []);
  const showRun = !!run;

  return (
    <table className="ev">
      <thead>
        <tr>
          <th className="c-id">{t.col_id}</th><th className="c-src">{t.col_src}</th><th>{t.col_text}</th>
          <th className="num">{t.col_amt}</th><th>{t.col_flags}</th>
          <th className="c-g">{t.col_ref}</th>
          {showRun && <th className="c-g">{t.col_single}</th>}
          {showRun && <th className="c-g c-agent">{t.col_agent}</th>}
        </tr>
      </thead>
      <tbody>
        {view.expenses.map((e) => (
          <Row key={e.id} id={e.id} className="exp">
            <td className="c-id">{e.id}</td><td className="c-src">receipt</td><td className="txt">{e.description}</td>
            <td className="num">{money(e.amount)}</td><td className="flags"><span>recorded, already subtracted</span></td>
            <td className="c-g" />{showRun && <td className="c-g" />}{showRun && <td className="c-g" />}
          </Row>
        ))}
        {view.evidence.map((e) => (
          <Row key={e.id} id={e.id} className={addedBy.has(e.id) ? "added" : ""}>
            <td className="c-id">{e.id}{addedBy.has(e.id) && <sup>{String(addedBy.get(e.id)).padStart(2, "0")}</sup>}</td>
            <td className="c-src">{e.source === "note" ? t.src_note : t.src_tx}</td>
            <td className="txt" lang="es">{e.text}</td>
            <td className="num">{e.amount ? money(e.amount) : ""}{e.method && <small>{e.method}</small>}</td>
            <td className="flags">{flags(e.id).map((x) => <span key={x}>{x}</span>)}</td>
            <td className="c-g">{ref.has(e.id) ? <Glyph k="ref" /> : ""}</td>
            {showRun && <td className="c-g">{single.has(e.id) ? <Glyph k={single.get(e.id)!} /> : ""}</td>}
            {showRun && (
              <td className="c-g c-agent">
                {seen.has(e.id) && <span className="seen" title={`retrieved at step ${seen.get(e.id)}`}>s{seen.get(e.id)}</span>}
                {agent.has(e.id) && <Glyph k={agent.get(e.id)!} />}
              </td>
            )}
          </Row>
        ))}
      </tbody>
    </table>
  );
}

function Row({ id, className, children }: { id: string; className?: string; children: React.ReactNode }) {
  const h = useHover([id]);
  return <tr className={`${className ?? ""} ${h.active ? "hot" : ""}`} {...h.bind}>{children}</tr>;
}

export function Glyph({ k }: { k: "ref" | "accepted" | "rejected" }) {
  const title = { ref: "cited by the reference answer", accepted: "cited by an accepted explanation", rejected: "cited by a rejected proposal" }[k];
  return <span className={`glyph g-${k}`} title={title}>{k === "rejected" ? "×" : "●"}</span>;
}
