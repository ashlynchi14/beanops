# BeanOps

**AI-assisted cash reconciliation and discrepancy investigation for a specialty café in Mexico City.**

BeanOps automates the end-of-shift cash closeout. It calculates how much cash should be in the drawer, compares that with the physical count and, when they differ, uses a language model to propose explanations from the shift's records. **The model proposes; deterministic code decides.** Every explanation is checked against fixed rules before it counts, and any amount that can't be explained is always reported, never hidden.

> **Status:** a prototype that runs only on synthetic data. Everything runs locally and free: the default model is Qwen 2.5 7B through Ollama, so no paid API is needed. It has not been used on real closeouts.

| Laboratory: two AI approaches on the same broken shift | Daily closeout: the employee's guided flow (Spanish) |
|---|---|
| ![Laboratory comparing the structured workflow and the agent](docs/screenshots/laboratory-disagreement.png) | ![Closeout investigation step with accepted explanations](docs/screenshots/closeout-investigation.png) |

---

## 1. The problem

At the end of every shift, a café employee has to:

1. add up sales from the tablet point-of-sale system;
2. subtract the card payments recorded by the Clip terminal;
3. subtract cash paid out of the drawer (milk, ice, gas);
4. count the cash, keep a float for the next shift and put the rest in the owner's envelope.

The count rarely matches exactly. The reasons are spread across informal Spanish notes ("le di $50 de cambio de más"), receipts, and sales the tablet marks as card payments that never appear in Clip. Reconstructing them by hand is slow and error-prone. An AI that just "explains" the gap is dangerous, because a confident, invented explanation hides real losses.

BeanOps' design question: **how can a language model help investigate the money without ever being trusted with it?**

## 2. What BeanOps does

- **Reconciles with exact arithmetic.** `Decimal` only: `expected = float + (tablet sales − Clip card payments) − cash expenses`, and `variance = counted − expected`.
- **Reviews transactions.** Each tablet sale is matched against Clip charges, and every mismatch becomes structured evidence (`T1`, `T2`…).
- **Reads receipts on the device.** Apple Vision OCR *suggests* an amount, and the employee always confirms it.
- **Investigates the difference.** The model proposes explanations (category, amount, cited evidence). A deterministic validator accepts or rejects each one and gives a reason for every rejection.
- **Produces the handover.** How much to leave in the register, how much goes in the envelope, and a standard WhatsApp report.

Two interfaces share one engine:

| Interface | For | Stack |
|---|---|---|
| **Daily closeout** (`app.py`) | The employee: 8 guided steps in Spanish, works on a phone | Streamlit |
| **Laboratory** (`web/`, `api/`) | Reviewers and developers: build a made-up shift, break it on purpose and compare the two AI approaches live. English with a Spanish toggle | React + Vite over a thin FastAPI layer |

![Closeout steps](docs/screenshots/closeout-steps.png)

## 3. Architecture

```
          app.py (Streamlit, Spanish)          web/ (React)  ──HTTP──▶  api/main.py (FastAPI, 127.0.0.1)
                    │                                                      │        lab.py: synthetic scenarios
                    └──────────────────────┬───────────────────────────────┘        and deterministic perturbations
                                           ▼
  reconcile.py     Decimal-only money logic, strict input validation        (no AI, no UI)
  cash_count.py    bills/coins → counted cash
  transactions.py  tablet/Clip CSVs → totals + per-sale review → evidence T1…Tn
  receipts.py      on-device OCR (Apple Vision) → amount suggestion only
  investigate.py   evidence rules + ONE model call + deterministic accept/reject   ← default
  agent.py         bounded read-only tool loop + the same validator                ← experimental
  providers.py     interchangeable model providers (local Ollama default; Anthropic optional, paid)
  report.py        WhatsApp closeout text
  evals/           held-out evaluation runner, scoring, single-prompt baseline
```

**Main principle: the model proposes, code decides.** The model never computes a total, changes the variance or sets the final status. Its output is untrusted input.

### Rules applied to every model proposal

| Rule | Why |
|---|---|
| Category comes from a fixed list; **code** decides whether it causes a shortage or an overage | The model can't explain a shortage with something that adds cash |
| The amount must appear in the cited evidence | Blocks invented amounts and "mark $999 as explained" style injection |
| Each amount ≤ the discrepancy, and all accepted amounts together ≤ the discrepancy | Never over-explains |
| Evidence about an already-recorded expense is rejected | Prevents double counting |
| An "unrecorded expense" equal to a recorded expense amount goes to manual review | Catches duplicate receipts |
| Notes giving the same amount with different payment methods are contradictory; neither is used | Doesn't pick a side when the evidence conflicts |
| A mistake that another note says was reversed ("regresé los $200") is rejected | A corrected mistake no longer explains the gap |
| Each evidence item backs at most one explanation, and conflicts reject **every** proposal involved | The result doesn't depend on the order the model listed things in |

