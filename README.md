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
app.py          Streamlit UI (Spanish). Collects input, displays results. No business rules.
  │
  ├── reconcile.py    Pure, deterministic money logic (Decimal only). No AI, no UI.
  │                   parse_closeout() → validate everything, report ALL errors
  │                   reconcile()      → every derived figure
  │
  └── investigate.py  Evidence + AI investigation
                      parse_evidence()       → validate staff notes
                      request_hypotheses()   → ONE Claude call (structured JSON output)
                      validate_hypotheses()  → deterministic accept/reject with reasons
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

## Using the app

1. Choose an example closeout, upload JSON, or fill in a blank form.
2. Review the result: expected cash, the faltante/sobrante, the float to keep and the envelope amount.
3. Use **"Probar con respuesta simulada (sin costo)"** to run a fixture's hand-written proposals through the real validator, at no cost.
4. Use **"Investigar con IA (1 llamada de pago)"** to make one real API call. **This costs money.**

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
| `tests/test_app.py` | Headless render of the real Streamlit page for every case, plus the simulated investigation |
| `tests/test_models.py` | Registry lookup and hand-computed cost arithmetic |
| `tests/test_eval.py` | Scoring rules; the runner with a mocked client: before/after validation, budget cap, leak check, error and truncation costing, dry run |
| `tests/test_heldout_integrity.py` | Held-out cases are well-formed and don't overlap the dev set (it doesn't score the validator) |

`datasets/dev.json` holds **synthetic** closeouts. Their `simulated_model_output` was written by hand to exercise the validator. It is **not** output from a real model run, and passing these tests says nothing about model quality.

## Known limitations

- **No held-out evaluation yet.** A local probe on the *dev* cases only (qwen2.5:7b, 2026-12-16) returned schema-valid JSON for 14 of 14 calls, averaging about 5.6 s per call. It also showed one wrong category, one missed cause, and one false explanation that the validator let through: the validator can't detect a vague note such as "no recuerdo".
- **The held-out set is small (17 cases) and was written by the same team that wrote the rules.** It isn't independent, and real anonymised closeouts would make a stronger test set.
- **Runs aren't deterministic.** Current models don't accept `temperature`, so repeated runs can differ; a single run gives an estimate, not a precise rate.
- **Contradiction detection is a heuristic:** same amount plus different payment method. Two unrelated events with the same amount and different methods get flagged, which is deliberately conservative and leaves the manager to resolve it. Contradictions without a typed payment method aren't detected.
- **Amount extraction from free text is regex-based** (`$185`, `$1,250.50`, `185 pesos`, `185 MXN`). Amounts written out in words ("ciento ochenta") aren't recognized.
- **Not modelled yet:** denomination-level cash counts, card tips, refunds, receipt images, Clip/POS imports, the WhatsApp report, and history across shifts.
- **No persistence or authentication.** It's a single-user local prototype.
