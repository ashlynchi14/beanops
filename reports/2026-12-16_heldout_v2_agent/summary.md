# Evaluation 20261216T071033Z

Dataset: `datasets/heldout_v2.json` · effort: model default · spent $0 of $0

## qwen2.5:7b

| metric | pipeline_raw | pipeline_validated | baseline | agent_raw | agent_validated | agent_with_fallback |
|---|---|---|---|---|---|---|
| exact_case_accuracy | 0.5833 | 0.8333 | 0.0833 | 0.5417 | 0.5833 | 0.5833 |
| precision | 0.5926 | 1.0 | 0.0714 | 0.9 | 1.0 | 1.0 |
| recall | 0.7619 | 0.7619 | 0.0952 | 0.4286 | 0.4286 | 0.4286 |
| category_recall | 0.8571 | 0.7619 | 0.3333 | 0.4286 | 0.4286 | 0.4286 |
| amount_accuracy_given_category | 0.8889 | 1.0 | 0.2857 | 1.0 | 1.0 | 1.0 |
| evidence_accuracy_given_category | 0.8889 | 1.0 | 0.8571 | 1.0 | 1.0 | 1.0 |
| explained_amount_accuracy | 0.7083 | 0.8333 | 0.125 | 0.5417 | 0.5833 | 0.5833 |
| false_explanations | 11 | 0 | 26 | 1 | 0 | 0 |
| unsupported_explanations | 9 | 0 | 21 | 1 | 0 | 0 |
| cases_with_false_explanation | 10 | 0 | 21 | 1 | 0 | 0 |
| abstention_correct | 2/6 | 6/6 | 1/6 | 5/6 | 6/6 | 6/6 |
| over_abstention | 0/18 | 4/18 | 1/18 | 9/18 | 9/18 | 9/18 |
| variance_accuracy | None | None | 0.0 | None | None | None |

- **agent behaviour:** {"investigations": 24, "status": {"finalized": 10, "abstained": 13, "failed": 0, "no_discrepancy": 1}, "failure_reasons": {}, "fallback_used": 0, "steps_mean": 5.48, "steps_max": 8, "tool_calls_total": 126, "tool_counts": {"calculate_remaining_gap": 33, "check_contradictions": 20, "compare_transactions": 13, "finalize_investigation": 23, "request_clarification": 1, "search_receipts": 13, "search_shift_notes": 23}, "repeats": 5, "invalid_outputs": 0, "forced_finals": 3, "clarification_requests": 1, "gold_evidence_coverage_mean": 0.9444, "cases_full_coverage": "17/18"}
- **pipeline usage:** {"calls": 23, "errors": 0, "input_tokens": 37085, "output_tokens": 2214, "cost_usd": "0", "mean_s": 8.539, "median_s": 7.285, "max_s": 14.837}
- **baseline usage:** {"calls": 24, "errors": 0, "input_tokens": 11965, "output_tokens": 3626, "cost_usd": "0", "mean_s": 10.858, "median_s": 10.12, "max_s": 20.703}
- **agent usage:** {"calls": 23, "errors": 0, "input_tokens": 200448, "output_tokens": 5158, "cost_usd": "0", "mean_s": 20.033, "median_s": 18.576, "max_s": 40.892}