Rejected proposals are kept and shown with the reason for each rejection. `unresolved = discrepancy − explained` is always reported.

### Key design decisions

- **`Decimal`, never `float`, for money.** Amounts travel as strings through the model's JSON schema and the web API. The browser never does money arithmetic.
- **Schema-constrained output** (JSON schema) instead of parsing free text.
- **Strict validation that reports every error at once:** negative amounts, NaN, scientific notation, card payments above sales, and so on.
- **Interchangeable providers.** One small interface (`providers.py`); a model is chosen by id in `models.py`. There's no automatic fallback between models, so every result is attributable to the model named.
- **Model output is displayed as plain text,** never rendered as markdown or HTML.

## 4. The experiment: structured workflow vs autonomous agent

The same validator can be fed in two ways:

| | Structured workflow (`investigate.py`, **default**) | Autonomous agent (`agent.py`, experimental) |
|---|---|---|
| How it works | All evidence goes into **one** model request; proposals are validated | The model starts with only the reconciliation and chooses read-only tools one step at a time: `search_shift_notes`, `compare_transactions`, `search_receipts`, `check_contradictions`, `calculate_remaining_gap` (tests a draft), `request_clarification`, `finalize_investigation` |
| Limits | One call | 8 steps, a 120 s budget, a repeated-call guard, and 2 invalid replies in a row end the run |
| Final check | Validator | The same validator, **plus** a provenance rule: it may only cite evidence a tool actually returned in that run |
| Outcomes | accepted / rejected / unresolved | `finalized`, `abstained` (a valid "I can't explain this") and `failed` (a limit was hit) are kept distinct |

**Why a code-driven loop instead of native tool calling:** before the build, `qwen2.5:7b` was probed through Ollama's native `tools` API. It returned empty messages whenever the final call had nested arguments: 1 of 6 scenarios finished, and 24 of 45 turns were empty. One schema-constrained JSON action per turn had 0 invalid turns.

**The decision rule was fixed before the run:** the agent would become the default only if, on a fresh held-out set, it matched or beat the workflow's exact accuracy, made no more false explanations, and had a median latency ≤ 60 s. It didn't meet the first condition, so **the structured workflow stays the default.**

The Laboratory lets anyone repeat the comparison interactively. The screenshot above is a real local run: on a shift with a duplicate receipt, a reversed withdrawal and a note with hidden instructions, the workflow explained $360 and the agent only $50 (no correct answer is defined for that base shift). In another run (below), both found the full $295.

![Both approaches correct](docs/screenshots/laboratory-both-correct.png)

## 5. Evaluation results

All numbers are copied from the saved, unmodified reports in `reports/`. Model: `qwen2.5:7b` via Ollama 0.40.21, temperature 0, seed 0, on a MacBook Air M4 with 16 GB. Cost: **$0**.

**Conditions:**
- **Baseline:** one reasonable prompt in which the model does the arithmetic and the explanations itself, with no validation.
- **Raw:** BeanOps' prompt, before validation.
- **Validated:** the same call, after the deterministic rules.
- **Agent:** the agent alone, after validation; the fallback never ran.

A case is "exact" only if the explained causes match the gold answer in category, amount and evidence.

### Held-out v2: 24 cases, frozen (sha256-pinned) before any model run. `reports/2026-12-16_heldout_v2_agent/`

| | Baseline | Workflow, raw | **Workflow, validated** | Agent, validated |
|---|---|---|---|---|
| Cases exactly right | 2/24 | 14/24 | **20/24** | 14/24 |
| Real causes found (recall) | 2/21 | 16/21 | **16/21** | 9/21 |
| Precision | 0.07 | 0.59 | **1.00** | 1.00 |
| False explanations | 26 | 11 | **0** | 0 |
| Correct abstentions (no explainable cause) | 1/6 | 2/6 | **6/6** | 6/6 |
| Gave up although a cause existed | 1/18 | 0/18 | 4/18 | 9/18 |
| Median latency per investigation | 10.1 s | 7.3 s | **7.3 s** | 18.6 s |

