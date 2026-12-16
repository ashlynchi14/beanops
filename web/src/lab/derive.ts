// Pure helpers that read run data for display. No money arithmetic.
import type { Assessment, Result, Step } from "../types";

const TOOL_SHORT: Record<string, string> = {
  search_shift_notes: "notes", compare_transactions: "exports", search_receipts: "receipts",
  check_contradictions: "contradictions", calculate_remaining_gap: "gap check",
  request_clarification: "ask", finalize_investigation: "finalize",
};
export const toolShort = (a: string | null) => (a ? TOOL_SHORT[a] ?? a : "invalid");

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

export function citations(result: Result | undefined): Map<string, "accepted" | "rejected"> {
  const m = new Map<string, "accepted" | "rejected">();
  if (!result) return m;
  const ids = (a: Assessment) => (a.evidence_ids ?? (a.proposal?.evidence_ids as string[] | undefined) ?? []).map(String);
  for (const a of result.rejected) for (const i of ids(a)) m.set(i, "rejected");
  for (const a of result.accepted) for (const i of ids(a)) m.set(i, "accepted");
  return m;
}

/** One-line, factual summary of what a tool returned. */
export function summarize(step: Step): string {
  const r = step.result as Record<string, any> | null;
  if (step.note === "invalid_output") return "reply was not a valid action";
  if (step.note === "repeat") return "identical call repeated; not executed again";
  if (step.action === "finalize_investigation") {
    const ex = (step.args.explanations as any[]) ?? [];
    return ex.length ? ex.map((e) => `${e.category} ${e.amount} [${(e.evidence_ids ?? []).join(",")}]`).join("; ")
      : `abstain: ${String(step.args.abstain_reason ?? "")}`;
  }
  if (!r) return "";
  switch (step.action) {
    case "search_shift_notes":
      return `"${r.query}" → ${(r.results ?? []).map((x: any) => x.id).join(" ") || "no match"} (of ${r.total_notes})`;
    case "compare_transactions":
      return r.available ? `${r.tablet_sales} sales, ${r.clip_charges} charges, ${r.matched_card_sales} matched → ` +
        `${(r.mismatches ?? []).map((x: any) => x.id).join(" ") || "no mismatches"}` : "no export data";
    case "search_receipts":
      return `${(r.results ?? []).length} recorded receipt(s)${(r.results ?? []).map((x: any) => ` ${x.id} ${x.amount}`).join(",")}`;
    case "check_contradictions": {
      const c = (r.contradictions ?? []).map((x: any) => `${x.id}↔${x.conflicts_with.join(",")}`);
      const v = (r.reversed ?? []).map((x: any) => `${x.id} returned by ${x.reversed_by.join(",")}`);
      return [...c, ...v].join("; ") || `none in ${(r.checked ?? []).join(" ")}`;
    }
    case "calculate_remaining_gap": {
      const p = (r.proposals ?? []).map((x: any) => (x.accepted ? `#${x.index} accepted` : `#${x.index} rejected (${String(x.reasons?.[0] ?? "").split(":")[0]})`));
      return `${p.join(", ") || "empty draft"} → unresolved ${r.unresolved_if_final}`;
    }
    case "request_clarification":
      return String(step.args.question ?? "");
    default:
      return "";
  }
}
