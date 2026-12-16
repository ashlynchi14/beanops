# Provenance (original, unmodified results)

- Run timestamp (UTC): 20261216T071033Z
- Code commit at run start: aa3aa77 (agent condition in the runner). Later commits before saving changed only the app, report and README, not the agent, runner, validator or dataset.
- Dataset: datasets/heldout_v2.json, sha256 7088399128a2f2fbc5fbe7d3e65ec2dde5306223dafa86fc03bd8c12f532c636 (frozen before any model run; pinned by tests/test_heldout_v2_integrity.py)
- Model: qwen2.5:7b via Ollama 0.40.21, digest 845dbda0ea48ed74…
- Settings: temperature 0, seed 0, num_ctx 8192. Agent: max 8 steps, 120 s budget, max 1500 tokens per step.
- Hardware: MacBook Air M4, 16 GB RAM. Cost: $0 (local).
- Command: python -m evals.runner --dataset datasets/heldout_v2.json --models qwen2.5:7b --conditions pipeline,baseline,agent --live --max-cost-usd 0
- Files copied verbatim from eval_results/20261216T071033Z/ before any analysis.
