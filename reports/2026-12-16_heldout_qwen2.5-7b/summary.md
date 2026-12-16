# Evaluation 20261216T053720Z

Dataset: `datasets/heldout.json` · effort: model default · spent $0 of $0

## qwen2.5:7b

| metric | pipeline_raw | pipeline_validated | baseline |
|---|---|---|---|
| exact_case_accuracy | 0.5294 | 0.7059 | 0.1765 |
| precision | 0.5 | 0.8889 | 0.1818 |
| recall | 0.6154 | 0.6154 | 0.3077 |
| category_recall | 0.6154 | 0.6154 | 0.3846 |
| amount_accuracy_given_category | 1.0 | 1.0 | 0.8 |
| evidence_accuracy_given_category | 1.0 | 1.0 | 1.0 |
| explained_amount_accuracy | 0.5882 | 0.7059 | 0.1765 |
| false_explanations | 8 | 1 | 18 |
| unsupported_explanations | 8 | 1 | 17 |
| cases_with_false_explanation | 7 | 1 | 12 |
| abstention_correct | 3/7 | 6/7 | 0/7 |
| over_abstention | 0/10 | 3/10 | 2/10 |
| variance_accuracy | None | None | 0.0588 |

- **pipeline usage:** {"calls": 16, "errors": 0, "input_tokens": 12000, "output_tokens": 1325, "cost_usd": "0", "mean_s": 8.668, "median_s": 6.278, "max_s": 30.887}
- **baseline usage:** {"calls": 17, "errors": 0, "input_tokens": 7129, "output_tokens": 2633, "cost_usd": "0", "mean_s": 14.765, "median_s": 10.71, "max_s": 30.52}
