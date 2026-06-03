"""Pure-function tools the agent can call.

Each function returns a JSON-serialisable dict so the LLM tool-calling
loop can round-trip results without custom encoders. Filtering arguments
are optional — when omitted the tools return aggregate views.
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import text

import config
from db.init_db import get_engine
from forecast.predict import aggregate_demand, predict_all
from optimize.allocate import flag_clearance, optimize_allocation


def _to_int_or_none(v):
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def query_sales(
    sku_id: int | None = None,
    store_id: int | None = None,
    days: int = 30,
) -> dict:
    """Return recent sales filtered by sku / store."""
    sku_id = _to_int_or_none(sku_id)
    store_id = _to_int_or_none(store_id)

    engine = get_engine()
    where = ["dt >= (SELECT DATE_SUB(MAX(dt), INTERVAL :days DAY) FROM sales)"]
    params: dict = {"days": int(days)}
    if engine.url.get_backend_name() == "sqlite":
        where = ["dt >= (SELECT date(MAX(dt), '-' || :days || ' day') FROM sales)"]
    if sku_id is not None:
        where.append("sku_id = :sku_id")
        params["sku_id"] = sku_id
    if store_id is not None:
        where.append("store_id = :store_id")
        params["store_id"] = store_id

    sql = f"SELECT dt, store_id, sku_id, qty, price, on_promo FROM sales WHERE {' AND '.join(where)}"
    df = pd.read_sql(text(sql), engine, params=params)
    if df.empty:
        return {"rows": [], "summary": {"total_qty": 0, "days": days}}

    df["dt"] = pd.to_datetime(df["dt"]).dt.strftime("%Y-%m-%d")
    summary = {
        "total_qty": int(df["qty"].sum()),
        "avg_daily_qty": float(round(df["qty"].sum() / max(df["dt"].nunique(), 1), 2)),
        "days": int(df["dt"].nunique()),
        "rows_returned": int(len(df)),
    }
    return {"rows": df.head(500).to_dict(orient="records"), "summary": summary}


def forecast_demand(
    sku_id: int | None = None,
    store_id: int | None = None,
    city: str | None = None,
    category: str | None = None,
    horizon: int = 7,
) -> dict:
    """Return per-day predictions, optionally filtered."""
    sku_id = _to_int_or_none(sku_id)
    store_id = _to_int_or_none(store_id)
    preds = predict_all(horizon=int(horizon))

    if city or category:
        engine = get_engine()
        stores = pd.read_sql(text("SELECT store_id, city FROM stores"), engine)
        skus = pd.read_sql(text("SELECT sku_id, category FROM skus"), engine)
        preds = preds.merge(stores, on="store_id").merge(skus, on="sku_id")
        if city:
            preds = preds[preds["city"] == city]
        if category:
            preds = preds[preds["category"] == category]
        preds = preds.drop(columns=[c for c in ("city", "category") if c in preds.columns])

    if sku_id is not None:
        preds = preds[preds["sku_id"] == sku_id]
    if store_id is not None:
        preds = preds[preds["store_id"] == store_id]

    preds = preds.copy()
    preds["date"] = preds["date"].astype(str)
    preds["pred_qty"] = preds["pred_qty"].round(2)
    return {
        "horizon": int(horizon),
        "predictions": preds.to_dict(orient="records"),
        "summary": {
            "total_pred_qty": round(float(preds["pred_qty"].sum()), 2),
            "rows": len(preds),
        },
    }


def _load_optimization_inputs():
    engine = get_engine()
    stores_df = pd.read_sql(text("SELECT * FROM stores"), engine)
    skus_df = pd.read_sql(text("SELECT * FROM skus"), engine)
    inv_df = pd.read_sql(text("SELECT * FROM inventory"), engine)

    stores = {
        int(r.store_id): {"capacity": int(r.capacity), "city": r.city, "name": r.store_name}
        for r in stores_df.itertuples()
    }
    skus = {
        int(r.sku_id): {
            "margin": float(r.list_price) - float(r.buyout_cost),
            "category": r.category,
            "name": r.sku_name,
        }
        for r in skus_df.itertuples()
    }
    inventory = {(int(r.store_id), int(r.sku_id)): int(r.on_hand) for r in inv_df.itertuples()}
    return stores, skus, inventory


def recommend_transfer() -> dict:
    """Full pipeline: predict demand, run MILP, return transfer plan."""
    preds = predict_all()
    demand = aggregate_demand(preds)
    stores, skus, inventory = _load_optimization_inputs()

    result = optimize_allocation(
        demand=demand,
        inventory=inventory,
        stores=stores,
        skus=skus,
        params={
            "transfer_cost": config.TRANSFER_COST_PER_UNIT,
            "holding_cost": config.HOLDING_COST_PER_UNIT,
        },
    )

    # decorate transfers with human-readable names
    for tr in result["transfers"]:
        tr["from_store_name"] = stores[tr["from_store"]]["name"]
        tr["to_store_name"] = stores[tr["to_store"]]["name"]
        tr["sku_name"] = skus[tr["sku_id"]]["name"]
    return result


def recommend_clearance(threshold: float | None = None) -> dict:
    """Flag (store, sku) pairs predicted to sell less than `threshold` of stock."""
    threshold = float(threshold) if threshold is not None else config.CLEARANCE_SELLTHROUGH_THRESHOLD
    preds = predict_all()
    demand = aggregate_demand(preds)
    stores, skus, inventory = _load_optimization_inputs()
    rows = flag_clearance(demand, inventory, threshold)
    for r in rows:
        r["store_name"] = stores[r["store_id"]]["name"]
        r["sku_name"] = skus[r["sku_id"]]["name"]
        r["category"] = skus[r["sku_id"]]["category"]
    return {"clearance": rows, "threshold": threshold, "count": len(rows)}


TOOL_REGISTRY = {
    "query_sales": query_sales,
    "forecast_demand": forecast_demand,
    "recommend_transfer": recommend_transfer,
    "recommend_clearance": recommend_clearance,
}


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "query_sales",
            "description": "查询历史销售数据。可按 SKU / 门店过滤。返回最近 N 天的销售明细和聚合摘要。",
            "parameters": {
                "type": "object",
                "properties": {
                    "sku_id": {"type": "integer", "description": "SKU ID, 可选"},
                    "store_id": {"type": "integer", "description": "门店 ID, 可选"},
                    "days": {"type": "integer", "default": 30, "description": "回溯天数"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "forecast_demand",
            "description": "预测未来 N 天某门店/SKU/城市/品类的日销量。",
            "parameters": {
                "type": "object",
                "properties": {
                    "sku_id": {"type": "integer"},
                    "store_id": {"type": "integer"},
                    "city": {"type": "string", "description": "如：成都、北京、天津"},
                    "category": {"type": "string", "description": "如：外套、上衣、裤装、鞋、配件"},
                    "horizon": {"type": "integer", "default": 7},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recommend_transfer",
            "description": "给出门店间最优调拨建议（基于预测需求 + MILP 求最大化预期毛利）。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recommend_clearance",
            "description": "标记预计售罄率低的滞销 SKU，建议清仓。",
            "parameters": {
                "type": "object",
                "properties": {
                    "threshold": {
                        "type": "number",
                        "description": "售罄率阈值，默认 0.2 表示低于 20%",
                    },
                },
            },
        },
    },
]
