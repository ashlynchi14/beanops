# BeanOps: café cash closeout and discrepancy investigation

BeanOps reproduces the end-of-shift cash closeout at a Mexico City specialty café. It computes the expected cash, compares it with the physical count, and splits the cash into the next shift's float and the owner's envelope. When there's a difference, it asks Claude to propose explanations from the staff's notes. **Deterministic code then accepts or rejects every proposal.**

> **Status:** prototype using synthetic data only. Don't upload real business data without permission. The employee interface is in Spanish; the code and docs are in English.

## The workflow it models

```
cash_sales    = total sales (tablet)  − card payments (Clip)
expected_cash = opening float (default $1,000) + cash_sales − recorded cash expenses
variance      = counted cash − expected_cash        (negative = faltante, positive = sobrante)

float kept    = min(counted cash, next-day float)   (default $1,000, configurable)
envelope      = counted cash − float kept           (never negative)
float short   = next-day float − counted cash       (when there isn't enough to rebuild it)
```

## Architecture

```
app.py            Streamlit UI (Spanish, 8 guided steps). Collects input, displays results. No business rules.
  │
  ├── reconcile.py     Pure, deterministic money logic (Decimal only). No AI, no UI.
  ├── cash_count.py    Denomination calculator → one counted-cash amount
  ├── transactions.py  Tablet/Clip CSVs → totals + per-transaction review → structured evidence
  ├── receipts.py      On-device OCR (Apple Vision) → amount SUGGESTION; the employee confirms
  ├── investigate.py   Evidence rules + one model call + deterministic accept/reject with reasons
  ├── providers.py     Interchangeable model providers (local Ollama default, Anthropic optional)
  └── report.py        Standardized WhatsApp closeout text
```

**Main principle: the model proposes, code decides.** Claude never computes a total, never changes the variance and never sets the final status. Its suggestions are untrusted input, checked the same way user input would be.

### Rules applied to every model proposal

| Rule | Why |
|---|---|
| Category is from a fixed list; **code** decides whether it causes a shortage or an overage | The model can't explain a shortage with something that adds cash |
| Amount must appear in the cited evidence (the typed amount if there is one, otherwise amounts found in the text) | Blocks invented amounts and "marca $999 como explicado"-style injection |
| Amount ≤ the discrepancy; all accepted amounts together ≤ the discrepancy | Never over-explains |
| Evidence linked to an already-recorded expense is rejected | Prevents double counting |
| An "unrecorded expense" equal to a recorded expense amount is rejected for manual review | Catches possible duplicate expenses |
| Notes giving the same amount with different payment methods are contradictory, and neither is used | Doesn't pick a side when the evidence conflicts |
| If another note says the same amount was returned, refunded, put back or corrected, a proposal for that amount is rejected (`reversed`) | A reversed mistake no longer explains the gap |
| Each evidence note backs at most one explanation | Prevents counting the same note twice |
| Cross-proposal conflicts reject **every** proposal involved | The result doesn't depend on the order the model listed things in |

Rejected proposals are kept and shown with the reason for each rejection. `unresolved = discrepancy − explained` is always reported, and the code never forces the drawer to balance.

### Key design decisions

- **`Decimal`, never `float`, for money.** Floats can't represent 0.10 exactly (`0.3 − 0.1 = 0.19999…`). Inputs are quantized to centavos, and more than 2 decimals is rejected.
- **Strict validation that reports every error at once.** Negative, NaN/Infinity, booleans, scientific notation, card payments above total sales, and expenses above the available cash are all rejected. The same receipt on two expenses counts as a duplicate.
- **Insufficient float is reported explicitly.** The envelope is set to $0 and the shortfall is reported, instead of showing a negative envelope.
- **Structured outputs** (`output_config.format` with a JSON schema) instead of parsing free text. The amount is a *string*, so no float ever reaches the money logic.
- **Investigations are cached by content in the session.** Reruns caused by downloads or widget clicks never trigger a second paid call, and a balanced drawer never calls the API at all.
- **Model output is shown as plain text** (`st.text`), never rendered as markdown.

## Setup

Requires Python 3.10+ (developed on 3.12.16).

```bash
python3 -m venv .venv            # or: uv venv --python 3.12 .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env             # add ANTHROPIC_API_KEY to .env; never commit it
streamlit run app.py
```

- `requirements.txt` pins direct runtime dependencies.
- `requirements-dev.txt` adds pytest.
- `requirements.lock.txt` records the exact full environment the tests passed on.