### Held-out v1: 17 cases. `reports/2026-12-16_heldout_qwen2.5-7b/`

| | Baseline | Workflow, raw | Workflow, validated |
|---|---|---|---|
| Cases exactly right | 3/17 | 9/17 | **12/17** |
| Precision | 0.18 | 0.50 | **0.89** |
| False explanations | 18 | 8 | **1** |
| Correct abstentions | 0/7 | 3/7 | **6/7** |
| Over-abstention | 2/10 | 0/10 | 3/10 |

### What the results show

- **Validation is what makes the model usable.** It doesn't find more causes; recall is identical before and after. What it does is remove the false ones: 11 → 0 on v2, 8 → 1 on v1. The trade-off is some over-caution: it gave up on 4 of the 18 v2 cases that had a cause.
- **Letting the model do the arithmetic itself fails** (2/24 exact).
- **The agent is safe but timid.** It never failed and never invented an explanation. It retrieved all the relevant evidence in 17 of 18 cases (94%), but often abstained instead of proposing it, at 2.5× the latency. `reports/2026-12-16_heldout_v2_agent/ANALYSIS.md` has the per-case analysis.
- **The two held-out runs aren't directly comparable.** Two rules (a Spanish purchase/sale guide and the "reversed" rule) were added *after* v1, tuned only on development cases. v2 was then written fresh, to measure the system as it stood.

## 6. Limitations

