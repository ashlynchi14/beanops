// Pure helpers that read run data for display. No money arithmetic.
import { TOOL, type Lang } from "../i18n";
import type { Assessment, Result, Step } from "../types";

export const toolName = (s: Step, lang: Lang) => TOOL[lang][s.action ?? "invalid"] ?? s.action ?? "";

/** Evidence ids a tool result revealed (what the agent could see after this step). */
export function revealed(step: Step): string[] {
  const r = step.result as Record<string, any> | null;
  if (!r || step.note === "repeat") return [];
  if (step.action === "search_shift_notes") return (r.results ?? []).map((x: any) => x.id);
  if (step.action === "compare_transactions") return (r.mismatches ?? []).map((x: any) => x.id);
  return [];
}

/** Evidence ids the model itself named in this step's arguments. */
export function cited(step: Step): string[] {
  const a = step.args as Record<string, any>;
  const ids = new Set<string>((a.evidence_ids ?? []).map(String));
  for (const e of a.explanations ?? []) for (const i of e?.evidence_ids ?? []) ids.add(String(i));
  return [...ids];
}

export function firstSeen(steps: Step[]): Map<string, number> {
  const m = new Map<string, number>();
  for (const s of steps) for (const id of revealed(s)) if (!m.has(id)) m.set(id, s.n);
  return m;
}

export const idsOf = (a: Assessment) => (a.evidence_ids ?? (a.proposal?.evidence_ids as string[] | undefined) ?? []).map(String);

export function citations(result: Result | undefined): Map<string, "accepted" | "rejected"> {
  const m = new Map<string, "accepted" | "rejected">();
  if (!result) return m;
  for (const a of result.rejected) for (const i of idsOf(a)) m.set(i, "rejected");
  for (const a of result.accepted) for (const i of idsOf(a)) m.set(i, "accepted");
  return m;
}

const W = {
  en: { repeat: "same call as before; not run again", invalid: "the reply was not a valid action", none: "nothing found",
    of: "of", noData: "no tablet/Clip data for this shift", matched: "matched", unmatched: "unmatched", receipts: "recorded receipt(s)",
    noContra: "no contradictions", returnedBy: "put back according to", draft: "draft", ok: "accepted", no: "rejected",
    left: "unexplained if final", empty: "empty draft", abstain: "no explanation; reason" },
  es: { repeat: "misma llamada que antes; no se repitió", invalid: "la respuesta no era una acción válida", none: "nada encontrado",
    of: "de", noData: "no hay datos de tablet/Clip en este turno", matched: "emparejadas", unmatched: "sin pareja", receipts: "recibo(s) registrados",
    noContra: "sin contradicciones", returnedBy: "regresado según", draft: "borrador", ok: "aceptada", no: "rechazada",
    left: "sin explicar si fuera final", empty: "borrador vacío", abstain: "sin explicación; motivo" },
};

/** One-line, factual summary of what a step did and what the code returned. */
export function summarize(step: Step, lang: Lang): string {
  const w = W[lang];
  const r = step.result as Record<string, any> | null;
  if (step.note === "invalid_output") return w.invalid;
  if (step.note === "repeat") return w.repeat;
  if (step.action === "finalize_investigation") {
    const ex = (step.args.explanations as any[]) ?? [];
    return ex.length ? ex.map((e) => `${e.amount} [${(e.evidence_ids ?? []).join(",")}]`).join("; ")
      : `${w.abstain}: “${String(step.args.abstain_reason ?? "")}”`;
  }
  if (!r) return "";
  switch (step.action) {
    case "search_shift_notes": {
      const ids = (r.results ?? []).map((x: any) => x.id).join(" ");
      return `${r.query ? `“${r.query}” → ` : ""}${ids || w.none} (${w.of} ${r.total_notes})`;
    }
    case "compare_transactions":
      return r.available ? `${r.matched_card_sales} ${w.matched}; ${w.unmatched}: ${(r.mismatches ?? []).map((x: any) => x.id).join(" ") || "—"}` : w.noData;
    case "search_receipts":
      return `${(r.results ?? []).length} ${w.receipts}${(r.results ?? []).map((x: any) => ` ${x.id}`).join(",")}`;
    case "check_contradictions": {
      const c = (r.contradictions ?? []).map((x: any) => `${x.id} ↔ ${x.conflicts_with.join(",")}`);
      const v = (r.reversed ?? []).map((x: any) => `${x.id} ${w.returnedBy} ${x.reversed_by.join(",")}`);
      return [...c, ...v].join("; ") || `${w.noContra} (${(r.checked ?? []).join(" ")})`;
    }
    case "calculate_remaining_gap": {
      const p = (r.proposals ?? []).map((x: any) => `${w.draft} ${x.index + 1}: ${x.accepted ? w.ok : w.no}`);
      return `${p.join(", ") || w.empty} → ${r.unresolved_if_final} ${w.left}`;
    }
    case "request_clarification":
      return `“${String(step.args.question ?? "")}”`;
    default:
      return "";
  }
}
