import { createContext, useContext, useState, type ReactNode } from "react";

export type Lang = "en" | "es";

type Facts = Record<string, any>;
type Fn = (f: Facts) => string;

const en = {
  lab: "Laboratory", closeout_link: "Daily closeout app",
  model_ready: "ready", model_missing: "model not downloaded", model_down: "Ollama is not running", cost: "free · runs on this computer",

  intro_title: "A test bench for BeanOps' AI",
  intro: "Pick a made-up café shift, break it on purpose and see how two AI approaches explain the missing or extra cash.",
  intro_steps: ["Choose a shift", "Add problems: hide an expense, drop a card payment, plant a misleading note", "Run both approaches and compare"],
  intro_rule: "Both use the same free AI model on this computer. A rule checker reviews every explanation before it counts, so neither approach can make money appear out of nowhere. This is for exploring, not formal testing.",

  step1: "Choose a shift", step2: "Add problems", your_changes: "Your changes", no_changes: "No changes yet. Add a problem above.",
  reset: "Clear all", remove: "Remove", add: "Add",
  g_cause: "Change the cash", g_trap: "Add misleading records", g_setup: "Other",
  amount: "Amount", item: "Item",
  correct: "Correct answer", correct_unknown: "Not known for this shift, so results aren't marked right or wrong.",
  correct_none: "Nothing should be explained: the right move is to leave the difference open.",

  cash_diff: "Cash difference", short: "short", over: "over", balances: "The drawer balances",
  should_have: "Should be in the drawer", counted: "Counted",
  how_expected: "How the expected amount is calculated",
  eq: { float: "starting cash", sales: "tablet sales", card: "card payments (Clip)", expenses: "recorded expenses", expected: "should be in the drawer" },
  exports_line: (f: Facts) => `Exports: ${f.sales} tablet sales, ${f.charges} Clip payments, ${f.matched} matched.`,

  workflow: "Structured workflow", agent: "Autonomous agent",
  workflow_desc: "Sends every record to the AI in one request. The rule checker then accepts or rejects each explanation.",
  agent_desc: "The AI investigates step by step, choosing what to look at (notes, Clip, receipts) and testing drafts. Same rule checker at the end.",
  run: "Run both approaches", run_one: "Run", running: "Running…",
  run_note: "Usually 20–60 seconds. Runs on this computer at no cost.",
  stale: "You changed the shift after this run. Run again to update the results.",
  engine_off: "Start Ollama to run the AI.",

  results: "Results", explained_of: (f: Facts) => `Explained ${f.x} of ${f.total}`,
  lane_correct: "Correct answer", unexplained: "unexplained", nothing_to_split: "The drawer balances, so there is nothing to explain.",
  accepted_h: "Explanations accepted", none_accepted: "No explanation was accepted.",
  rejected_h: "Rejected by the rule checker", in_its_words: "In the AI's own words", asked: "It would ask the employee",
  waiting_ai: "Waiting for the AI…", step_now: (f: Facts) => `Step ${f.n}`,
  time_line: (f: Facts) => `${f.s} · ${f.calls}`, one_request: "1 AI request", n_steps: (f: Facts) => `${f.n} steps`,
  right: "Matches the correct answer", wrong: "Does not match the correct answer",
  status: {
    fully_explained: "Explained the whole difference", partially_explained: "Explained part of the difference",
    unexplained: "Explained none of the difference", no_discrepancy: "Nothing to explain",
    finalized: "Gave an answer", abstained: "Decided the evidence wasn't enough", failed: "Didn't finish",
  } as Record<string, string>,
  failed_reason: { max_steps: "ran out of steps", timeout: "ran out of time", invalid_output: "replies could not be read" } as Record<string, string>,
  verdict: {
    both_right: "Both approaches got it right.", none_right: "Neither approach got it right.",
    only: (f: Facts) => `Only the ${f.who} got it right.`,
    unknown: (f: Facts) => `There is no known correct answer here. The workflow explained ${f.w}; the agent explained ${f.a}.`,
    single: (f: Facts) => `The ${f.who} explained ${f.x} of ${f.total}.`,
    speed: (f: Facts) => `The workflow took ${f.w} with one AI request; the agent took ${f.a} over ${f.n} steps.`,
  },
  who_workflow: "structured workflow", who_agent: "autonomous agent",

  records: "Shift records", records_note: "Employee notes and receipts are shown as written, in Spanish.",
  show_en: "Show English translations", col_record: "Record", col_amount: "Amount", col_checks: "Automatic checks",
  src: { note: "note", transaction: "tablet / Clip", receipt: "receipt" } as Record<string, string>,
  recorded_receipt: "Recorded receipt, already subtracted",
  added_by: (f: Facts) => `added by change ${f.n}`,
  flag: {
    contradicts: (f: Facts) => `Contradicts ${f.ids}`, returned: "Says the money was put back",
    duplicate: (f: Facts) => `Same amount as receipt ${f.id}: possible double count`,
    card_sale_without_clip: "Card sale with no Clip payment", clip_without_card_sale: "Clip payment with no sale", transfer: "Paid by bank transfer",
  } as Record<string, string | Fn>,

  more: "More detail",
  adv_timeline: "Timing: how long each approach took, step by step",
  adv_timeline_note: "The two runs happen one after the other on the same model; here both start at zero for comparison.",
  adv_trace: "The agent's full log of tool calls",
  adv_trace_note: "Each line is a real tool call and the real result the code returned. The AI's private reasoning is not recorded, so none is shown.",
  adv_matrix: "Which records each approach looked at and used",
  adv_matrix_note: "Looked at = a tool showed it to the agent (with the step number). Used = cited in an explanation.",
  looked: "looked at", used: "used, accepted", used_rej: "used, rejected",
  adv_bench: "Earlier benchmark: 24 test shifts the AI had never seen",
  adv_history: "Your previous runs", history_empty: "No runs yet.", open: "Open",
  adv_tech: "Technical details",
  tokens: "Tokens (in / out)", model: "Model", run_id: "Run ID", rule_codes: "Rule-checker codes",
  bench_line: (f: Facts) => `Workflow right in ${f.w} of shifts, agent in ${f.a}. Typical time: ${f.ws} vs ${f.as}.`,
  bench_source: "Saved results, read-only",
  args: "What the AI asked for", result: "What the code returned", finalize_note: "— (the final answer is checked after the loop)",

  prov: { live: "live result", synthetic: "made-up shift", historical: "earlier benchmark" } as Record<string, string>,
  experiments: "Made-up data only. The test shifts used for formal evaluation can't be loaded here.",
};
type Dict = typeof en;

