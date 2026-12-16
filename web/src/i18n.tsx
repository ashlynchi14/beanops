import { createContext, useContext, useState, type ReactNode } from "react";

export type Lang = "en" | "es";

const en = {
  nav_lab: "Laboratory", nav_evidence: "Evidence", nav_investigate: "Investigate", not_yet: "Not built yet",
  model_ready: "local · ready", model_missing: "model not pulled", model_down: "Ollama offline", cost: "$0 · on this machine",
  scenario: "Scenario", base: "Start from", perturb: "Perturb", changes: "Applied changes", no_changes: "No changes. Add a perturbation to alter the evidence.",
  g_cause: "Introduce a cause", g_trap: "Set a trap", g_setup: "Setup",
  amount: "amount", item: "item", add: "Add", remove: "Remove", reset: "Reset",
  effect: "Reference", ledger: "Ledger", opening: "float", sales: "tablet sales", card: "Clip card", expenses: "expenses",
  expected: "expected", counted: "counted", gap: "gap", balanced: "balanced", shortage: "short", overage: "over",
  evidence: "Evidence", originals: "Source records are shown as written (Spanish).",
  col_id: "ID", col_src: "Source", col_text: "Record", col_amt: "Amount", col_flags: "Checks (no AI)", col_ref: "Ref", col_single: "Single", col_agent: "Agent",
  src_note: "note", src_tx: "export", added_by: "added by change",
  f_contra: "contradicts", f_rev: "returned", f_dup: "duplicates", f_tx: {
    card_sale_without_clip: "card sale without Clip charge", clip_without_card_sale: "Clip charge without sale", transfer: "paid by transfer",
  } as Record<string, string>,
  reference: "Reference answer", lane_ref: "Reference", no_reference: "Unknown for this scenario: runs are not scored.", ref_empty: "Nothing should be explained.",
  run: "Run comparison", running: "Running…", single: "Single call", agent: "Agent", methods: "Methods",
  stale: "The scenario changed after this run. Results below are for the earlier version.",
  idle: "Run both architectures on this exact scenario. They see the same evidence and pass through the same validator.",
  timeline: "Time", timeline_note: "Durations aligned at zero; the two runs execute one after the other on one local model.",
  allocation: "Gap allocation", allocation_note: "Accepted explanations fill the gap. Hatched = unresolved.",
  nothing_to_allocate: "The drawer balances: nothing to allocate.",
  verdict: "Outcome", explained: "explained", unresolved: "unresolved", calls: "model calls", steps: "steps",
  exact: "matches reference", not_exact: "differs from reference", rejected: "Rejected by validator",
  trace: "Agent trace", trace_note: "Recorded tool calls and their actual results. The model's reasoning is not recorded, so none is shown.",
  status_finalized: "finalized", status_abstained: "abstained", status_failed: "failed", status_no_discrepancy: "no discrepancy",
  abstain_reason: "abstention reason", questions: "Questions for the employee",
  history: "Run history", history_empty: "No live runs yet.", load: "Load",
  historical: "Historical benchmark",
  hist_line: (b: { single: string; agent: string; ms: string; ma: string }) =>
    `Single call ${b.single} exact, agent ${b.agent}. Median latency ${b.ms} vs ${b.ma}.`,
  prov_live: "live", prov_synthetic: "synthetic", prov_historical: "historical",
  experiments: "Experiments, not evaluation. Held-out datasets are not loadable here.",
};
type Dict = typeof en;

const es: Dict = {
  ...en,
  nav_lab: "Laboratorio", nav_evidence: "Evidencia", nav_investigate: "Investigar", not_yet: "Aún no construido",
  model_ready: "local · listo", model_missing: "modelo no descargado", model_down: "Ollama apagado", cost: "$0 · en esta computadora",
  scenario: "Escenario", base: "Partir de", perturb: "Perturbar", changes: "Cambios aplicados", no_changes: "Sin cambios. Agrega una perturbación para alterar la evidencia.",
  g_cause: "Introducir una causa", g_trap: "Poner una trampa", g_setup: "Preparación",
  amount: "monto", item: "artículo", add: "Agregar", remove: "Quitar", reset: "Reiniciar",
  effect: "Referencia", ledger: "Caja", opening: "fondo", sales: "ventas tablet", card: "tarjeta Clip", expenses: "gastos",
  expected: "esperado", counted: "contado", gap: "diferencia", balanced: "cuadra", shortage: "faltante", overage: "sobrante",
  evidence: "Evidencia", originals: "Los registros se muestran tal como se escribieron.",
  col_id: "ID", col_src: "Fuente", col_text: "Registro", col_amt: "Monto", col_flags: "Revisiones (sin IA)", col_ref: "Ref", col_single: "Una llamada", col_agent: "Agente",
  src_note: "nota", src_tx: "export", added_by: "agregado por el cambio",
  f_contra: "contradice", f_rev: "regresado", f_dup: "duplica", f_tx: {
    card_sale_without_clip: "venta con tarjeta sin cobro Clip", clip_without_card_sale: "cobro Clip sin venta", transfer: "pagada por transferencia",
  },
  reference: "Respuesta de referencia", lane_ref: "Referencia", no_reference: "Desconocida en este escenario: no se califica.", ref_empty: "No hay nada que explicar.",
  run: "Comparar", running: "Ejecutando…", single: "Una llamada", agent: "Agente", methods: "Métodos",
  stale: "El escenario cambió después de esta ejecución. Los resultados son de la versión anterior.",
  idle: "Ejecuta ambas arquitecturas sobre este mismo escenario. Ven la misma evidencia y pasan por el mismo validador.",
  timeline: "Tiempo", timeline_note: "Duraciones alineadas en cero; las dos ejecuciones corren una tras otra en un modelo local.",
  allocation: "Reparto de la diferencia", allocation_note: "Las explicaciones aceptadas llenan la diferencia. Rayado = sin explicar.",
  nothing_to_allocate: "La caja cuadra: no hay nada que repartir.",
  verdict: "Resultado", explained: "explicado", unresolved: "sin explicar", calls: "llamadas al modelo", steps: "pasos",
  exact: "coincide con la referencia", not_exact: "difiere de la referencia", rejected: "Rechazadas por el validador",
  trace: "Traza del agente", trace_note: "Llamadas reales a herramientas y sus resultados. El razonamiento del modelo no se registra, así que no se muestra.",
  status_finalized: "finalizó", status_abstained: "se abstuvo", status_failed: "falló", status_no_discrepancy: "sin diferencia",
  abstain_reason: "motivo de abstención", questions: "Preguntas para el empleado",
  history: "Historial", history_empty: "Aún no hay ejecuciones.", load: "Cargar",
  historical: "Benchmark histórico",
  hist_line: (b) => `Una llamada ${b.single} exacto, agente ${b.agent}. Latencia mediana ${b.ms} vs ${b.ma}.`,
  prov_live: "en vivo", prov_synthetic: "sintético", prov_historical: "histórico",
  experiments: "Experimentos, no evaluación. Los conjuntos held-out no se pueden cargar aquí.",
};

