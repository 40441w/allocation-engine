# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

MVP of a Chinese-language inventory-transshipment assistant ("库存调拨智能助手"): a natural-language question flows through demand forecasting → MILP transfer optimization + clearance flagging → a text + chart answer in a Streamlit UI. All data is synthetic but its schema is intentionally drop-in compatible with real retail data (5 stores across 天津/北京/上海/成都/武汉, 50 SKUs, ~1.5 years of daily sales).

## Commands

This is a Windows / PowerShell project. The virtualenv lives at `.venv`; prefix Python with `.\.venv\Scripts\python.exe` (or activate via `.venv\Scripts\Activate.ps1`).

```powershell
.\start.ps1            # SQLite backend (zero deps) — creates venv, installs, inits DB, trains, launches UI
.\start.ps1 -Mysql     # same but via docker compose MySQL (polls healthcheck before init)
.\start.ps1 -Retrain   # force-rebuild synthetic data + refit model
.\start.ps1 -SkipUi    # stop after train, don't launch Streamlit
```

Individual pipeline stages (each module is runnable as `__main__`):

```powershell
python -m db.init_db          # drop+recreate schema, generate & bulk-load synthetic data
python -m forecast.train      # time-split fit; prints {wmape_model, wmape_baseline, improvement_pct}
python -m forecast.predict    # sanity-check recursive multi-step prediction
python view_accuracy.py       # standalone read-only accuracy report (per-category/city WMAPE)
streamlit run app.py          # launch UI manually
```

There is **no test suite, linter, or CI**. Acceptance is checked by running `forecast.train` (model WMAPE must beat baseline) and the three preset UI questions. `view_accuracy.py` is a throwaway diagnostic tool — deletable with zero impact, nothing imports it.

## Architecture

Strict one-directional layering; each layer's output is a documented contract the next consumes. **Read `config.py` first** — every tunable constant and the LLM/DB switches live there.

```
app.py (Streamlit)
  └─ agent/agent.py        run_agent() → {"text", "charts"}
       ├─ agent/tools.py   4 pure-function tools + OpenAI tool schemas
       │    ├─ forecast/predict.py   predict_all() / aggregate_demand()
       │    └─ optimize/allocate.py  optimize_allocation() / flag_clearance()
       └─ DeepSeek API (OpenAI-compatible) OR keyword rule router
  data/generate_data.py → db/init_db.py → {sales, skus, stores, inventory} tables
  forecast/{baseline,features,train}.py  (offline: produces models/lgb_model.txt)
```

Key cross-file contracts (grep before changing any signature):
- `predict_all()` → `DataFrame[store_id, sku_id, date, pred_qty]`
- `aggregate_demand()` → `dict{(store_id, sku_id): total_qty}`
- `optimize_allocation()` → `{status, objective_profit, transfers[], summary}`
- `flag_clearance()` → `list[{store_id, sku_id, sell_through, on_hand, predicted_demand, reason}]`
- tools return JSON-serializable dicts (LLM round-trips them); `run_agent()` → `{text, charts}`

### Forecasting
`forecast/features.py` builds lag/rolling features **after** `groupby(store_id, sku_id).shift(...)` — this grouped-shift-before-rolling ordering is the single guard against future-data leakage. If the model ever fails to beat baseline, suspect this. `feature_columns()` / `categorical_columns()` define the exact column set & order; the trained booster expects that order, so `predict.py` and `view_accuracy.py` both call them rather than hardcoding.

`forecast/train.py` does a **time-based split** (`dt < END_DATE - VALID_DAYS`), never random — random splitting would leak. Metric is WMAPE = `Σ|pred-actual| / Σ|actual|`. `forecast/baseline.py` (seasonal-naive: predict same weekday last week) is the floor the model must beat (ADR-001).

`forecast/predict.py` does recursive multi-step forecasting: each predicted day is rolled back into history so the next day's lag features see it. Future-day price/promo default to last observed values (the optimizer only needs aggregate quantities).

### Optimization
`optimize/allocate.py` is a PuLP/CBC MILP maximizing `Σ margin·sold − Σ transfer_cost·x − Σ holding_cost·leftover` subject to per-store capacity and no-overshipping. CBC ships with PuLP — no external solver. Clearance is a **separate sell-through threshold rule** (`flag_clearance`), deliberately NOT folded into the MILP (ADR-003). Transfers come back with bare IDs; `agent/tools.py` decorates them with store/SKU names.

### Agent
`agent/agent.py` has two interchangeable modes returning the same `{text, charts}` contract:
1. **LLM mode** (`USE_LLM` true AND `DEEPSEEK_API_KEY` set): OpenAI-style tool-calling loop (max 4 rounds) against DeepSeek.
2. **Rule mode** (no key, or LLM call raises): `_route_rule_based()` keyword router. The demo must work end-to-end with no API key, so keep this path functional whenever you touch tools.

`_charts_from_tool()` maps each tool's output to chart specs; `_summarise_rule_based()` is the rule-mode text generator. A new tool needs entries in `TOOL_REGISTRY`, `TOOL_SCHEMAS`, plus (for the no-key path) `_route_rule_based` and `_summarise_rule_based`.

In the UI, chat history accumulates in `st.session_state.messages` but `st.session_state.charts` is **replaced every turn** (`app.py`), so the right-hand dashboard only ever shows the latest answer's charts. Chart specs are `{type: bar|line, title, data:[{label, value}]}`; `_render_chart` renames `label`/`value` to 项目/数值.

## Conventions & gotchas

- **Config is the single source of truth.** `config.py` reads `DB_URL`, `DEEPSEEK_*`, and `USE_LLM` from env / `.env`. Default `DB_URL` is MySQL on host port **3307** (docker maps 3307→3306 to avoid colliding with a local MySQL); `DB_URL_FALLBACK` is SQLite.
- **MySQL → SQLite fallback is automatic.** `db.init_db._connect_with_retry` retries (30×2s for first-run bootstrap) then falls back to SQLite. `get_engine()` (retries 3×1s) is the shared engine helper used by every data-reading module. Both DDL dialects (`_DDL_MYSQL`, `_DDL_SQLITE`) are maintained — keep them in sync. SQLite vs MySQL date SQL differs (`query_sales` branches on backend name).
- **Synthetic data realism is tuned, not accidental.** `data/generate_data.py` concentrates each SKU's stock at one random "overstock" store (25–40 weeks cover) and keeps others thin (0.3–1.2 weeks) so the MILP finds meaningful transfers; base daily demand is 3–12 units. Shrinking these collapses transfer volumes. `RANDOM_SEED=42` makes everything reproducible.
- **Secrets:** `.env` is gitignored and holds the real DeepSeek key — never echo, log, or commit it. `models/*.txt` and `*.db` are also gitignored (training artifacts).
- **Chinese-first:** UI text, prompts, tool descriptions, and keyword routing are all Chinese. Match that when editing user-facing strings or rule-router keywords.
- If editing this on Windows and `.ps1` is blocked, use `start.bat` (it bypasses execution policy).
