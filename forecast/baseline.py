"""Seasonal-naive baseline forecaster.

For each (store, sku, date) in the requested horizon, predict the qty that
appeared one week earlier. Acts as the sanity floor the LightGBM model
must beat (ADR-001).
"""
from __future__ import annotations

import pandas as pd


def seasonal_naive(df_sales: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """Forecast next `horizon` days as qty from 7 days prior.

    Args:
        df_sales: rows with columns [dt, store_id, sku_id, qty]
        horizon: number of future days to predict starting day after max(dt)
    Returns:
        DataFrame with columns [store_id, sku_id, date, pred_qty]
    """
    df = df_sales[["dt", "store_id", "sku_id", "qty"]].copy()
    df["dt"] = pd.to_datetime(df["dt"])
    last_date = df["dt"].max()
    future_dates = pd.date_range(last_date + pd.Timedelta(days=1), periods=horizon, freq="D")

    pivot = df.set_index(["dt", "store_id", "sku_id"])["qty"]

    rows = []
    for future_dt in future_dates:
        lookup_dt = future_dt - pd.Timedelta(days=7)
        try:
            slice_ = pivot.xs(lookup_dt, level="dt")
        except KeyError:
            slice_ = pd.Series(dtype=float)
        for (store_id, sku_id), qty in slice_.items():
            rows.append(
                {
                    "store_id": int(store_id),
                    "sku_id": int(sku_id),
                    "date": future_dt.date(),
                    "pred_qty": float(qty),
                }
            )

    out = pd.DataFrame(rows, columns=["store_id", "sku_id", "date", "pred_qty"])
    return out


def seasonal_naive_on_validation(df_sales: pd.DataFrame, valid_dates: pd.DatetimeIndex) -> pd.DataFrame:
    """Predict each date in `valid_dates` using qty from 7 days prior.

    Used to compute baseline WMAPE on the validation split.
    """
    df = df_sales[["dt", "store_id", "sku_id", "qty"]].copy()
    df["dt"] = pd.to_datetime(df["dt"])
    pivot = df.set_index(["dt", "store_id", "sku_id"])["qty"]

    rows = []
    for dt in valid_dates:
        lookup_dt = dt - pd.Timedelta(days=7)
        try:
            slice_ = pivot.xs(lookup_dt, level="dt")
        except KeyError:
            continue
        for (store_id, sku_id), qty in slice_.items():
            rows.append(
                {
                    "store_id": int(store_id),
                    "sku_id": int(sku_id),
                    "date": dt.date(),
                    "pred_qty": float(qty),
                }
            )
    return pd.DataFrame(rows, columns=["store_id", "sku_id", "date", "pred_qty"])
