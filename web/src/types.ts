// Shapes returned by the local API (api/main.py). Amounts are strings ("120.00"): the browser never
// does money arithmetic. Numbers derived from them are used only to size drawings.

export type Origin = "live" | "synthetic" | "historical";

export interface Base { base_id: string; title: string; origin: Origin; has_transactions: boolean; has_reference: boolean }
export interface PerturbationDef { kind: string; label: string; group: "cause" | "trap" | "setup"; params: string[] }
export interface Catalog { perturbations: PerturbationDef[]; items: string[]; categories: string[] }

export interface Change { kind: string; params?: Record<string, string> }
export interface AppliedChange extends Change {
  label: string; group: string; summary: string; expected_effect: string; added: string[]; removed: string[];
  facts: Record<string, any>;
}
export interface Cause { category: string; amount: string; evidence_ids: string[] }
export interface EvidenceRow {
  id: string; text: string; text_en: string | null; amount: string | null; method?: string | null;
  expense_id?: string | null; source: "note" | "transaction";
}
export interface Ledger {
  opening_float: string; total_sales: string; card_payments: string; expenses: string; cash_sales: string;
  expected_cash: string; counted_cash: string; variance: string; status: "balanced" | "shortage" | "overage";
}
export interface Findings {
  contradictions: [string, string[]][];
  reversed: { amount: string; notes: string[] }[];
  possible_duplicates: { note: string; expense: string; amount: string }[];
  transactions: { id: string; kind: string; amount: string; refs: string[] }[];
}
export interface View {
  scenario: { base_id: string; title: string; origin: Origin; expected: Cause[] | null };
  changes: AppliedChange[];
  ledger: Ledger;
  expenses: { id: string; description: string; description_en: string | null; amount: string }[];
  evidence: EvidenceRow[];
  transactions: { sales: number; charges: number; tablet_total: string; clip_total: string; matched: number } | null;
  findings: Findings;
  reference_problems: string[];
  availability: Record<string, string | null>;
}

export interface Assessment {
  proposal: Record<string, unknown>; category: string | null; amount: string | null; evidence_ids: string[] | null;
  rejection_reasons: { code: string; message: string }[];
}
export interface Result {
  variance: string; explained: string; unresolved: string; outcome: string;
  accepted: Assessment[]; rejected: Assessment[];
}
export interface SingleRun {
  called: boolean; latency_s: number; input_tokens: number; output_tokens: number; raw: unknown[];
  error: string | null; result: Result;
}
export interface Step {
  n: number; action: string | null; args: Record<string, unknown>; result: Record<string, unknown> | null;
  note: string | null; latency_s: number; input_tokens: number; output_tokens: number;
}
export interface AgentRun {
  status: "finalized" | "abstained" | "no_discrepancy" | "failed"; failure_reason: string | null;
  abstain_reason: string | null; questions: string[]; seen_ids: string[]; latency_s: number;
  raw_explanations: unknown[]; result: Result; steps: Step[]; input_tokens: number; output_tokens: number;
}
export interface Score { exact: boolean; [k: string]: unknown }

export interface RunData {
  run_id?: string; model: string; signature: string; view: View; methods: string[];
  phase: "running" | "done" | "error"; error?: string;
  singleStartedAt?: number; agentStartedAt?: number; // ms timestamps, live runs only
  single?: SingleRun; steps: Step[]; agent?: AgentRun; scores?: Record<string, Score>;
}

export interface RunSummary {
  run_id: string; created_at: string; model: string; base_id: string; title: string; variance: string;
  changes: string[];
  single?: { explained: string; unresolved: string; latency_s: number; exact: boolean | null };
  agent?: { explained: string; unresolved: string; latency_s: number; status: string; exact: boolean | null };
}
export interface Benchmark {
  key: string; label: string; origin: "historical"; model: string; source: string;
  variants: Record<string, Record<string, number | string>>;
  usage: Record<string, { calls: number; median_s: number; mean_s: number; input_tokens: number }>;
}
export interface Health { ollama: boolean; model: string; model_available: boolean }