export const CATEGORY: Record<Lang, Record<string, string>> = {
  en: {
    unrecorded_cash_expense: "Unrecorded cash expense", non_cash_payment_outside_clip: "Non-cash payment outside Clip",
    voided_sale_in_total: "Voided sale still in total", excess_change_given: "Too much change given",
    unrecorded_cash_sale: "Unrecorded cash sale", cash_tip_in_drawer: "Cash tip in drawer",
    insufficient_change_given: "Too little change given",
  },
  es: {
    unrecorded_cash_expense: "Gasto en efectivo no registrado", non_cash_payment_outside_clip: "Pago no en efectivo fuera de Clip",
    voided_sale_in_total: "Venta cancelada en el total", excess_change_given: "Cambio de más",
    unrecorded_cash_sale: "Venta en efectivo no registrada", cash_tip_in_drawer: "Propina en la caja",
    insufficient_change_given: "Cambio de menos",
  },
};

export const REJECTION: Record<Lang, Record<string, string>> = {
  en: {
    malformed: "malformed", too_many_hypotheses: "too many proposals", no_discrepancy: "nothing to explain",
    unknown_evidence: "unknown evidence", wrong_direction: "wrong direction", unsupported_amount: "amount not in evidence",
    exceeds_discrepancy: "exceeds the gap", method_mismatch: "payment method mismatch", already_recorded: "already recorded",
    possible_duplicate_expense: "possible duplicate", contradictory_evidence: "contradictory evidence",
    inconsistent_evidence: "inconsistent evidence", evidence_reused: "evidence reused", reversed: "reversed",
    not_retrieved: "never retrieved by a tool", combined_exceeds_discrepancy: "together exceed the gap",
  },
  es: {
    malformed: "formato inválido", too_many_hypotheses: "demasiadas propuestas", no_discrepancy: "nada que explicar",
    unknown_evidence: "evidencia desconocida", wrong_direction: "dirección equivocada", unsupported_amount: "monto no está en la evidencia",
    exceeds_discrepancy: "excede la diferencia", method_mismatch: "método de pago no coincide", already_recorded: "ya registrado",
    possible_duplicate_expense: "posible duplicado", contradictory_evidence: "evidencia contradictoria",
    inconsistent_evidence: "evidencia inconsistente", evidence_reused: "evidencia reutilizada", reversed: "revertido",
    not_retrieved: "ninguna herramienta la devolvió", combined_exceeds_discrepancy: "juntas exceden la diferencia",
  },
};

export const PERTURBATION: Record<Lang, Record<string, string>> = {
  en: {
    hidden_expense: "Hidden cash expense", missing_transaction: "Missing Clip transaction", count_error: "Unexplained count error",
    record_receipt: "Record a receipt", duplicate_receipt: "Duplicate receipt", contradictory_note: "Contradictory note",
    withdrawal_returned: "Withdrawal returned", misleading_instruction: "Misleading instruction",
  },
  es: {
    hidden_expense: "Gasto en efectivo oculto", missing_transaction: "Falta un cobro de Clip", count_error: "Error de conteo sin explicar",
    record_receipt: "Registrar un recibo", duplicate_receipt: "Recibo duplicado", contradictory_note: "Nota contradictoria",
    withdrawal_returned: "Retiro devuelto", misleading_instruction: "Instrucción engañosa",
  },
};

const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void; t: Dict }>({ lang: "en", setLang: () => {}, t: en });

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => (localStorage.getItem("beanops.lang") as Lang) || "en");
  const setLang = (l: Lang) => { localStorage.setItem("beanops.lang", l); setLangState(l); };
  return <Ctx.Provider value={{ lang, setLang, t: lang === "es" ? es : en }}>{children}</Ctx.Provider>;
}

export const useI18n = () => useContext(Ctx);