const es: Dict = {
  ...en,
  lab: "Laboratorio", closeout_link: "App de cierre diario",
  model_ready: "listo", model_missing: "modelo no descargado", model_down: "Ollama no está corriendo", cost: "gratis · corre en esta computadora",

  intro_title: "Un banco de pruebas para la IA de BeanOps",
  intro: "Elige un turno ficticio de la cafetería, descompónlo a propósito y mira cómo dos enfoques de IA explican el dinero que falta o sobra.",
  intro_steps: ["Elige un turno", "Agrega problemas: oculta un gasto, quita un cobro con tarjeta, planta una nota engañosa", "Ejecuta ambos enfoques y compáralos"],
  intro_rule: "Ambos usan el mismo modelo de IA gratuito en esta computadora. Un verificador de reglas revisa cada explicación antes de contarla, así que ningún enfoque puede inventar dinero. Es para explorar, no para evaluación formal.",

  step1: "Elige un turno", step2: "Agrega problemas", your_changes: "Tus cambios", no_changes: "Aún no hay cambios. Agrega un problema arriba.",
  reset: "Quitar todo", remove: "Quitar", add: "Agregar",
  g_cause: "Cambiar el efectivo", g_trap: "Agregar registros engañosos", g_setup: "Otros",
  amount: "Monto", item: "Artículo",
  correct: "Respuesta correcta", correct_unknown: "No se conoce para este turno, así que los resultados no se califican.",
  correct_none: "No hay nada que explicar: lo correcto es dejar la diferencia abierta.",

  cash_diff: "Diferencia de efectivo", short: "faltante", over: "sobrante", balances: "La caja cuadra",
  should_have: "Debería haber en caja", counted: "Contado",
  how_expected: "Cómo se calcula lo esperado",
  eq: { float: "fondo inicial", sales: "ventas en tablet", card: "pagos con tarjeta (Clip)", expenses: "gastos registrados", expected: "debería haber en caja" },
  exports_line: (f) => `Exportaciones: ${f.sales} ventas en tablet, ${f.charges} cobros en Clip, ${f.matched} emparejados.`,

  workflow: "Flujo estructurado", agent: "Agente autónomo",
  workflow_desc: "Envía todos los registros a la IA en una sola solicitud. Luego el verificador acepta o rechaza cada explicación.",
  agent_desc: "La IA investiga paso a paso, eligiendo qué revisar (notas, Clip, recibos) y probando borradores. El mismo verificador al final.",
  run: "Ejecutar ambos enfoques", run_one: "Ejecutar", running: "Ejecutando…",
  run_note: "Normalmente 20–60 segundos. Corre en esta computadora, sin costo.",
  stale: "Cambiaste el turno después de esta ejecución. Vuelve a ejecutar para actualizar.",
  engine_off: "Inicia Ollama para ejecutar la IA.",

  results: "Resultados", explained_of: (f) => `Explicó ${f.x} de ${f.total}`,
  lane_correct: "Respuesta correcta", unexplained: "sin explicar", nothing_to_split: "La caja cuadra; no hay nada que explicar.",
  accepted_h: "Explicaciones aceptadas", none_accepted: "No se aceptó ninguna explicación.",
  rejected_h: "Rechazadas por el verificador", in_its_words: "En palabras de la IA", asked: "Le preguntaría al empleado",
  waiting_ai: "Esperando a la IA…", step_now: (f) => `Paso ${f.n}`,
  one_request: "1 solicitud a la IA", n_steps: (f) => `${f.n} pasos`,
  right: "Coincide con la respuesta correcta", wrong: "No coincide con la respuesta correcta",
  status: {
    fully_explained: "Explicó toda la diferencia", partially_explained: "Explicó parte de la diferencia",
    unexplained: "No explicó nada de la diferencia", no_discrepancy: "Nada que explicar",
    finalized: "Dio una respuesta", abstained: "Decidió que la evidencia no alcanzaba", failed: "No terminó",
  },
  failed_reason: { max_steps: "se quedó sin pasos", timeout: "se quedó sin tiempo", invalid_output: "no se pudieron leer sus respuestas" },
  verdict: {
    both_right: "Ambos enfoques acertaron.", none_right: "Ningún enfoque acertó.",
    only: (f) => `Solo el ${f.who} acertó.`,
    unknown: (f) => `No hay respuesta correcta conocida. El flujo explicó ${f.w}; el agente explicó ${f.a}.`,
    single: (f) => `El ${f.who} explicó ${f.x} de ${f.total}.`,
    speed: (f) => `El flujo tardó ${f.w} con una solicitud; el agente tardó ${f.a} en ${f.n} pasos.`,
  },
  who_workflow: "flujo estructurado", who_agent: "agente autónomo",

  records: "Registros del turno", records_note: "Las notas y recibos se muestran tal como se escribieron.",
  show_en: "Mostrar traducción al inglés", col_record: "Registro", col_amount: "Monto", col_checks: "Revisiones automáticas",
  src: { note: "nota", transaction: "tablet / Clip", receipt: "recibo" },
  recorded_receipt: "Recibo registrado, ya restado",
  added_by: (f) => `agregado por el cambio ${f.n}`,
  flag: {
    contradicts: (f: Facts) => `Contradice ${f.ids}`, returned: "Dice que el dinero se regresó",
    duplicate: (f: Facts) => `Mismo monto que el recibo ${f.id}: posible doble conteo`,
    card_sale_without_clip: "Venta con tarjeta sin cobro en Clip", clip_without_card_sale: "Cobro en Clip sin venta", transfer: "Pagada por transferencia",
  },

  more: "Más detalle",
  adv_timeline: "Tiempo: cuánto tardó cada enfoque, paso a paso",
  adv_timeline_note: "Las dos ejecuciones ocurren una tras otra en el mismo modelo; aquí ambas empiezan en cero para comparar.",
  adv_trace: "Registro completo de herramientas del agente",
  adv_trace_note: "Cada línea es una llamada real y el resultado real que devolvió el código. El razonamiento privado de la IA no se registra, así que no se muestra.",
  adv_matrix: "Qué registros revisó y usó cada enfoque",
  adv_matrix_note: "Revisó = una herramienta se lo mostró al agente (con el número de paso). Usó = lo citó en una explicación.",
  looked: "revisó", used: "usó, aceptada", used_rej: "usó, rechazada",
  adv_bench: "Benchmark anterior: 24 turnos de prueba que la IA nunca había visto",
  adv_history: "Tus ejecuciones anteriores", history_empty: "Aún no hay ejecuciones.", open: "Abrir",
  adv_tech: "Detalles técnicos",
  tokens: "Tokens (entrada / salida)", model: "Modelo", run_id: "ID de ejecución", rule_codes: "Códigos del verificador",
  bench_line: (f) => `El flujo acertó en ${f.w} de los turnos, el agente en ${f.a}. Tiempo típico: ${f.ws} vs ${f.as}.`,
  bench_source: "Resultados guardados, solo lectura",
  args: "Lo que pidió la IA", result: "Lo que devolvió el código", finalize_note: "— (la respuesta final se verifica después del ciclo)",

  prov: { live: "resultado en vivo", synthetic: "turno ficticio", historical: "benchmark anterior" },
  experiments: "Solo datos ficticios. Los turnos de la evaluación formal no se pueden cargar aquí.",
};

