# Analysis: agent vs single call on held-out v2 (qwen2.5:7b, local, 2026-12-16)

The raw results are in `records.jsonl`, `summary.json` and `summary.md`, kept unmodified (see `PROVENANCE.md`). This file only interprets them. No code, prompt, rule or dataset was changed after seeing them.

**Scope:**
- 24 synthetic cases: 18 with a real cause (21 gold causes in all), 5 where abstaining is correct, and 1 balanced drawer.
- One model and one run; with temperature 0 and a fixed seed, repeated runs on this machine should match.
- The cases were written by the same person who wrote the rules. Treat the differences as directional.

## Decision (rule fixed before the run)

The agent would become the default only if it met all three criteria:

| Criterion | Agent | Single call | Met? |
|---|---|---|---|
| Exact case accuracy ≥ single call | 14/24 (58%) | 20/24 (83%) | **No** |
| False explanations ≤ single call | 0 | 0 | Yes |
| Median latency ≤ 60 s | 18.6 s | 7.3 s | Yes |

**Decision: the single call stays the default.** The agent stays available as "Agente (experimental)".

## Headline

| Metric | Baseline | Single call: raw | **Single call: validated** | Agent: raw | **Agent alone (validated)** | Agent + fallback |
|---|---|---|---|---|---|---|
| Cases fully correct | 2/24 | 14/24 | **20/24** | 13/24 | **14/24** | 14/24 |
| Recall (gold causes found) | 2/21 | 16/21 | **16/21** | 9/21 | **9/21** | 9/21 |
| Precision | 7% | 59% | **100%** | 90% | **100%** | 100% |
| False explanations | 26 | 11 | **0** | 1 | **0** | 0 |
| Correct abstentions | 1/6 | 2/6 | **6/6** | 5/6 | **6/6** | 6/6 |
| Gave up although a real cause existed | 1/18 | 0/18 | **4/18** | 9/18 | **9/18** | 9/18 |
| Amount and evidence correct (when category right) | 29% / 86% | 89% / 89% | 100% / 100% | 100% / 100% | 100% / 100% | 100% / 100% |
| Latency per investigation (mean / median / max) | 10.9 / 10.1 / 20.7 s | 8.5 / 7.3 / 14.8 s | same call | 20.0 / 18.6 / 40.9 s | same run | same run |
| Input tokens, all cases | 12k | 37k | same call | **200k** | same run | same run |

**"Agent + fallback" equals "agent alone" because the agent never failed:**
- 0 step-limit failures, 0 timeouts, 0 invalid replies;
- 23 runs ended in `finalize_investigation` (10 with explanations, 13 abstentions);
- 1 balanced drawer needed no call.

The fallback only covers *failures*, so it never triggered. Abstentions aren't failures and are scored as the agent's answer.

## What the agent did well

- **The protocol is reliable.** 126 actions with 0 invalid replies. 5 repeated calls were caught; 3 runs were forced to finalize and did so. The loop limits did their job.
- **No false explanations.** It made 1 raw false explanation (validator rejected) versus 11 raw for the single call. It's cautious.
- **One case where step-by-step investigation beat the single call** (v2-06, cash withdrawn and then returned). The single call merged the withdrawal and the water purchase into one $275 explanation, which the validator rejected. The agent called `check_contradictions` on all three notes, proposed only the $75, and was correct.
- **It found the evidence:** gold-evidence coverage was 94% (17/18 cases fully covered). The one miss (v2-22) never searched the notes at all.

## Why it lost: it found the evidence but didn't commit

| Pattern (from the saved traces) | Cases | What happened |
|---|---|---|
| **Checked an empty draft, then abstained** | v2-02, v2-03, v2-24 | Retrieved the right evidence (T1, N2, T1+T2), called `calculate_remaining_gap` with **no** explanations, and finalized "Insufficient evidence". The single call got v2-02 and v2-03 right. |
| **One rejection, then gave up** | v2-04, v2-21, v2-18, v2-23, v2-20 | Drafted the *wrong* item first (the $95 distractor, the duplicate $60 ice, a merged $35, the wrong change direction). The validator correctly rejected it, and the agent abstained instead of trying the correct evidence that was already in view (N3, T1, N4+N11). The "you may correct or drop rejected proposals" hint didn't change this. |
| **Dropped an accepted cause** | v2-05 | Checked both causes separately; **both were accepted**. It then finalized with only one of them. |
| **Skipped the search** | v2-22 | Went straight to `check_contradictions([])` and abstained without reading any note. |

Likely underlying cause (a hypothesis, not tested): spreading the task over 5–8 turns, with growing context, makes a 7B model treat every tool result as a reason for caution. The single call sees all the evidence at once and only has to make one decision. The agent also reads about 5× more input tokens per case.

## Single-call failures on v2 (for completeness)

| Case | What happened |
|---|---|
| v2-06 | Merged the withdrawal and the water into $275; the validator rejected it; over-abstained (the agent got this one right) |
| v2-20 | "Cancelled by mistake but paid": called it a *voided sale* (wrong direction), rejected. Both methods missed it; the agent asked a reasonable clarification question here instead |
| v2-23 | "Customer left without change": chose *excess* change instead of *insufficient* change, rejected. The Spanish guide didn't prevent this direction error |
| v2-24 | Two transfers merged into one $350 explanation citing both; rejected as unsupported |

All four are rejected safely, so there are no false explanations. These are candidate improvements, but they must be measured on a **new** set (v3), since v2 has now been seen.

## Tool usage

| Tool | Calls |
|---|---|
| `calculate_remaining_gap` | 33 |
| `search_shift_notes` | 23 |
| `finalize_investigation` | 23 |
| `check_contradictions` | 20 |
| `compare_transactions` | 13 |
| `search_receipts` | 13 |
| `request_clarification` | 1 |

That's 5.5 steps per investigation on average (8 at most). Repeats: 5. Forced finals: 3.

## What these results do and don't show

- **They show:** on this set and this model, giving the model tools and turns **did not improve** accuracy. It cut recall from 16/21 to 9/21 at about 2.5× the latency, without reducing false explanations (both are 0 after validation). Its weakness is deciding, not finding.
- **They don't show** that agents can't help here. A larger model, a different stopping strategy, or cases where evidence truly can't fit in one prompt might change the result. None of those were tested.
- **v2 is now "seen".** Any change motivated by these traces (for example, requiring at least one draft before abstaining) must be evaluated on a new set.
