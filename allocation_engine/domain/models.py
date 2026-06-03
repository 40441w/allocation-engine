"""领域模型定义（dataclasses）。

设计原则：
- 字段名与含义与重构前的松散 dict 契约**完全一致**，确保下游改动最小、
  且 LLM 工具调用链路所需的 JSON 结构不变（见各类的 ``to_dict``）。
- 每个对象提供 ``to_dict`` / ``from_dict``，在模块边界做序列化与反序列化；
  Agent 工具仍返回 JSON 可序列化结构，靠这两个方法桥接对象与 dict。
- 仅做轻量校验（非负、状态非空等），不做业务规则校验——业务规则属于能力层。

为什么用 dataclass 而非 pydantic：本模块的零依赖 SQLite + 规则降级路径必须
始终可跑，标准库 dataclass 不引入新依赖，契合「不过度工程」原则。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# (store_id, sku_id) -> 预测期内累计需求量。作为优化器与清仓策略的共同输入。
DemandMap = dict[tuple[int, int], float]


@dataclass(frozen=True)
class StoreRef:
    """门店主数据引用。capacity 为门店总容量上限（件），供 MILP 容量约束使用。"""

    store_id: int
    store_name: str
    city: str
    capacity: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "store_id": self.store_id,
            "store_name": self.store_name,
            "city": self.city,
            "capacity": self.capacity,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "StoreRef":
        return cls(
            store_id=int(d["store_id"]),
            store_name=str(d["store_name"]),
            city=str(d["city"]),
            capacity=int(d["capacity"]),
        )


@dataclass(frozen=True)
class SkuRef:
    """SKU 主数据引用。margin = list_price - buyout_cost，是 MILP 目标里的单位毛利。"""

    sku_id: int
    sku_name: str
    category: str
    buyout_cost: float
    list_price: float

    @property
    def margin(self) -> float:
        # 单位售出毛利：售价减买断成本。MILP 目标函数按此最大化预期毛利。
        return float(self.list_price) - float(self.buyout_cost)

    def to_dict(self) -> dict[str, Any]:
        return {
            "sku_id": self.sku_id,
            "sku_name": self.sku_name,
            "category": self.category,
            "buyout_cost": self.buyout_cost,
            "list_price": self.list_price,
            "margin": self.margin,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SkuRef":
        return cls(
            sku_id=int(d["sku_id"]),
            sku_name=str(d["sku_name"]),
            category=str(d["category"]),
            buyout_cost=float(d["buyout_cost"]),
            list_price=float(d["list_price"]),
        )


@dataclass(frozen=True)
class SalesRecord:
    """单条日销记录，对应 sales 表一行。用于预测特征工程的原始输入。"""

    dt: str  # ISO 日期字符串 YYYY-MM-DD
    store_id: int
    sku_id: int
    qty: int
    price: float
    on_promo: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "dt": self.dt,
            "store_id": self.store_id,
            "sku_id": self.sku_id,
            "qty": self.qty,
            "price": self.price,
            "on_promo": self.on_promo,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "SalesRecord":
        return cls(
            dt=str(d["dt"]),
            store_id=int(d["store_id"]),
            sku_id=int(d["sku_id"]),
            qty=int(d["qty"]),
            price=float(d["price"]),
            on_promo=int(d["on_promo"]),
        )


@dataclass(frozen=True)
class ForecastPoint:
    """单个 (门店, SKU, 日期) 的预测点。pred_qty 为该日预测销量，恒 >= 0。"""

    store_id: int
    sku_id: int
    date: str  # ISO 日期字符串
    pred_qty: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "store_id": self.store_id,
            "sku_id": self.sku_id,
            "date": self.date,
            "pred_qty": self.pred_qty,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ForecastPoint":
        return cls(
            store_id=int(d["store_id"]),
            sku_id=int(d["sku_id"]),
            date=str(d["date"]),
            pred_qty=max(0.0, float(d["pred_qty"])),
        )


@dataclass
class Forecast:
    """一组预测点的集合（Forecaster 能力的输出）。

    既保留逐日明细（供折线图与诊断），也能聚合成 DemandMap 供优化器/清仓使用，
    取代此前 ``predict_all`` 的裸 DataFrame + ``aggregate_demand`` 的裸 dict 二元组。
    """

    points: list[ForecastPoint] = field(default_factory=list)

    def aggregate_demand(self) -> DemandMap:
        """按 (门店, SKU) 累加预测期内总需求。等价于旧 ``aggregate_demand``。"""
        out: DemandMap = {}
        for p in self.points:
            key = (int(p.store_id), int(p.sku_id))
            out[key] = out.get(key, 0.0) + float(p.pred_qty)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {"predictions": [p.to_dict() for p in self.points]}

    def to_frame(self):
        """转成 DataFrame[store_id, sku_id, date, pred_qty]，供需要列式过滤的下游使用。

        pandas 延迟导入，保持领域层在仅做对象操作时的轻量。
        """
        import pandas as pd

        return pd.DataFrame(
            [p.to_dict() for p in self.points],
            columns=["store_id", "sku_id", "date", "pred_qty"],
        )

    @classmethod
    def from_points(cls, rows: list[dict[str, Any]]) -> "Forecast":
        return cls(points=[ForecastPoint.from_dict(r) for r in rows])


@dataclass
class Transfer:
    """一笔调拨：把 sku 从 from_store 调往 to_store qty 件。

    优化器先产出裸 ID 形态（名称字段为 None），随后由编排层用主数据「装饰」出
    人类可读名称。to_dict 同时输出 ID 与名称，匹配重构前 LLM 工具的返回结构。
    """

    from_store: int
    to_store: int
    sku_id: int
    qty: int
    from_store_name: str | None = None
    to_store_name: str | None = None
    sku_name: str | None = None

    def __post_init__(self) -> None:
        if self.qty < 0:
            raise ValueError(f"调拨数量不可为负: qty={self.qty}")

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "from_store": int(self.from_store),
            "to_store": int(self.to_store),
            "sku_id": int(self.sku_id),
            "qty": int(self.qty),
        }
        # 名称字段在装饰后才有值；保持与旧契约一致，仅在已装饰时输出。
        if self.from_store_name is not None:
            d["from_store_name"] = self.from_store_name
        if self.to_store_name is not None:
            d["to_store_name"] = self.to_store_name
        if self.sku_name is not None:
            d["sku_name"] = self.sku_name
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Transfer":
        return cls(
            from_store=int(d["from_store"]),
            to_store=int(d["to_store"]),
            sku_id=int(d["sku_id"]),
            qty=int(d["qty"]),
            from_store_name=d.get("from_store_name"),
            to_store_name=d.get("to_store_name"),
            sku_name=d.get("sku_name"),
        )


@dataclass(frozen=True)
class AllocationSummary:
    """调拨方案的汇总指标，供 UI 与文字总结直接引用。"""

    total_moved: int
    stores_involved: int
    num_transfers: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_moved": int(self.total_moved),
            "stores_involved": int(self.stores_involved),
            "num_transfers": int(self.num_transfers),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AllocationSummary":
        return cls(
            total_moved=int(d["total_moved"]),
            stores_involved=int(d["stores_involved"]),
            num_transfers=int(d["num_transfers"]),
        )


@dataclass
class AllocationPlan:
    """优化器（Optimizer 能力）的输出契约。

    status 为求解状态（如 "Optimal"）；objective_profit 为目标函数值（预期毛利
    减调拨与持有成本）。to_dict 复刻重构前 ``optimize_allocation`` 的返回结构。
    """

    status: str
    objective_profit: float
    transfers: list[Transfer] = field(default_factory=list)
    summary: AllocationSummary | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "objective_profit": round(float(self.objective_profit), 2),
            "transfers": [t.to_dict() for t in self.transfers],
            "summary": (self.summary or AllocationSummary(0, 0, 0)).to_dict(),
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AllocationPlan":
        return cls(
            status=str(d["status"]),
            objective_profit=float(d["objective_profit"]),
            transfers=[Transfer.from_dict(t) for t in d.get("transfers", [])],
            summary=AllocationSummary.from_dict(d["summary"]) if d.get("summary") else None,
        )


@dataclass
class ClearanceItem:
    """清仓策略（ClearancePolicy 能力）标记的单个滞销项。

    sell_through = 预测期需求 / 在手库存；低于阈值即建议清仓。名称/品类字段在
    编排层装饰后填充。to_dict 复刻重构前 ``flag_clearance`` + 装饰后的结构。
    """

    store_id: int
    sku_id: int
    sell_through: float
    on_hand: int
    predicted_demand: float
    reason: str
    store_name: str | None = None
    sku_name: str | None = None
    category: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "store_id": int(self.store_id),
            "sku_id": int(self.sku_id),
            "sell_through": round(float(self.sell_through), 4),
            "on_hand": int(self.on_hand),
            "predicted_demand": round(float(self.predicted_demand), 2),
            "reason": self.reason,
        }
        if self.store_name is not None:
            d["store_name"] = self.store_name
        if self.sku_name is not None:
            d["sku_name"] = self.sku_name
        if self.category is not None:
            d["category"] = self.category
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ClearanceItem":
        return cls(
            store_id=int(d["store_id"]),
            sku_id=int(d["sku_id"]),
            sell_through=float(d["sell_through"]),
            on_hand=int(d["on_hand"]),
            predicted_demand=float(d["predicted_demand"]),
            reason=str(d["reason"]),
            store_name=d.get("store_name"),
            sku_name=d.get("sku_name"),
            category=d.get("category"),
        )


@dataclass
class ChartSpec:
    """UI 图表规格。type 为 'bar'|'line'；data 为 [{label, value}] 列表。

    与 app.py 的 ``_render_chart`` 约定一致；定义于此供门面/编排层统一构造，
    在 Phase 5 接入门面时全面采用。
    """

    type: str
    title: str
    data: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"type": self.type, "title": self.title, "data": self.data}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "ChartSpec":
        return cls(type=str(d["type"]), title=str(d.get("title", "")), data=list(d.get("data", [])))


@dataclass
class AgentResponse:
    """Agent / 门面对外的统一回答契约：文字 + 图表规格列表。

    复刻重构前 ``run_agent`` 的 {"text", "charts"} 返回；Phase 5 接入门面后全面采用。
    """

    text: str
    charts: list[ChartSpec] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"text": self.text, "charts": [c.to_dict() for c in self.charts]}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "AgentResponse":
        return cls(
            text=str(d.get("text", "")),
            charts=[ChartSpec.from_dict(c) for c in d.get("charts", [])],
        )