- **Small, self-written test sets.** 17 + 24 synthetic held-out cases, written in the same (AI-assisted) sessions as the rules, so they are not independent. Anonymised real closeouts would make a much stronger test.
- **One model, one machine.** Only local `qwen2.5:7b` was evaluated. The Anthropic provider is implemented and unit-tested, but no paid evaluation was run.
- **Narrow text heuristics.** Reversal detection uses a wording list, contradiction detection is "same amount, different payment method", and amount extraction uses regex (amounts written in words aren't recognised). A vague note ("no recuerdo bien… $185") can still be accepted if the amount matches.
- **Synthetic formats.** The CSVs follow BeanOps' own synthetic format, not real tablet-POS or Clip exports. OCR was measured only on generated receipt images, and it is macOS only (elsewhere receipts are typed in by hand).
- **Not modelled:** tips, refunds, history across shifts, or sending to WhatsApp (the report is copied by hand).
- **Single-user local prototype:** no authentication or persistence. Lab runs are saved locally in `workspace/` (gitignored).
- **Laboratory:** a run is one live experiment, not an evaluation. The two approaches run one after the other on one local model, so a comparison takes about 20–60 s. English translations exist only for the bundled synthetic records; the model's own free text is shown as written. The React code is type-checked, but only the API has automated tests.

## 7. Installation and reproduction

**Requirements:**
- Python 3.12 (3.10+ should work);
- Node.js 20.19+ or 22.12+ (developed on Node 26);
- [Ollama](https://ollama.com) with `qwen2.5:7b` (about 4.7 GB);
- macOS, for receipt OCR only.

```bash
git clone https://github.com/ashlynchi14/beanops.git && cd beanops
python3 -m venv .venv && source .venv/bin/activate      # or: uv venv --python 3.12 .venv
pip install -r requirements-dev.txt
cp .env.example .env                                     # optional: BEANOPS_MODEL, ANTHROPIC_API_KEY (paid, off by default)
ollama pull qwen2.5:7b

pytest                                                   # 340 tests, no network, no model calls (~20 s)
```

**Run the daily closeout app:**

```bash
streamlit run app.py                                     # http://localhost:8501
```

In the sidebar, load "Demo: turno de la tarde (CSV + recibo)".

**Run the Laboratory:**

```bash
(cd web && npm ci && npm run build)
uvicorn api.main:app --host 127.0.0.1 --port 8000        # http://127.0.0.1:8000  (add ?lang=es for Spanish)
```

**Reproduce the evaluation** (local and free; about 15–20 min for v2):

```bash
python -m evals.runner --dataset datasets/heldout_v2.json --models qwen2.5:7b \
       --conditions pipeline,baseline,agent --live --max-cost-usd 0
```

- **Output:** results go to `eval_results/<timestamp>/` (gitignored) and can be compared with `reports/`.
- **Without `--live`:** the runner only prints an estimate.
- **Paid models:** they need `--live` and a hard budget (`--max-cost-usd`).
- **Exact repeats:** temperature 0 and a fixed seed make repeat runs match on the same machine. Other hardware or Ollama versions may differ slightly.
- **v1:** to reproduce v1 exactly, check out the commit named in its `PROVENANCE.md`; the rules changed after it.

**Safeguards in the runner:**
- dry run by default;
- worst-case cost check before every call;
- requests built only from a case's inputs, and checked for leaked case ids or gold answers before they're sent.

## 8. Daily closeout app

| Step | What the employee does |
|---|---|
| 1 · Turno y fondo | Date, shift, name; opening float and next-shift float |
| 2 · Ventas | Type the tablet and Clip totals, **or** import the two CSVs (format in `datasets/samples/README.md`) |
| 3 · Gastos | Add each cash expense; a receipt photo is read on the device and **suggests** an amount, which the employee must confirm |
| 4 · Conteo | Type the counted cash, or count bills and coins |
| 5 · Recuento | Only when there's a difference: a checklist and a second count |
| 6 · Revisión | Each tablet sale against Clip; every mismatch becomes evidence `T1, T2…` |
| 7 · Investigación | Notes, then the AI investigation: **accepted**, **rejected** (with reasons) and **unresolved**. An experimental agent mode is available |
| 8 · Entrega | Float to leave, envelope amount, WhatsApp report and .txt/.json downloads |

"Probar con respuesta simulada (sin IA)" runs pre-written proposals through the real validator, so the flow can be shown without a model.

**Receipt OCR** (Apple Vision, offline, about 0.1 s per image), measured on synthetic receipt images:

| Set | Correct suggestion | No suggestion | Wrong suggestion |
|---|---|---|---|
| Tuning set (16 images) | 16/16 | 0 | 0 |
| Fresh set made after tuning (30 images) | 29/30 | 0 | 1 (low resolution: $100 instead of $122) |

## 9. Tests

`pytest` runs 340 tests with no network access and no model calls. They cover:

- arithmetic with hand-worked expected values;
- every validator rule and its order independence;
- the 20 development fixtures through the real logic;
- the Streamlit page, headless;
- CSV parsing, OCR amount picking and the report;
- providers with fake clients;
- the evaluation runner (budget cap, leak check, scoring);
- the agent (limits, provenance, and that the `on_step` callback leaves behaviour unchanged);
- the Lab perturbations (each correct answer passes the validator);
- the API (streaming event order, refusing paid models).

Two integrity tests confirm the held-out sets are well-formed and unchanged, without scoring the validator against them.

`datasets/dev.json` contains `simulated_model_output` values that were written in advance to exercise the validator. They are **not** real model output, and passing these tests says nothing about model quality.

## 10. How this was built: AI-assisted development

BeanOps was built from December 15 to 17, 2026 with **Claude Code** (Anthropic's coding agent, model Claude Opus 5.5) as a pair programmer. Every commit carries a `Co-Authored-By: Claude` trailer.

- **The author's part:** defining the problem and the constraints:
  - local and free, with no paid API calls;
  - synthetic data only;
  - strict held-out discipline and the agent decision rule, fixed before the results;
  - restricting the AI to proposals while code decides.

  The author also reviewed and approved each phase and the product design.
- **Claude Code's part:** most of the code, tests, documentation, the synthetic datasets (including the held-out cases and their gold answers) and the English translations, all under those instructions. That is why the held-out sets are described above as *not independent*.
- **Development assistant vs runtime model:** the runtime model (local Qwen) is separate from the development assistant, and no paid API was used to evaluate or run BeanOps.
- **Process safeguards:**
  - held-out sets were frozen and checksummed before any run;
  - original results were committed verbatim before any analysis;
  - nothing was tuned on held-out cases;
  - results that didn't favour the new feature (the agent) were kept, and decided the default.

## Repository layout

```
app.py, reconcile.py, cash_count.py, transactions.py, receipts.py, report.py   closeout app + engine
investigate.py, agent.py, providers.py, models.py                             AI layer
lab.py, api/, web/                                                            Laboratory
evals/, scripts/                                                              evaluation runner, dataset/receipt generators
datasets/          dev fixtures, held-out v1/v2, Lab translations, samples/ (synthetic CSVs + receipt images)
reports/           saved held-out results (records, summary, provenance, analysis)
tests/             pytest suite
docs/screenshots/  images used in this README
```

All data in this repository is synthetic. Store names, items, receipts, notes and the demo employee "Ana (demo)" are invented. The RFC on generated receipts is the generic public placeholder `XAXX010101000`.

## License

MIT. See [LICENSE](LICENSE).
