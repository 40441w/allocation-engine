"""领域模型层：各能力层之间的共同语言。

这里只放「数据形状 + 轻量校验 + 序列化」，不含任何业务算法或 IO。
所有跨层契约（预测结果、调拨方案、清仓项等）都以这里的类型化对象传递，
取代此前松散的 dict，从而获得编辑器补全、类型检查与边界校验。
"""
from __future__ import annotations

from allocation_engine.domain.models import (
    AgentResponse,
    AllocationPlan,
    AllocationSummary,
    ChartSpec,
    ClearanceItem,
    DemandMap,
    Forecast,
    ForecastPoint,
    SalesRecord,
    SkuRef,
    StoreRef,
    Transfer,
)

__all__ = [
    "AgentResponse",
    "AllocationPlan",
    "AllocationSummary",
    "ChartSpec",
    "ClearanceItem",
    "DemandMap",
    "Forecast",
    "ForecastPoint",
    "SalesRecord",
    "SkuRef",
    "StoreRef",
    "Transfer",
]