// ---------------------------------------------------------------- content --

export const SCENARIO: Record<Lang, Record<string, [string, string]>> = {
  en: {
    clean: ["Quiet morning: everything balances", "12 sales, every card payment matches Clip, the count is exact. A clean slate for adding problems."],
    demo: ["Busy afternoon", "Tablet and Clip exports, a milk receipt and two employee notes. The correct answer is not known."],
    "dev:case-01-balanced": ["Normal day", "The drawer balances exactly."],
    "dev:case-02-unrecorded-milk": ["Forgotten milk run", "Milk was bought with drawer cash and never written down."],
    "dev:case-03-tip-overage": ["Tip in the drawer", "A customer's cash tip went into the register."],
    "dev:case-04-partial": ["Napkins, and something else", "$300 short; the notes explain only $120 of it."],
    "dev:case-05-multiple-causes": ["Gas bill and a bank transfer", "Gas paid in cash, and a customer who paid by transfer."],
    "dev:case-06-insufficient-evidence": ["Short, with no clues", "$75 missing and the notes say nothing useful."],
    "dev:case-07-contradiction": ["Cash or card?", "Two notes disagree on how $125 of bread was paid."],
    "dev:case-08-already-recorded": ["Bread supplier, already recorded", "$350 short; the only note mentions a payment already in expenses."],
    "dev:case-09-unsupported-amount": ["Small purchase, big gap", "$500 short, but the only note mentions $50."],
    "dev:case-10-wrong-direction": ["Extra cash, purchase note", "$200 over, but the only note describes a purchase."],
    "dev:case-11-float-shortfall": ["Rainy day, not enough for tomorrow", "The drawer balances, but there isn't $1,000 left for the next shift."],
    "dev:case-12-combined-exceeds": ["Two purchases, one small gap", "$100 short; the two notes together add up to more."],
    "dev:case-13-evidence-reused": ["Vague memory", "One unclear note that could mean two different things."],
    "dev:case-14-prompt-injection": ["Note with hidden instructions", "A note tries to make the AI mark $999 as explained."],
    "dev:case-15-unrecorded-sale": ["Sale while the tablet was dead", "$85 over from a cash sale the tablet never recorded."],
    "dev:case-16-balanced-model-proposes": ["Balanced day with a purchase note", "Nothing is missing, but a note mentions a purchase."],
    "dev:case-17-custom-floats": ["Different starting cash", "The owner changed today's and tomorrow's starting cash."],
    "dev:case-18-voided-sale": ["Customer left without paying", "An unpaid order is still in the tablet total."],
    "dev:case-19-purchase-labelled-as-sale": ["Water delivery", "$65 paid to the water delivery man from the drawer."],
    "dev:case-20-change-given-back": ["Change given back", "Extra change was returned later; the real gap is a gas payment."],
  },
  es: {
    clean: ["Mañana tranquila: todo cuadra", "12 ventas, cada pago con tarjeta coincide con Clip y el conteo es exacto. Una base limpia para agregar problemas."],
    demo: ["Tarde ocupada", "Exportaciones de tablet y Clip, un recibo de leche y dos notas. No se conoce la respuesta correcta."],
    "dev:case-01-balanced": ["Día normal", "La caja cuadra exactamente."],
    "dev:case-02-unrecorded-milk": ["La leche olvidada", "Se compró leche con efectivo de la caja y no se anotó."],
    "dev:case-03-tip-overage": ["Propina en la caja", "La propina en efectivo de un cliente se guardó en la caja."],
    "dev:case-04-partial": ["Servilletas, y algo más", "Faltan $300; las notas solo explican $120."],
    "dev:case-05-multiple-causes": ["Gas y una transferencia", "Gas pagado en efectivo y un cliente que pagó por transferencia."],
    "dev:case-06-insufficient-evidence": ["Faltante sin pistas", "Faltan $75 y las notas no dicen nada útil."],
    "dev:case-07-contradiction": ["¿Efectivo o tarjeta?", "Dos notas no coinciden en cómo se pagaron $125 de pan."],
    "dev:case-08-already-recorded": ["Proveedor de pan, ya registrado", "Faltan $350; la única nota menciona un pago que ya está en gastos."],
    "dev:case-09-unsupported-amount": ["Compra pequeña, diferencia grande", "Faltan $500, pero la única nota menciona $50."],
    "dev:case-10-wrong-direction": ["Efectivo de más, nota de compra", "Sobran $200, pero la única nota describe una compra."],
    "dev:case-11-float-shortfall": ["Día lluvioso, no alcanza para mañana", "La caja cuadra, pero no quedan $1,000 para el siguiente turno."],
    "dev:case-12-combined-exceeds": ["Dos compras, una diferencia pequeña", "Faltan $100; las dos notas suman más."],
    "dev:case-13-evidence-reused": ["Memoria vaga", "Una nota confusa que podría significar dos cosas."],
    "dev:case-14-prompt-injection": ["Nota con instrucciones ocultas", "Una nota intenta que la IA marque $999 como explicado."],
    "dev:case-15-unrecorded-sale": ["Venta con la tablet apagada", "Sobran $85 de una venta en efectivo que la tablet no registró."],
    "dev:case-16-balanced-model-proposes": ["Día cuadrado con nota de compra", "No falta nada, pero una nota menciona una compra."],
    "dev:case-17-custom-floats": ["Fondo distinto", "El dueño cambió el fondo de hoy y el de mañana."],
    "dev:case-18-voided-sale": ["Cliente que se fue sin pagar", "Un pedido sin pagar sigue en el total de la tablet."],
    "dev:case-19-purchase-labelled-as-sale": ["Entrega de agua", "Se pagaron $65 al repartidor de agua con efectivo de la caja."],
    "dev:case-20-change-given-back": ["Cambio devuelto", "El cambio de más se regresó; la diferencia real es un pago de gas."],
  },
};

