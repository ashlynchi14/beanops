import { useState } from "react";
import { CATEGORY, PERTURBATION, useI18n } from "../i18n";
import { money } from "../format";
import type { Base, Catalog, Change, View } from "../types";
import { Prov, useHover } from "../ui";

const DEFAULT_AMOUNT: Record<string, string> = { hidden_expense: "120", record_receipt: "184", withdrawal_returned: "200", count_error: "-20" };

export function Composer({ bases, catalog, baseId, setBaseId, changes, setChanges, view, error }: {
  bases: Base[]; catalog: Catalog | null; baseId: string; setBaseId: (b: string) => void;
  changes: Change[]; setChanges: (c: Change[]) => void; view: View | null; error: string | null;
}) {
  const { t, lang } = useI18n();
  const [params, setParams] = useState<Record<string, Record<string, string>>>({});
  const p = (kind: string, key: string) => params[kind]?.[key] ?? (key === "amount" ? DEFAULT_AMOUNT[kind] ?? "" : catalog?.items[0] ?? "");
  const setP = (kind: string, key: string, v: string) => setParams({ ...params, [kind]: { ...params[kind], [key]: v } });
  const groups = [["cause", t.g_cause], ["trap", t.g_trap], ["setup", t.g_setup]] as const;

  return (
    <aside className="rail">
      <div className="rail-block">
        <div className="lbl">{t.base} <Prov kind="synthetic" /></div>
        <select value={baseId} onChange={(e) => { setBaseId(e.target.value); setChanges([]); }}>
          <optgroup label="Lab">
            {bases.filter((b) => !b.base_id.startsWith("dev:")).map((b) => <option key={b.base_id} value={b.base_id}>{b.title}</option>)}
          </optgroup>
          <optgroup label="Development cases">
            {bases.filter((b) => b.base_id.startsWith("dev:")).map((b) => (
              <option key={b.base_id} value={b.base_id}>{b.base_id.slice(4)} — {b.title}</option>
            ))}
          </optgroup>
        </select>
        <p className="fine">{t.experiments}</p>
      </div>

      <div className="rail-block">
        <div className="lbl">{t.perturb}</div>
        {groups.map(([g, title]) => (
          <div key={g} className="pgroup">
            <div className="pgroup-t">{title}</div>
            {catalog?.perturbations.filter((x) => x.group === g).map((x) => {
              const why = view?.availability[x.kind];
              return (
                <div key={x.kind} className={`prow ${why ? "dis" : ""}`} title={why ?? ""}>
                  <span className="pname">{PERTURBATION[lang][x.kind]}</span>
                  <span className="pparams">
                    {x.params.includes("amount") && (
                      <input aria-label={t.amount} value={p(x.kind, "amount")} onChange={(e) => setP(x.kind, "amount", e.target.value)} />
                    )}
                    {x.params.includes("item") && (
                      <select aria-label={t.item} value={p(x.kind, "item")} onChange={(e) => setP(x.kind, "item", e.target.value)}>
                        {catalog.items.map((i) => <option key={i}>{i}</option>)}
                      </select>
                    )}
                  </span>
                  <button className="padd" disabled={!!why} aria-label={`${t.add} ${x.label}`}
                    onClick={() => setChanges([...changes, { kind: x.kind, params: Object.fromEntries(x.params.map((k) => [k, p(x.kind, k)])) }])}>+</button>
                  {why && <span className="pwhy">{why}</span>}
                </div>
              );
            })}
          </div>
        ))}
      </div>

      <div className="rail-block">
        <div className="lbl">{t.changes}{changes.length > 0 && <button className="link" onClick={() => setChanges([])}>{t.reset}</button>}</div>
        {error && <p className="err">{error}</p>}
        {!view?.changes.length && <p className="fine">{t.no_changes}</p>}
        <ol className="changes">
          {view?.changes.map((c, i) => <ChangeItem key={i} i={i} c={c} onRemove={() => setChanges(changes.filter((_, j) => j !== i))} />)}
        </ol>
      </div>

      <div className="rail-block">
        <div className="lbl">{t.reference}</div>
        {view?.scenario.expected == null ? <p className="fine">{t.no_reference}</p>
          : view.scenario.expected.length === 0 ? <p className="fine">{t.ref_empty}</p>
          : <ul className="ref">
              {view.scenario.expected.map((c, i) => (
                <li key={i}><span>{CATEGORY[lang][c.category] ?? c.category}</span><b>{money(c.amount)}</b><em>{c.evidence_ids.join(" ")}</em></li>
              ))}
            </ul>}
        {view?.reference_problems.map((p) => <p key={p} className="err">{p}</p>)}
      </div>
    </aside>
  );
}

function ChangeItem({ i, c, onRemove }: { i: number; c: View["changes"][number]; onRemove: () => void }) {
  const { lang, t } = useI18n();
  const h = useHover(c.added);
  return (
    <li className={`chg chg-${c.group} ${h.active ? "hot" : ""}`} {...h.bind}>
      <span className="chg-n">{String(i + 1).padStart(2, "0")}</span>
      <div>
        <div className="chg-t">{PERTURBATION[lang][c.kind] ?? c.label} {c.added.length > 0 && <em>{c.added.join(" ")}</em>}</div>
        <div className="chg-s">{c.summary}</div>
        <div className="chg-e">{t.effect}: {c.expected_effect}</div>
      </div>
      <button className="x" onClick={onRemove} aria-label={t.remove}>×</button>
    </li>
  );
}
