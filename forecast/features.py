"""Feature engineering for daily sales forecasting.

All lag/rolling features are computed **after** a groupby(store_id, sku_id)
shift so the model never sees future qty for the row being predicted.
The launch-day baseline is the earliest sale date per sku (used to derive
days_since_launch).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import config


def _launch_dates(df_sales: pd.DataFrame) -> pd.DataFrame:
    return (
        df_sales[df_sales["qty"] > 0]
        .groupby("sku_id")["dt"]
        .min()
        .rename("launch_dt")
        .reset_index()
    )


def build_features(
    df_sales: pd.DataFrame,
    df_skus: pd.DataFrame,
    df_stores: pd.DataFrame,
) -> pd.DataFrame:
    """Return feature matrix joined with label `qty`, ready for LightGBM."""
    df = df_sales.copy()
    df["dt"] = pd.to_datetime(df["dt"])
    df = df.sort_values(["store_id", "sku_id", "dt"]).reset_index(drop=True)

    grp = df.groupby(["store_id", "sku_id"], sort=False)["qty"]

    for lag in config.LAGS:
        df[f"lag_{lag}"] = grp.shift(lag)

    for w in config.ROLL_WINDOWS:
        shifted = grp.shift(1)
        df[f"roll_mean_{w}"] = shifted.groupby([df["store_id"], df["sku_id"]]).transform(
            lambda s: s.rolling(window=w, min_periods=1).mean()
        )
        df[f"roll_std_{w}"] = shifted.groupby([df["store_id"], df["sku_id"]]).transform(
            lambda s: s.rolling(window=w, min_periods=1).std()
        )

    df = df.merge(df_skus[["sku_id", "category", "list_price"]], on="sku_id", how="left")
    df = df.merge(df_stores[["store_id", "city"]], on="store_id", how="left")

    df["discount_rate"] = (df["list_price"] - df["price"]) / df["list_price"]
    df["discount_rate"] = df["discount_rate"].clip(lower=0.0, upper=1.0)

    df["month"] = df["dt"].dt.month.astype(int)
    df["dayofweek"] = df["dt"].dt.dayofweek.astype(int)
    df["is_weekend"] = (df["dayofweek"] >= 5).astype(int)

    launches = _launch_dates(df_sales)
    launches["launch_dt"] = pd.to_datetime(launches["launch_dt"])
    df = df.merge(launches, on="sku_id", how="left")
    df["days_since_launch"] = (df["dt"] - df["launch_dt"]).dt.days.fillna(0).astype(int)
    df = df.drop(columns=["launch_dt"])

    df["category"] = df["category"].astype("category")
    df["city"] = df["city"].astype("category")

    feature_cols = (
        [f"lag_{l}" for l in config.LAGS]
        + [f"roll_mean_{w}" for w in config.ROLL_WINDOWS]
        + [f"roll_std_{w}" for w in config.ROLL_WINDOWS]
        + ["price", "discount_rate", "on_promo",
           "month", "dayofweek", "is_weekend", "days_since_launch",
           "category", "city"]
    )

    df.attrs["feature_cols"] = feature_cols
    df.attrs["categorical_cols"] = ["category", "city"]
    return df


def feature_columns() -> list[str]:
    return (
        [f"lag_{l}" for l in config.LAGS]
        + [f"roll_mean_{w}" for w in config.ROLL_WINDOWS]
        + [f"roll_std_{w}" for w in config.ROLL_WINDOWS]
        + ["price", "discount_rate", "on_promo",
           "month", "dayofweek", "is_weekend", "days_since_launch",
           "category", "city"]
    )


def categorical_columns() -> list[str]:
    return ["category", "city"]