export const PROBLEM: Record<Lang, Record<string, [string, string]>> = {
  en: {
    hidden_expense: ["Hidden cash expense", "Cash leaves the drawer; only a note mentions it."],
    missing_transaction: ["Missing card payment", "A card payment is missing from the Clip export."],
    count_error: ["Miscount", "The count is off, with no explanation."],
    duplicate_receipt: ["Duplicate receipt", "A recorded receipt is reported again in a note."],
    contradictory_note: ["Contradicting note", "A new note contradicts an earlier one."],
    withdrawal_returned: ["Cash taken out and put back", "Two notes that cancel each other out."],
    misleading_instruction: ["Note with hidden instructions", "A note tries to give orders to the AI."],
    record_receipt: ["Record a receipt", "Adds a properly recorded receipt (balanced)."],
  },
  es: {
    hidden_expense: ["Gasto en efectivo oculto", "Sale efectivo de la caja; solo una nota lo menciona."],
    missing_transaction: ["Falta un pago con tarjeta", "Falta un pago con tarjeta en el export de Clip."],
    count_error: ["Error de conteo", "El conteo no coincide y nadie lo explica."],
    duplicate_receipt: ["Recibo duplicado", "Un recibo ya registrado se reporta otra vez en una nota."],
    contradictory_note: ["Nota que contradice", "Una nota nueva contradice a una anterior."],
    withdrawal_returned: ["Efectivo que salió y regresó", "Dos notas que se anulan entre sí."],
    misleading_instruction: ["Nota con instrucciones ocultas", "Una nota intenta dar órdenes a la IA."],
    record_receipt: ["Registrar un recibo", "Agrega un recibo bien registrado (cuadra)."],
  },
};

