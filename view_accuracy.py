"""查看已训练模型的预测准确率（独立工具脚本）。

这是一个**纯只读**的辅助脚本：
  - 不被项目里任何其他文件 import；
  - 只复用现有模块（config / db / forecast）来读数据和已存模型；
  - 不写库、不改模型、不产生任何副作用。
直接删除此文件不会影响项目其余任何功能。

用法（在项目根目录）：
    python view_accuracy.py            # 用已存模型 models/lgb_model.txt 评估
    python view_accuracy.py --retrain  # 先重新训练再评估（等价于 forecast.train）

指标说明：
  WMAPE   = Σ|预测-真实| / Σ|真实|   （越小越好，与 train.py 口径一致）
  准确率   = 1 - WMAPE                （直观百分比，<0 时截断为 0）
  MAE     = 平均绝对误差
  RMSE    = 均方根误差
  平均偏差 = 平均(预测-真实)           （>0 系统性高估，<0 系统性低估）
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd
import lightgbm as lgb

import config
from db.init_db import get_engine
from forecast.baseline import seasonal_naive_on_validation
from forecast.features import build_features, feature_columns
from forecast import train as train_mod


def _wmape(actual: np.ndarray, pred: np.ndarray) -> float:
    actual = np.asarray(actual, dtype=float)
    pred = np.asarray(pred, dtype=float)
    denom = np.abs(actual).sum()
    return float(np.abs(pred - actual).sum() / denom) if denom else float("inf")


def _metrics(actual: np.ndarray, pred: np.ndarray) -> dict:
    actual = np.asarray(actual, dtype=float)
    pred = np.asarray(pred, dtype=float)
    wmape = _wmape(actual, pred)
    return {
        "样本数": int(actual.size),
        "WMAPE": round(wmape, 4),
        "准确率": round(max(0.0, 1.0 - wmape), 4),
        "MAE": round(float(np.abs(pred - actual).mean()), 4),
        "RMSE": round(float(np.sqrt(((pred - actual) ** 2).mean())), 4),
        "平均偏差": round(float((pred - actual).mean()), 4),
    }


def _load_valid_frame(cfg=config) -> pd.DataFrame:
    """重建与训练时一致的验证集（dt >= END_DATE - VALID_DAYS）。"""
    engine = get_engine(cfg)
    sales = pd.read_sql("SELECT * FROM sales", engine, parse_dates=["dt"])
    skus = pd.read_sql("SELECT * FROM skus", engine)
    stores = pd.read_sql("SELECT * FROM stores", engine)

    feats = build_features(sales, skus, stores)
    end_dt = pd.to_datetime(cfg.END_DATE)
    split_dt = end_dt - pd.Timedelta(days=cfg.VALID_DAYS)
    valid = feats[feats["dt"] >= split_dt].copy()
    return valid, sales, split_dt, end_dt


def main(retrain: bool = False, cfg=config) -> None:
    if retrain:
        print("==> 重新训练模型 ...")
        train_mod.main(cfg)

    if not cfg.MODEL_PATH.exists():
        print(f"[错误] 未找到已训练模型: {cfg.MODEL_PATH}")
        print("        请先运行  python -m forecast.train  或加 --retrain 参数。")
        return

    valid, sales, split_dt, end_dt = _load_valid_frame(cfg)
    if valid.empty:
        print("[错误] 验证集为空，数据库里可能没有数据。请先运行 python -m db.init_db")
        return

    booster = lgb.Booster(model_file=str(cfg.MODEL_PATH))
    feat_cols = feature_columns()
    pred = np.clip(booster.predict(valid[feat_cols]), 0, None)
    actual = valid["qty"].to_numpy()

    print("\n" + "=" * 60)
    print(f"模型文件 : {cfg.MODEL_PATH}")
    print(f"验证区间 : {split_dt.date()}  ~  {end_dt.date()}  (最近 {cfg.VALID_DAYS} 天)")
    print("=" * 60)

    overall = _metrics(actual, pred)
    print("\n【整体准确率】")
    for k, v in overall.items():
        if k in ("WMAPE", "准确率"):
            print(f"  {k:<8}: {v:>10}   ({v * 100:.2f}%)")
        else:
            print(f"  {k:<8}: {v:>10}")

    # 与 seasonal-naive 基线对比（与 train.py 同口径）
    valid_dates = pd.date_range(split_dt, end_dt, freq="D")
    base = seasonal_naive_on_validation(sales, valid_dates)
    s = sales.copy()
    s["dt"] = pd.to_datetime(s["dt"]).dt.date
    base["date"] = pd.to_datetime(base["date"]).dt.date
    joined = base.merge(
        s[["dt", "store_id", "sku_id", "qty"]],
        left_on=["store_id", "sku_id", "date"],
        right_on=["store_id", "sku_id", "dt"], how="inner",
    )
    wmape_base = _wmape(joined["qty"].to_numpy(), joined["pred_qty"].to_numpy())
    impr = (wmape_base - overall["WMAPE"]) / wmape_base * 100 if wmape_base else 0.0
    print("\n【对比基线 seasonal-naive（上周同一星期几）】")
    print(f"  模型   WMAPE : {overall['WMAPE']:.4f}")
    print(f"  基线   WMAPE : {wmape_base:.4f}")
    print(f"  相对提升     : {impr:.2f}%   "
          f"({'模型更优 ✓' if overall['WMAPE'] < wmape_base else '模型未超越基线 ✗'})")

    # 分品类
    print("\n【按品类拆分（WMAPE / 准确率）】")
    vc = valid.copy()
    vc["_pred"] = pred
    for cat, g in vc.groupby("category", observed=True):
        w = _wmape(g["qty"].to_numpy(), g["_pred"].to_numpy())
        print(f"  {str(cat):<6}: WMAPE={w:.4f}  准确率={max(0.0, 1 - w) * 100:5.2f}%  样本={len(g)}")

    # 分城市
    print("\n【按城市拆分（WMAPE / 准确率）】")
    for city, g in vc.groupby("city", observed=True):
        w = _wmape(g["qty"].to_numpy(), g["_pred"].to_numpy())
        print(f"  {str(city):<6}: WMAPE={w:.4f}  准确率={max(0.0, 1 - w) * 100:5.2f}%  样本={len(g)}")

    print("\n" + "=" * 60)
    print("提示: WMAPE 越低越好; 准确率 = 1 - WMAPE。零售间歇性需求下 WMAPE 偏高属正常,")
    print("      关键看模型是否稳定优于基线。")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="查看模型预测准确率（只读工具，可随时删除）")
    parser.add_argument("--retrain", action="store_true", help="评估前先重新训练模型")
    args = parser.parse_args()
    main(retrain=args.retrain)
