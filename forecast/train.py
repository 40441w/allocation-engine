"""Train LightGBM on time-split sales features, compare against baseline.

Saves the booster to MODEL_PATH (see config). Prints WMAPE for both the
model and the seasonal-naive baseline so AT-F1 can be checked at a glance.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sqlalchemy import text

import config
from db.init_db import get_engine
from forecast.baseline import seasonal_naive_on_validation
from forecast.features import build_features, feature_columns, categorical_columns


def _wmape(actual: np.ndarray, pred: np.ndarray) -> float:
    actual = np.asarray(actual, dtype=float)
    pred = np.asarray(pred, dtype=float)
    denom = np.abs(actual).sum()
    if denom == 0:
        return float("inf")
    return float(np.abs(pred - actual).sum() / denom)


def _load_tables(engine) -> dict[str, pd.DataFrame]:
    return {
        "sales": pd.read_sql(text("SELECT * FROM sales"), engine, parse_dates=["dt"]),
        "skus": pd.read_sql(text("SELECT * FROM skus"), engine),
        "stores": pd.read_sql(text("SELECT * FROM stores"), engine),
    }


def train_model(df_features: pd.DataFrame, cfg=config) -> dict:
    """Time-split fit; saves model; returns WMAPE comparison dict."""
    feat_cols = feature_columns()
    cat_cols = categorical_columns()

    end_dt = pd.to_datetime(cfg.END_DATE)
    split_dt = end_dt - pd.Timedelta(days=cfg.VALID_DAYS)

    train = df_features[df_features["dt"] < split_dt].copy()
    valid = df_features[df_features["dt"] >= split_dt].copy()

    X_train, y_train = train[feat_cols], train["qty"]
    X_valid, y_valid = valid[feat_cols], valid["qty"]

    model = LGBMRegressor(
        n_estimators=500,
        learning_rate=0.05,
        num_leaves=31,
        random_state=cfg.RANDOM_SEED,
        objective="regression",
        verbosity=-1,
    )
    model.fit(
        X_train,
        y_train,
        eval_set=[(X_valid, y_valid)],
        categorical_feature=cat_cols,
    )
    pred = np.clip(model.predict(X_valid), 0, None)
    wmape_model = _wmape(y_valid.to_numpy(), pred)

    model.booster_.save_model(str(cfg.MODEL_PATH))

    return {"wmape_model": wmape_model, "valid_split_dt": split_dt}


def main(cfg=config) -> dict:
    engine = get_engine(cfg)
    tables = _load_tables(engine)
    sales, skus, stores = tables["sales"], tables["skus"], tables["stores"]

    feats = build_features(sales, skus, stores)
    result = train_model(feats, cfg)

    end_dt = pd.to_datetime(cfg.END_DATE)
    split_dt = end_dt - pd.Timedelta(days=cfg.VALID_DAYS)
    valid_dates = pd.date_range(split_dt, end_dt, freq="D")
    baseline_pred = seasonal_naive_on_validation(sales, valid_dates)

    sales_idx = sales.copy()
    sales_idx["dt"] = pd.to_datetime(sales_idx["dt"]).dt.date
    baseline_pred["date"] = pd.to_datetime(baseline_pred["date"]).dt.date
    joined = baseline_pred.merge(
        sales_idx[["dt", "store_id", "sku_id", "qty"]],
        left_on=["store_id", "sku_id", "date"],
        right_on=["store_id", "sku_id", "dt"],
        how="inner",
    )
    wmape_baseline = _wmape(joined["qty"].to_numpy(), joined["pred_qty"].to_numpy())

    improvement = (
        (wmape_baseline - result["wmape_model"]) / wmape_baseline * 100
        if wmape_baseline > 0 else 0.0
    )
    summary = {
        "wmape_model": round(result["wmape_model"], 4),
        "wmape_baseline": round(wmape_baseline, 4),
        "improvement_pct": round(improvement, 2),
    }
    print("[train] ", summary)
    return summary


if __name__ == "__main__":
    main()