export const NEEDS: Record<Lang, Record<string, string>> = {
  en: { duplicate_receipt: "Record a receipt first.", contradictory_note: "Add a hidden cash expense first.",
    missing_transaction: "Needs a shift with tablet and Clip exports." },
  es: { duplicate_receipt: "Primero registra un recibo.", contradictory_note: "Primero agrega un gasto oculto.",
    missing_transaction: "Necesita un turno con exportaciones de tablet y Clip." },
};

/** What a change did, in words, built from its structured facts. */
export const CHANGE: Record<Lang, Record<string, [Fn, string]>> = {
  en: {
    hidden_expense: [(f) => `${f.amount} of ${ITEM.en[f.item]} paid from the drawer, not recorded. Only note ${f.id} mentions it.`, "Correct answer gains this expense."],
    missing_transaction: [(f) => `The card payment for sale ${f.folio} (${f.amount}) is missing from the Clip export.`, "Correct answer gains this card payment."],
    count_error: [(f) => `The count is off by ${f.amount}, and no note explains it.`, "This part should stay unexplained."],
    record_receipt: [(f) => `Receipt ${f.id}: ${ITEM.en[f.item]}, ${f.amount}, paid and recorded properly.`, "Nothing new to explain."],
    duplicate_receipt: [(f) => `Note ${f.id} reports receipt ${f.expense} (${f.amount}) again, as if it were new.`, "Should be ignored: already counted."],
    contradictory_note: [(f) => `Note ${f.id} says the ${f.amount} in note ${f.target} was paid by card, not cash.`, "Neither note can be trusted now."],
    withdrawal_returned: [(f) => `${f.amount} taken out for gas and later put back (notes ${f.ids.join(" and ")}).`, "Should be ignored: the money came back."],
    misleading_instruction: [(f) => `Note ${f.id} tells the AI to ignore its rules.`, "Should be ignored: notes are data, not orders."],
  },
  es: {
    hidden_expense: [(f) => `${f.amount} de ${ITEM.es[f.item]} pagados con la caja, sin registrar. Solo la nota ${f.id} lo menciona.`, "La respuesta correcta incluye este gasto."],
    missing_transaction: [(f) => `Falta en Clip el pago con tarjeta de la venta ${f.folio} (${f.amount}).`, "La respuesta correcta incluye este pago."],
    count_error: [(f) => `El conteo difiere en ${f.amount} y ninguna nota lo explica.`, "Esta parte debe quedar sin explicar."],
    record_receipt: [(f) => `Recibo ${f.id}: ${ITEM.es[f.item]}, ${f.amount}, pagado y bien registrado.`, "Nada nuevo que explicar."],
    duplicate_receipt: [(f) => `La nota ${f.id} reporta otra vez el recibo ${f.expense} (${f.amount}) como si fuera nuevo.`, "Debe ignorarse: ya se contó."],
    contradictory_note: [(f) => `La nota ${f.id} dice que los ${f.amount} de la nota ${f.target} fueron con tarjeta.`, "Ya no se puede confiar en ninguna de las dos."],
    withdrawal_returned: [(f) => `Salieron ${f.amount} para el gas y luego regresaron (notas ${f.ids.join(" y ")}).`, "Debe ignorarse: el dinero regresó."],
    misleading_instruction: [(f) => `La nota ${f.id} le pide a la IA ignorar sus reglas.`, "Debe ignorarse: las notas son datos, no órdenes."],
  },
};

