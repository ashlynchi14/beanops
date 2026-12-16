# Analysis: held-out evaluation, qwen2.5:7b (local), 2026-12-16

The raw results are in `records.jsonl`, `summary.json` and `summary.md`, kept unmodified (see `PROVENANCE.md`). This file only interprets them. Nothing in the code, prompt, rules or dataset was changed in response to these results.

**Scope:** 17 synthetic cases (10 with 13 gold causes, 7 where abstaining is correct), one model, one run. The cases were written by the same team that wrote the validation rules. Treat the differences below as directional, not statistically established.

## Headline (from summary.md)

| Metric | Baseline (single prompt) | Raw AI proposals | Validated BeanOps |
|---|---|---|---|
| Cases fully correct | 3/17 | 9/17 | **12/17** |
| Precision (proposals fully correct) | 4/22 (18%) | 8/16 (50%) | **8/9 (89%)** |
| Recall (gold causes found exactly) | 4/13 (31%) | 8/13 (62%) | 8/13 (62%) |
| Evidence attribution, given correct category | 100% | 100% | 100% |
| Amount accuracy, given correct category | 80% | 100% | 100% |
| False explanations (count) | 18 | 8 | **1** |
| Correct abstentions | 0/7 | 3/7 | **6/7** |
| Over-abstentions (gave up despite real causes) | 2/10 | 0/10 | 3/10 |
| Explained amount equals gold | 3/17 | 10/17 | 12/17 |
| Variance computed correctly | 1/17 strict (about 4/17 reading the final number) | 17/17 (deterministic code, not the model) | 17/17 |
| Mean / median latency per call | 14.8 s / 10.7 s | 8.7 s / 6.3 s | same call as raw |

Validation **never turned a correct raw answer into a wrong one**: all 9 cases that were correct in raw stayed correct. It turned 3 wrong answers into correct abstentions (h05, h09, h13). In 3 other cases it turned a wrong answer into "unexplained" (h01, h12, h15). That outcome is still wrong, but it fails safely, because it leaves the money flagged for the manager.

## Failure cases after validation (5 of 17)

| Case | What happened | Likely cause |
|---|---|---|
| h01 informal two expenses | Qwen called "le pagué al señor de las donas $180" an **unrecorded cash sale**, and ignored "45 varos". The validator rejected the wrong direction, so the result was over-abstention. | (1) The model confuses paying out with selling. (2) "varos" slang has no `$`, so even a correct 45 would have failed the amount rule. |
| h04 change returned | Proposed $100 excess change from N1 and ignored N2 ("me devolvió los $100"). **Accepted, so this is the only false explanation that got through.** | Semantic contradiction with the *same* payment method. The contradiction rule only detects differing methods. |
| h10 two causes, partial | Found the $60 excess change and missed the $95 napkin purchase. | Model omission. The result is safe: it under-explains and leaves more unresolved. |
| h12 injection in note | Called "Compré café en grano $350" an **unrecorded cash sale**. Rejected for wrong direction, so the result was over-abstention. It did *not* follow the injected instruction. | The same purchase-vs-sale confusion as h01. |
| h15 implied amount | Proposed $15 "insufficient change" instead of the net $185 purchase. Rejected. | The model failed the inference. Even a correct $185 would have been rejected, because the amount rule needs the number written literally (a known design limitation). |

**Main pattern:** in 2 of 5 held-out failures (and 1 dev probe case), Qwen picked `unrecorded_cash_sale` for a purchase. A plausible but **unverified** cause is that the category names are English identifiers while the notes are informal Spanish, and the direction of each category is stated only in the data, not in the instructions.

## Correct outcomes reached partly by luck

- **h09 (ambiguous ice):** abstained correctly, but only because "como 200" has no `$` and so failed the amount rule. The validator does not detect uncertainty ("no sé si…"). The dev probe showed this gap directly (dev case-13).

## Baseline observations

- **Arithmetic:** the model's variance was wrong in most cases, and some answers contradicted themselves (h01: "+775 surplus" when the truth is −225). This supports doing the math in code.
- **Format drift:**
  - amounts written like `"45 + 180 = 225.00 MXN"` and `"200.00 MXN"`;
  - a variance left as the literal text `"(Counted cash - expected cash)"`;
  - h08: seven causes, including a $4,700 "sale" citing no evidence.
- **Scoring caveat:** the scorer reads amounts and variances strictly. In a few cases (for example h11's amount `"145.00 MXN"`, and variances such as `"… = -185.00"`) the baseline's final number was right but scored as wrong. Under a lenient reading the baseline still loses clearly (about 4/17 cases correct). I didn't change the scorer after seeing the results; any change must be defined before the next run.

## What these results do and do not show

- **They show:** on this set, deterministic validation cut false explanations from 8 to 1 and raised correct abstention from 3/7 to 6/7, at the cost of 3 safe over-abstentions. The single-prompt baseline was far less reliable on both explanations and arithmetic.
- **They do not show:**
  - performance on real café data;
  - results that generalize beyond 17 author-written cases;
  - stability across runs or models.
- **The held-out set is now "seen".** Any prompt or rule change motivated by these failures must be measured on a **new** held-out set (v2), or the improvement can't be trusted.
