"""Recursive multi-step prediction for all (store, sku) pairs.

For each future day we rebuild features (lags / rolls) using both the
historical sales and previously-predicted qtys, then call LightGBM.
Future-day `price` and `on_promo` default to the latest observed values
since the optimizer only needs aggregate quantities, not P&L per day.
"""
from __future__ import annotations

import lightgbm as lgb
import numpy as np
import pandas as pd
from sqlalchemy import text

import config
from db.init_db import get_engine
from forecast.features import build_features, feature_columns


def _latest_price(sales: pd.DataFrame) -> pd.DataFrame:
    last = (
        sales.sort_values("dt")
        .groupby(["store_id", "sku_id"])
        .agg(price=("price", "last"))
        .reset_index()
    )
    last["on_promo"] = 0
    return last


def _load_tables(engine) -> dict[str, pd.DataFrame]:
    return {
        "sales": pd.read_sql(text("SELECT * FROM sales"), engine, parse_dates=["dt"]),
        "skus": pd.read_sql(text("SELECT * FROM skus"), engine),
        "stores": pd.read_sql(text("SELECT * FROM stores"), engine),
    }


def _load_model(cfg=config):
    return lgb.Booster(model_file=str(cfg.MODEL_PATH))


def predict_all(model=None, horizon: int | None = None, cfg=config) -> pd.DataFrame:
    """Predict horizon days for every (store, sku). Returns long DataFrame."""
    horizon = horizon or cfg.FORECAST_HORIZON
    if model is None:
        model = _load_model(cfg)

    engine = get_engine(cfg)
    tables = _load_tables(engine)
    sales, skus, stores = tables["sales"], tables["skus"], tables["stores"]
    sales["dt"] = pd.to_datetime(sales["dt"])

    last_date = sales["dt"].max()
    price_table = _latest_price(sales)

    history = sales.copy()
    feat_cols = feature_columns()
    predictions = []

    for step in range(1, horizon + 1):
        future_dt = last_date + pd.Timedelta(days=step)
        future_rows = price_table.copy()
        future_rows["dt"] = future_dt
        future_rows["qty"] = 0  # placeholder; not used as a feature for this row

        extended = pd.concat(
            [history[["dt", "store_id", "sku_id", "qty", "price", "on_promo"]], future_rows[["dt", "store_id", "sku_id", "qty", "price", "on_promo"]]],
            ignore_index=True,
        )
        feats = build_features(extended, skus, stores)
        target_rows = feats[feats["dt"] == future_dt].copy()
        X = target_rows[feat_cols]
        target_rows["pred_qty"] = np.clip(model.predict(X), 0, None)

        predictions.append(
            target_rows[["store_id", "sku_id", "dt", "pred_qty"]].rename(columns={"dt": "date"})
        )

        # roll the prediction into history so next step can use it for lag_1 etc.
        new_history = future_rows.copy()
        new_history["qty"] = target_rows["pred_qty"].round().astype(int).to_numpy()
        history = pd.concat([history, new_history], ignore_index=True)

    out = pd.concat(predictions, ignore_index=True)
    out["date"] = pd.to_datetime(out["date"]).dt.date
    out["pred_qty"] = out["pred_qty"].astype(float).clip(lower=0.0)
    return out


def aggregate_demand(predictions: pd.DataFrame) -> dict:
    """Sum predicted qty per (store, sku) for the horizon."""
    grouped = predictions.groupby(["store_id", "sku_id"])["pred_qty"].sum()
    return {(int(s), int(k)): float(v) for (s, k), v in grouped.items()}


if __name__ == "__main__":
    preds = predict_all()
    print(preds.head())
    demand = aggregate_demand(preds)
    print(f"aggregate demand entries: {len(demand)}")