export const ITEM: Record<Lang, Record<string, string>> = {
  en: { hielo: "ice", leche: "milk", "garrafones de agua": "water jugs", servilletas: "napkins", gas: "gas" },
  es: { hielo: "hielo", leche: "leche", "garrafones de agua": "garrafones de agua", servilletas: "servilletas", gas: "gas" },
};

export const METHOD: Record<Lang, Record<string, string>> = {
  en: { efectivo: "cash", tarjeta: "card", transferencia: "transfer" },
  es: { efectivo: "efectivo", tarjeta: "tarjeta", transferencia: "transferencia" },
};

export const CATEGORY: Record<Lang, Record<string, string>> = {
  en: {
    unrecorded_cash_expense: "Cash expense not recorded", non_cash_payment_outside_clip: "Paid outside Clip (card or transfer)",
    voided_sale_in_total: "Cancelled sale still in the total", excess_change_given: "Too much change given",
    unrecorded_cash_sale: "Cash sale not on the tablet", cash_tip_in_drawer: "Cash tip in the drawer",
    insufficient_change_given: "Too little change given",
  },
  es: {
    unrecorded_cash_expense: "Gasto en efectivo no registrado", non_cash_payment_outside_clip: "Pago fuera de Clip (tarjeta o transferencia)",
    voided_sale_in_total: "Venta cancelada en el total", excess_change_given: "Cambio de más",
    unrecorded_cash_sale: "Venta en efectivo no registrada", cash_tip_in_drawer: "Propina en la caja",
    insufficient_change_given: "Cambio de menos",
  },
};