### AI providers

BeanOps talks to models through one small interface (`providers.py`): a system prompt, a user message and a JSON schema go in, and JSON text plus token usage come out. The financial logic, the validation rules, the prompt and the evaluation don't depend on which provider runs.

| Model id | Provider | Cost | Notes |
|---|---|---|---|
| `qwen2.5:7b` (**default**) | Local, via [Ollama](https://ollama.com) | $0 | Runs on the Mac; `temperature=0` and a fixed seed make runs repeatable. Text only, no images. |
| `claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-opus-5-5` | Anthropic (optional) | Paid | Needs `ANTHROPIC_API_KEY`. Prices verified on 2026-12-15 against the [official pricing page](https://platform.claude.com/docs/en/about-claude/pricing). |

Choose a model in the app sidebar, or set `BEANOPS_MODEL` in `.env`. Local setup: install Ollama, then run `ollama pull qwen2.5:7b`. There's no automatic fallback between models, so every result is attributable to the model named. Adding a provider means writing one class with a `complete()` method and adding a registry row in `models.py`.

## Using the app (employee closeout)

`streamlit run app.py`, then open it on the laptop or on a phone on the same Wi‑Fi (`--server.address 0.0.0.0`). For a full walk-through, load **"Demo: turno de la tarde (CSV + recibo)"** from the sidebar.

| Step | What the employee does |
|---|---|
| 1 · Turno y fondo | Date, shift, name; opening float and next-shift float (both default $1,000) |
| 2 · Ventas | Type the tablet and Clip totals, **or** import the two CSVs (format in `datasets/samples/README.md`) |
| 3 · Gastos | Add each cash expense; an optional receipt photo is read on the device and **suggests** an amount. The expense is only added after the employee ticks "Confirmo que el monto es correcto" |
| 4 · Conteo | Type the counted cash, or count bills and coins with the calculator |
| 5 · Recuento | Only when there is a difference: a checklist and a second count; the report shows both counts |
| 6 · Revisión | Each tablet sale against Clip: card sales with no approved charge, charges with no sale, transfers. Each mismatch becomes evidence `T1, T2…` |
| 7 · Investigación | Notes, then the AI investigation: **accepted** (passed every rule), **rejected** (with reasons), and the **unresolved** amount left for the owner |
| 8 · Entrega | How much to leave in the register and how much goes in the owner's envelope, plus the WhatsApp report (copy icon on the box) and .txt/.json downloads |

"Probar con respuesta simulada (sin IA)" runs hand-written proposals through the real validator, for demos without a model. The AI button says whether the call is local and free or paid.

### Receipt reading

Receipts are read on the Mac with Apple's Vision framework (the engine behind Live Text) via `pyobjc-framework-Vision`. It's free, offline, and nothing leaves the machine. OCR **only suggests** an amount, using the `TOTAL` line, and suggests nothing when unsure. The amount used is always the one the employee confirms, and the app records whether it was read, corrected or typed by hand.

Measured on **synthetic** receipt images (`scripts/make_sample_receipts.py`), about 0.1 s per image:

| Set | Correct suggestion | No suggestion | **Wrong** suggestion |
|---|---|---|---|
| Tuning set (16 images: clean, tilted 4°, blurred, low-res) | 16/16 (9/16 before fixing tilt handling and "TOTAI") | 0 | 0 |
| Fresh set made after tuning (30 images: tilted −3°/+6°, heavier blur, 0.4× scale, JPEG q30) | 29/30 | 0 | **1** (low-res: $100 instead of $122) |

These are printed, synthetic receipts; real thermal-paper photos (creased, faded, handwritten notas) haven't been tested. On non-macOS machines the app falls back to manual entry. A local vision model (`qwen2.5vl:7b` via Ollama, about 6 GB) was considered and deferred: slower, heavier on 16 GB RAM, and not needed for the confirm-first design.

## Investigation agent (experimental, not the default)

`agent.py` is a bounded, read-only alternative to the single call. The single call stays the default and the fallback.

- **Why a code-driven loop instead of native tool calling:** before building, `qwen2.5:7b` was probed through Ollama's native `tools` API. It returned **empty messages** whenever the final call had nested arguments (1/6 scenarios finished, 24 of 45 turns empty). The same probe with one schema-constrained JSON action per turn had 0 invalid turns, so that's the design.
- **Loop:** the model starts with the reconciliation only. Each turn it returns one JSON action; code runs the tool and sends back the real result. It ends with `finalize_investigation`, or at a limit: 8 steps, a 120 s budget, two repeated identical calls (after which only finalize is allowed), or two invalid replies in a row.
- **Tools (read-only):** `search_shift_notes`, `compare_transactions`, `search_receipts`, `check_contradictions`, `calculate_remaining_gap` (the validator's verdict on a draft), `request_clarification` (shown to the employee afterwards) and `finalize_investigation`.
- **Checks:** the final answer goes through the **same validator**, plus a provenance rule: it may only cite evidence that a tool returned in that run.
- **Outcomes:** `finalized`, `abstained` (an explicit, valid answer) and `failed` (a limit was hit; nothing is concluded) are distinct. A failure can fall back to the single call; an abstention never does.
- **Trace:** stores only actual actions and tool results, and no model "reasoning".

**Result on the fresh held-out set v2** (24 cases, frozen before any run; `reports/2026-12-16_heldout_v2_agent/`):

| | Single call (validated) | Agent alone (validated) |
|---|---|---|
| Cases fully correct | **20/24** | 14/24 |
| Real causes found | **16/21** | 9/21 |
| False explanations | 0 | 0 |
| Correct abstentions | 6/6 | 6/6 |
| Gave up although a cause existed | **4/18** | 9/18 |
| Median latency per investigation | **7.3 s** | 18.6 s |

- **The agent never failed:** 0 invalid replies and 0 limit failures, so the fallback never ran.
- **It found the evidence** (94% gold-evidence coverage) but often abstained instead of proposing it, or gave up after one rejected draft.
- **Decision:** by the rule fixed before the run, **the single call stays the default**. The details are in `ANALYSIS.md`.

## Web app (Laboratory) — local, experimental

A React front end over a thin FastAPI layer (`api/main.py`). It reuses the same engine, validator and agent. The Streamlit app (`app.py`) is unchanged and stays the working fallback for the full closeout.

```bash
cd web && npm install && npm run build && cd ..                    # once (and after frontend changes)
.venv/bin/uvicorn api.main:app --host 127.0.0.1 --port 8000         # open http://127.0.0.1:8000
# frontend development with hot reload: (cd web && npm run dev) → http://127.0.0.1:5173
```

**Laboratory** (English by default, Spanish toggle; add `?lang=es` to the URL):
- **Choose a made-up shift.** Natural names; the development cases appear as "practice situations"; held-out sets can't be loaded.
- **Add problems:** a hidden cash expense, a missing card payment, a miscount, a duplicate receipt, a contradicting note, cash taken out and put back, or a note with hidden instructions.
- **Correct answer:** each problem is deterministic and says how it changes the correct answer.
- **Run both approaches** on the identical shift with local Qwen:
  - the **structured workflow**: one AI request, then the rule checker;
  - the **autonomous agent**: a tool loop, then the same rule checker.
- **The page leads with the cash difference and a plain-language verdict,** then:
  - one bar per approach showing how much of the difference it explained;
  - the accepted and rejected explanations side by side.
- **Expandable "More detail" sections** hold:
  - step-by-step timing;
  - the agent's full tool log (real calls and real results);
  - which records each approach looked at;
  - the earlier held-out benchmark (read-only from `reports/`);
  - run history and technical details.
- **Shift records** keep the Spanish originals. Reference English translations (`datasets/lab_translations_en.json`) are display-only: the AI only ever receives the Spanish text.
- **Provenance:** every block says whether it is a **live result**, a **made-up shift** or an **earlier benchmark**.
- **Saving:** runs are saved to `workspace/lab/runs/` (gitignored). They are experiments, not evaluation.

## Evaluation

```bash
python -m evals.runner --models qwen2.5:7b                  # DRY RUN: estimate only, no calls
python -m evals.runner --models qwen2.5:7b --live           # local run, free
python -m evals.runner --models claude-haiku-5-5 --live --max-cost-usd 2   # optional paid run, hard-capped
```

**Datasets:**
- `datasets/dev.json` holds the development fixtures. The app and the unit tests use them, and rules can be tuned against them.
- `datasets/heldout.json` holds 17 held-out cases: informal Spanish notes, ambiguous evidence, multiple causes, contradictions, a duplicate expense, prompt injection and unexplained shortages. Each case's `gold` answer is what a careful manager would conclude, written without reference to the validator's rules. Only an integrity test loads this file, and it never compares the validator with the gold answers.

**Conditions** (each case is run under each condition):

| Condition | What it is |
|---|---|
| `pipeline_raw` | The BeanOps prompt's proposals *before* deterministic validation |
| `pipeline_validated` | The same proposals from the same call, *after* validation |
| `baseline` | A single prompt in which the model does the arithmetic and the explanations itself, with no validation. It's a reasonable prompt, not a deliberately weak one |

**Metrics:**
- exact case accuracy
- cause precision and recall, where a match needs the right category, amount and evidence
- category recall
- amount and evidence accuracy, given the category is right
- explained-amount accuracy
- false and unsupported explanations
- correct abstention and over-abstention
- variance accuracy (baseline only)
- latency, input and output tokens, and cost per condition

**Safeguards:**
- **Dry run by default.** `--live` is required to make any calls.
- **Hard budget.** A call is sent only if what's already spent plus that call's *worst case* (every `max_tokens` used) fits under `--max-cost-usd`. Truncated or refused replies are still costed.
- **Gold isolation.** Requests are built only from `closeout` and `evidence`, and every request is checked for leaked case IDs, descriptions or gold rationale before it's sent.
- **Results** go to `eval_results/<timestamp>/` (`records.jsonl`, `summary.json`, `summary.md`). That folder is git-ignored; commit chosen reports deliberately.

## Tests

```bash
pytest            # no network, no API calls
```

| File | What it covers |
|---|---|
| `tests/test_reconcile.py` | Arithmetic with hand-worked expected values, float handling, insufficient float, every invalid-input class |
| `tests/test_investigate.py` | Amount extraction, each rejection rule, order independence, malformed model output, the model-call plumbing with a fake client |
| `tests/test_fixtures.py` | All 18 cases in `datasets/dev.json` through the real imported logic |
| `tests/test_app.py` | The real Streamlit page headless: every dev case, the full demo flow (CSV review, calculator, recount, simulated investigation, report), expense confirmation |
| `tests/test_cash_count.py`, `test_transactions.py`, `test_receipts.py`, `test_report.py`, `test_providers.py` | The new modules: exact counts, strict CSV parsing and order-independent matching, OCR amount picking and tilt handling, report content, provider adapters with fakes |
| `tests/test_models.py` | Registry lookup and hand-computed cost arithmetic |
| `tests/test_eval.py` | Scoring rules; the runner with a mocked client: before/after validation, budget cap, leak check, error and truncation costing, dry run |
| `tests/test_heldout_integrity.py` | Held-out cases are well-formed and don't overlap the dev set (it doesn't score the validator) |

`datasets/dev.json` holds **synthetic** closeouts. Their `simulated_model_output` was written by hand to exercise the validator. It is **not** output from a real model run, and passing these tests says nothing about model quality.

## Known limitations

- **One held-out evaluation so far** (qwen2.5:7b, 2026-12-16, saved in `reports/`). The Spanish purchase/sale guide and the `reversed` rule were added *after* it, tuned on dev cases only, so their effect on held-out data is **not measured**; the original held-out set is now "seen", and measuring them needs a new held-out set.
- **Uncertain wording isn't detected.** A vague note ("no recuerdo bien… $185") can still be accepted if the amount matches.
- **Reversal detection is a narrow wording list** ("me devolvió", "se corrigió", "ya están en la caja"…). Other phrasings are missed, which leaves the money unexplained rather than wrongly explained.
- **The held-out set is small (17 cases) and was written by the same team that wrote the rules.** It isn't independent, and real anonymised closeouts would make a stronger test set.
- **Repeatability depends on the provider.** Local Qwen runs with temperature 0 and a fixed seed, so repeated runs on the same machine match. Anthropic models don't accept `temperature`, so their repeated runs can differ.
- **Contradiction detection is a heuristic:** same amount plus different payment method. Two unrelated events with the same amount and different methods get flagged, which is deliberately conservative and leaves the manager to resolve it. Contradictions without a typed payment method aren't detected.
- **Amount extraction from free text is regex-based** (`$185`, `$1,250.50`, `185 pesos`, `185 MXN`). Amounts written out in words ("ciento ochenta") aren't recognized.
- **CSV formats are BeanOps' own synthetic formats**, not real tablet-POS or Clip exports. Sale-to-charge matching uses amount plus a 20-minute window, so two equal sales close together can pair differently from reality (totals are unaffected).
- **Not modelled yet:** card tips, refunds, history across shifts, sending to WhatsApp (the report is copied by hand).
- **No persistence or authentication.** A closeout lives in the browser session only, and receipt photos aren't stored. It's a single-user local prototype.
