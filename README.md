# BeanOps starter
Synthetic demonstration, not production-ready. Python 3.10+.

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# add your Anthropic API key to .env, never commit it
streamlit run app.py
```

Default sample loads automatically. Upload a closeout object from cases.json (not the outer case). The 20 cases are initial fixtures, not measured evaluation results; they vary amounts across five scenario types. Expand with distinct scenarios, a held-out dataset, receipt parsing, independent evidence amount verification, tool calling and a baseline comparison. The current prototype uses one model call, not an autonomous tool-calling agent. API calls may cost money. No data from real businesses should be uploaded without permission. No live API execution or end-to-end tests performed here.