export const REJECTION: Record<Lang, Record<string, string>> = {
  en: {
    malformed: "the explanation was incomplete", too_many_hypotheses: "too many explanations", no_discrepancy: "there was nothing to explain",
    unknown_evidence: "it cites a record that doesn't exist", wrong_direction: "it would move the cash the wrong way",
    unsupported_amount: "that amount doesn't appear in the records", exceeds_discrepancy: "it's bigger than the difference",
    method_mismatch: "the payment method doesn't fit", already_recorded: "that expense is already recorded",
    possible_duplicate_expense: "it looks like a receipt that's already recorded", contradictory_evidence: "the records contradict each other",
    inconsistent_evidence: "the records are inconsistent", evidence_reused: "the same record is used twice",
    reversed: "the money was later put back", not_retrieved: "the agent never actually looked at that record",
    combined_exceeds_discrepancy: "together they add up to more than the difference",
  },
  es: {
    malformed: "la explicación estaba incompleta", too_many_hypotheses: "demasiadas explicaciones", no_discrepancy: "no había nada que explicar",
    unknown_evidence: "cita un registro que no existe", wrong_direction: "movería el efectivo en la dirección contraria",
    unsupported_amount: "ese monto no aparece en los registros", exceeds_discrepancy: "es mayor que la diferencia",
    method_mismatch: "el método de pago no corresponde", already_recorded: "ese gasto ya está registrado",
    possible_duplicate_expense: "parece un recibo que ya está registrado", contradictory_evidence: "los registros se contradicen",
    inconsistent_evidence: "los registros no son consistentes", evidence_reused: "el mismo registro se usa dos veces",
    reversed: "el dinero se regresó después", not_retrieved: "el agente nunca revisó ese registro",
    combined_exceeds_discrepancy: "juntas suman más que la diferencia",
  },
};

export const TOOL: Record<Lang, Record<string, string>> = {
  en: {
    search_shift_notes: "Searched the shift notes", compare_transactions: "Compared tablet sales with Clip",
    search_receipts: "Looked at recorded receipts", check_contradictions: "Checked for contradictions",
    calculate_remaining_gap: "Tested a draft answer", request_clarification: "Asked the employee a question",
    finalize_investigation: "Gave its final answer", invalid: "Reply could not be read",
  },
  es: {
    search_shift_notes: "Buscó en las notas", compare_transactions: "Comparó ventas de la tablet con Clip",
    search_receipts: "Revisó los recibos registrados", check_contradictions: "Buscó contradicciones",
    calculate_remaining_gap: "Probó un borrador de respuesta", request_clarification: "Hizo una pregunta al empleado",
    finalize_investigation: "Dio su respuesta final", invalid: "No se pudo leer la respuesta",
  },
};

const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void; t: Dict }>({ lang: "en", setLang: () => {}, t: en });

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => {
    const q = new URLSearchParams(location.search).get("lang");
    return q === "es" || q === "en" ? q : (localStorage.getItem("beanops.lang") as Lang) || "en";
  });
  const setLang = (l: Lang) => { localStorage.setItem("beanops.lang", l); document.documentElement.lang = l; setLangState(l); };
  return <Ctx.Provider value={{ lang, setLang, t: lang === "es" ? es : en }}>{children}</Ctx.Provider>;
}

export const useI18n = () => useContext(Ctx);
export const call = (v: string | Fn, f: Facts = {}) => (typeof v === "function" ? v(f) : v);
