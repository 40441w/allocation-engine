"""Train LightGBM on time-split sales features, compare against baseline.

训练即「产出一个带元数据的新模型版本」：通过 ModelRegistry 保存（同时同步更新
legacy 的 MODEL_PATH 指针），并打印 model 与 seasonal-naive baseline 的 WMAPE 对比
（AT-F1）。
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor

import config
from allocation_engine.adapters.model_registry_file import FileModelRegistry
from allocation_engine.adapters.repository_sql import create_repository
from forecast.baseline import seasonal_naive_on_validation
from forecast.features import build_features, feature_columns, categorical_columns


def _wmape(actual: np.ndarray, pred: np.ndarray) -> float:
    actual = np.asarray(actual, dtype=float)
    pred = np.asarray(pred, dtype=float)
    denom = np.abs(actual).sum()
    if denom == 0:
        return float("inf")
    return float(np.abs(pred - actual).sum() / denom)


def train_model(df_features: pd.DataFrame, cfg=config) -> dict:
    """Time-split fit; 不直接落盘，返回训练好的 booster + 指标 + 训练元信息。

    保存交由 main() 经 ModelRegistry 完成（带完整元数据），便于版本化与回溯。
    """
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

    return {
        "booster": model.booster_,
        "wmape_model": wmape_model,
        "valid_split_dt": split_dt,
        "feature_columns": feat_cols,
        "n_train_rows": int(len(train)),
        "n_valid_rows": int(len(valid)),
    }


def main(cfg=config) -> dict:
    repo = create_repository()
    sales, skus, stores = repo.load_sales(), repo.load_skus(), repo.load_stores()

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

    # 训练 = 产出一个带元数据的新模型版本（注册表 save 时同步更新 MODEL_PATH 指针）。
    registry = FileModelRegistry(cfg.MODEL_REGISTRY_DIR, cfg.MODEL_PATH)
    metadata = {
        "train_start": str(pd.to_datetime(sales["dt"]).min().date()),
        "train_end": str(pd.to_datetime(sales["dt"]).max().date()),
        "valid_split_dt": str(pd.to_datetime(result["valid_split_dt"]).date()),
        "feature_columns": result["feature_columns"],
        "n_train_rows": result["n_train_rows"],
        "n_valid_rows": result["n_valid_rows"],
        **summary,
    }
    version = registry.save(result["booster"], metadata)

    summary["model_version"] = version
    print("[train] ", summary)
    return summary


if __name__ == "__main__":
    main()
