import { useState } from "react";
import { CATEGORY, CHANGE, ITEM, NEEDS, PROBLEM, SCENARIO, useI18n } from "../i18n";
import { money } from "../format";
import type { AppliedChange, Base, Catalog, Change, View } from "../types";
import { Prov, useHover } from "../ui";

const DEFAULT_AMOUNT: Record<string, string> = { hidden_expense: "120", record_receipt: "184", withdrawal_returned: "200", count_error: "-20" };

/** Facts from the API with amounts formatted for reading. */
export function readable(f: Record<string, any>) {
  const out: Record<string, any> = { ...f };
  if (typeof f.amount === "string") out.amount = `$${money(f.amount)}`;
  return out;
}

export function Composer({ bases, catalog, baseId, setBaseId, changes, setChanges, view, error }: {
  bases: Base[]; catalog: Catalog | null; baseId: string; setBaseId: (b: string) => void;
  changes: Change[]; setChanges: (c: Change[]) => void; view: View | null; error: string | null;
}) {
  const { t, lang } = useI18n();
  const [params, setParams] = useState<Record<string, Record<string, string>>>({});
  const p = (kind: string, key: string) => params[kind]?.[key] ?? (key === "amount" ? DEFAULT_AMOUNT[kind] ?? "" : catalog?.items[0] ?? "");
  const setP = (kind: string, key: string, v: string) => setParams({ ...params, [kind]: { ...params[kind], [key]: v } });
  const name = (id: string) => SCENARIO[lang][id]?.[0] ?? id;
  const groups = [["cause", t.g_cause], ["trap", t.g_trap], ["setup", t.g_setup]] as const;
  const lab = bases.filter((b) => !b.base_id.startsWith("dev:"));
  const dev = bases.filter((b) => b.base_id.startsWith("dev:"));

  return (
    <aside className="rail">
      <div className="rail-block">
        <div className="lbl"><span className="num-dot">1</span>{t.step1}</div>
        <select value={baseId} onChange={(e) => { setBaseId(e.target.value); setChanges([]); }} aria-label={t.step1}>
          <optgroup label={lang === "es" ? "Para experimentar" : "For experimenting"}>
            {lab.map((b) => <option key={b.base_id} value={b.base_id}>{name(b.base_id)}</option>)}
          </optgroup>
          <optgroup label={lang === "es" ? "Situaciones de práctica" : "Practice situations"}>
            {dev.map((b) => <option key={b.base_id} value={b.base_id}>{name(b.base_id)}</option>)}
          </optgroup>
        </select>
        <p className="desc">{SCENARIO[lang][baseId]?.[1]}</p>
        <p className="fine"><Prov kind="synthetic" /> {t.experiments}</p>
      </div>

      <div className="rail-block">
        <div className="lbl"><span className="num-dot">2</span>{t.step2}</div>
        {groups.map(([g, title]) => (
          <div key={g} className="pgroup">
            <div className="pgroup-t">{title}</div>
            {catalog?.perturbations.filter((x) => x.group === g).map((x) => {
              const blocked = view?.availability[x.kind];
              const [label, desc] = PROBLEM[lang][x.kind] ?? [x.label, ""];
              const add = () => setChanges([...changes, { kind: x.kind, params: Object.fromEntries(x.params.map((k) => [k, p(x.kind, k)])) }]);
              return (
                <div key={x.kind} className={`prow ${blocked ? "dis" : ""}`}>
                  <div className="pmain">
                    <span className="pname">{label}</span>
                    <span className="pdesc">{blocked ? NEEDS[lang][x.kind] ?? blocked : desc}</span>
                  </div>
                  <span className="pparams">
                    {x.params.includes("amount") && (
                      <label className="amt">$<input aria-label={`${label}: ${t.amount}`} inputMode="decimal" value={p(x.kind, "amount")}
                        onChange={(e) => setP(x.kind, "amount", e.target.value)} /></label>
                    )}
                    {x.params.includes("item") && (
                      <select aria-label={`${label}: ${t.item}`} value={p(x.kind, "item")} onChange={(e) => setP(x.kind, "item", e.target.value)}>
                        {catalog.items.map((i) => <option key={i} value={i}>{ITEM[lang][i] ?? i}</option>)}
                      </select>
                    )}
                  </span>
                  <button className="padd" disabled={!!blocked} aria-label={`${t.add}: ${label}`} onClick={add}>+</button>
                </div>
              );
            })}
          </div>
        ))}
      </div>

      <div className="rail-block">
        <div className="lbl">{t.your_changes}{changes.length > 0 && <button className="link" onClick={() => setChanges([])}>{t.reset}</button>}</div>
        {error && <p className="err">{error}</p>}
        {!view?.changes.length && <p className="fine">{t.no_changes}</p>}
        <ol className="changes">
          {view?.changes.map((c, i) => <ChangeItem key={i} i={i} c={c} onRemove={() => setChanges(changes.filter((_, j) => j !== i))} />)}
        </ol>
      </div>

      <div className="rail-block">
        <div className="lbl">{t.correct}</div>
        {view?.scenario.expected == null ? <p className="fine">{t.correct_unknown}</p>
          : view.scenario.expected.length === 0 ? <p className="fine">{t.correct_none}</p>
          : <ul className="ref">
              {view.scenario.expected.map((c, i) => <RefItem key={i} c={c} />)}
            </ul>}
      </div>
    </aside>
  );
}

function RefItem({ c }: { c: { category: string; amount: string; evidence_ids: string[] } }) {
  const { lang } = useI18n();
  const h = useHover(c.evidence_ids);
  return (
    <li className={h.active ? "hot" : ""} {...h.bind}>
      <span>{CATEGORY[lang][c.category] ?? c.category}</span><b>${money(c.amount)}</b><em>{c.evidence_ids.join(" ")}</em>
    </li>
  );
}

function ChangeItem({ i, c, onRemove }: { i: number; c: AppliedChange; onRemove: () => void }) {
  const { lang, t } = useI18n();
  const h = useHover(c.added);
  const [describe, effect] = CHANGE[lang][c.kind] ?? [() => c.summary, c.expected_effect];
  return (
    <li className={`chg chg-${c.group} ${h.active ? "hot" : ""}`} {...h.bind}>
      <span className="chg-n">{String(i + 1).padStart(2, "0")}</span>
      <div>
        <div className="chg-t">{PROBLEM[lang][c.kind]?.[0] ?? c.label}</div>
        <div className="chg-s">{describe(readable(c.facts))}</div>
        <div className="chg-e">→ {effect}</div>
      </div>
      <button className="x" onClick={onRemove} aria-label={`${t.remove} ${i + 1}`}>×</button>
    </li>
  );
}
