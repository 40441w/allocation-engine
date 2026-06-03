"""Synthetic data generator for the inventory-transfer demo.

Produces four dataframes whose column names and types match the DDL in
spec section 7.1, so a real-data drop-in replacement requires zero code
changes downstream.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

import config


_STORE_FACTOR = {
    "北京": 1.30,
    "上海": 1.25,
    "成都": 1.05,
    "天津": 0.95,
    "武汉": 0.90,
}

# month (1..12) -> multiplier; engineered so 外套 peaks in winter, 上衣 in summer
_SEASONAL = {
    "外套": np.array([1.6, 1.5, 1.1, 0.7, 0.5, 0.4, 0.4, 0.5, 0.8, 1.1, 1.4, 1.7]),
    "上衣": np.array([0.6, 0.6, 0.9, 1.1, 1.3, 1.5, 1.6, 1.5, 1.2, 1.0, 0.8, 0.6]),
    "裤装": np.array([1.0, 1.0, 1.1, 1.1, 1.0, 0.9, 0.9, 1.0, 1.1, 1.2, 1.1, 1.0]),
    "鞋":   np.array([0.9, 0.9, 1.1, 1.2, 1.2, 1.0, 0.9, 1.0, 1.2, 1.3, 1.1, 0.9]),
    "配件": np.array([1.1, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 1.1, 1.2]),
}


def _store_capacity(rng: np.random.Generator) -> int:
    return int(rng.integers(8000, 15000))


def _lifecycle(days_since_launch: np.ndarray, peak_day: int = 90) -> np.ndarray:
    """Triangle: linear ramp to peak then slow decay."""
    out = np.where(
        days_since_launch < peak_day,
        days_since_launch / peak_day,
        np.maximum(0.2, 1.0 - (days_since_launch - peak_day) / 365.0),
    )
    return out


def _build_stores(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for i, city in enumerate(config.CITIES, start=1):
        rows.append(
            {
                "store_id": i,
                "store_name": f"{city}店",
                "city": city,
                "capacity": _store_capacity(rng),
            }
        )
    return pd.DataFrame(rows)


def _build_skus(rng: np.random.Generator) -> pd.DataFrame:
    rows = []
    for sku_id in range(1, config.N_SKUS + 1):
        category = config.CATEGORIES[sku_id % len(config.CATEGORIES)]
        list_price = float(rng.integers(80, 600))
        buyout_cost = round(list_price * float(rng.uniform(0.25, 0.55)), 2)
        rows.append(
            {
                "sku_id": sku_id,
                "sku_name": f"{category}-{sku_id:03d}",
                "category": category,
                "buyout_cost": buyout_cost,
                "list_price": list_price,
            }
        )
    return pd.DataFrame(rows)


def _build_sales(
    stores: pd.DataFrame, skus: pd.DataFrame, rng: np.random.Generator
) -> pd.DataFrame:
    dates = pd.date_range(config.START_DATE, config.END_DATE, freq="D")
    n_days = len(dates)
    months = dates.month.to_numpy()

    sku_launch_offset = rng.integers(0, 90, size=len(skus))
    # Daily demand baseline tuned so a typical (store, SKU) sells ~3-15 units/day,
    # giving meaningful weekly forecast (~20-100) and visible MILP transfers.
    sku_base_demand = rng.uniform(3.0, 12.0, size=len(skus))

    frames = []
    for s_idx, store in stores.iterrows():
        store_mult = _STORE_FACTOR[store["city"]]
        for k_idx, sku in skus.iterrows():
            launch_offset = int(sku_launch_offset[k_idx])
            base_demand = float(sku_base_demand[k_idx])
            seasonal = _SEASONAL[sku["category"]][months - 1]
            days_since_launch = np.arange(n_days) - launch_offset
            valid_mask = days_since_launch >= 0
            life = _lifecycle(np.maximum(days_since_launch, 0))

            on_promo = (rng.random(n_days) < 0.15).astype(np.int8)
            promo_discount = rng.uniform(0.3, 0.55, size=n_days)
            regular_discount = rng.uniform(0.0, 0.15, size=n_days)
            discount_rate = np.where(on_promo == 1, promo_discount, regular_discount)
            price = np.round(float(sku["list_price"]) * (1.0 - discount_rate), 2)

            lam = (
                base_demand
                * store_mult
                * seasonal
                * life
                * (1.0 + discount_rate)
                * np.where(on_promo == 1, 1.3, 1.0)
            )
            lam = np.maximum(lam, 0.0)
            qty = rng.poisson(lam)
            qty[~valid_mask] = 0

            frames.append(
                pd.DataFrame(
                    {
                        "dt": dates,
                        "store_id": store["store_id"],
                        "sku_id": sku["sku_id"],
                        "qty": qty.astype(int),
                        "price": price,
                        "on_promo": on_promo.astype(int),
                    }
                )
            )

    df = pd.concat(frames, ignore_index=True)
    df = df[df["qty"] >= 0].reset_index(drop=True)
    return df


def _build_inventory(
    stores: pd.DataFrame, skus: pd.DataFrame, sales: pd.DataFrame, rng: np.random.Generator
) -> pd.DataFrame:
    """Initial on-hand designed so that each SKU is concentrated at one
    'overstocked' store and thin at others, creating clear transshipment
    opportunities for the optimizer to exploit.
    """
    recent = sales[sales["dt"] >= sales["dt"].max() - pd.Timedelta(days=30)]
    daily_avg = (
        recent.groupby(["store_id", "sku_id"])["qty"].mean().rename("daily_avg").reset_index()
    )
    daily_avg["daily_avg"] = daily_avg["daily_avg"].fillna(0.5).clip(lower=0.2)

    store_ids = stores["store_id"].tolist()
    overstock_store = {
        int(sku): int(rng.choice(store_ids)) for sku in skus["sku_id"].tolist()
    }

    rows = []
    for r in daily_avg.itertuples():
        is_overstock = overstock_store[int(r.sku_id)] == int(r.store_id)
        if is_overstock:
            # 25-40 weeks of cover at the "buyout" store
            mult = float(rng.uniform(25.0, 40.0))
        else:
            # Often under-stocked (0.3-1.2 weeks of cover) so deficits are big
            # enough that MILP transfers tens, not single units.
            mult = float(rng.uniform(0.3, 1.2))
        on_hand = int(np.ceil(r.daily_avg * 7.0 * mult))
        on_hand = max(on_hand, 5 if is_overstock else 1)
        rows.append({"store_id": int(r.store_id), "sku_id": int(r.sku_id), "on_hand": on_hand})

    inv = pd.DataFrame(rows)
    full = (
        stores[["store_id"]]
        .merge(skus[["sku_id"]], how="cross")
        .merge(inv, on=["store_id", "sku_id"], how="left")
    )
    full["on_hand"] = full["on_hand"].fillna(5).astype(int)
    return full[["store_id", "sku_id", "on_hand"]]


def generate(cfg=config) -> dict[str, pd.DataFrame]:
    """Return dict of four DataFrames: stores, skus, sales, inventory."""
    rng = np.random.default_rng(cfg.RANDOM_SEED)
    stores = _build_stores(rng)
    skus = _build_skus(rng)
    sales = _build_sales(stores, skus, rng)
    inventory = _build_inventory(stores, skus, sales, rng)
    return {"stores": stores, "skus": skus, "sales": sales, "inventory": inventory}


if __name__ == "__main__":
    out = generate()
    for name, df in out.items():
        print(f"{name}: {len(df)} rows")
        print(df.head(3))
        print()
