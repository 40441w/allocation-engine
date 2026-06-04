"""Pure-function tools the agent can call.

Each function returns a JSON-serialisable dict so the LLM tool-calling
loop can round-trip results without custom encoders. Filtering arguments
are optional — when omitted the tools return aggregate views.
"""
from __future__ import annotations

from functools import partial

import pandas as pd

from allocation_engine.adapters.repository_sql import create_repository
from allocation_engine.capabilities import (
    default_clearance_policy,
    default_cost_model,
    default_forecaster,
    default_optimizer,
)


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

    repo = create_repository()
    df = repo.query_recent_sales(sku_id=sku_id, store_id=store_id, days=int(days))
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
    forecaster=None,
) -> dict:
    """Return per-day predictions, optionally filtered."""
    sku_id = _to_int_or_none(sku_id)
    store_id = _to_int_or_none(store_id)
    forecaster = forecaster or default_forecaster()
    preds = forecaster.predict_all(horizon=int(horizon)).to_frame()

    if city or category:
        repo = create_repository()
        stores = repo.load_stores()[["store_id", "city"]]
        skus = repo.load_skus()[["sku_id", "category"]]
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
    """从仓储取优化所需主数据与库存（形状与优化器输入契约一致）。"""
    repo = create_repository()
    return repo.store_map(), repo.sku_map(), repo.inventory_map()


def recommend_transfer(forecaster=None, optimizer=None, cost_model=None) -> dict:
    """Full pipeline: predict demand, run MILP, return transfer plan.

    四个能力（预测/优化/成本）通过参数注入，缺省走默认装配；改装配即可换实现，
    本函数（调用方）无需改动。
    """
    forecaster = forecaster or default_forecaster()
    optimizer = optimizer or default_optimizer()
    cost_model = cost_model or default_cost_model()

    demand = forecaster.predict_all().aggregate_demand()
    stores, skus, inventory = _load_optimization_inputs()
    plan = optimizer.optimize(demand, inventory, stores, skus, cost_model)

    # 用主数据装饰裸 ID -> 人类可读名称，再序列化为 dict 供 LLM round-trip。
    for tr in plan.transfers:
        tr.from_store_name = stores[tr.from_store]["name"]
        tr.to_store_name = stores[tr.to_store]["name"]
        tr.sku_name = skus[tr.sku_id]["name"]
    return plan.to_dict()


def recommend_clearance(threshold: float | None = None, forecaster=None, clearance_policy=None) -> dict:
    """Flag (store, sku) pairs predicted to sell less than `threshold` of stock."""
    forecaster = forecaster or default_forecaster()
    # 显式 threshold 视为单次覆盖：即便注入了清仓策略，调用方/LLM 给定阈值时也以
    # 该阈值临时构造策略（与重构前单实现时的行为一致）；未给阈值才用注入的策略。
    if threshold is not None:
        policy = default_clearance_policy(threshold)
    else:
        policy = clearance_policy or default_clearance_policy(None)

    demand = forecaster.predict_all().aggregate_demand()
    stores, skus, inventory = _load_optimization_inputs()
    rows = policy.recommend(demand, inventory)
    for r in rows:
        r.store_name = stores[r.store_id]["name"]
        r.sku_name = skus[r.sku_id]["name"]
        r.category = skus[r.sku_id]["category"]
    return {"clearance": [r.to_dict() for r in rows], "threshold": policy.threshold, "count": len(rows)}


TOOL_REGISTRY = {
    "query_sales": query_sales,
    "forecast_demand": forecast_demand,
    "recommend_transfer": recommend_transfer,
    "recommend_clearance": recommend_clearance,
}


def build_tool_registry(
    *,
    forecaster=None,
    optimizer=None,
    cost_model=None,
    clearance_policy=None,
) -> dict:
    """把四个能力预绑定到工具函数，返回一份「装配好」的工具表。

    门面在构造时调用一次，之后 Agent 只认这张表、不再触碰全局默认装配——这是
    「改装配即切实现、调用方零改动」落到 Agent 层的具体做法。任一能力传 None 时
    回退到默认装配，因此不传参 == 现有行为（query_sales 不依赖能力，原样放入）。
    """
    return {
        "query_sales": query_sales,
        "forecast_demand": partial(forecast_demand, forecaster=forecaster),
        "recommend_transfer": partial(
            recommend_transfer,
            forecaster=forecaster,
            optimizer=optimizer,
            cost_model=cost_model,
        ),
        "recommend_clearance": partial(
            recommend_clearance,
            forecaster=forecaster,
            clearance_policy=clearance_policy,
        ),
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
