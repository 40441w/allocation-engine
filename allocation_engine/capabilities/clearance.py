"""ClearancePolicy 能力接口：识别滞销、给出清仓建议。

为什么存在：清仓策略可替换（阈值规则 / 阶梯降价 / 基于利润的策略等）。
清仓刻意不并入 MILP（ADR-003），保持为独立能力，便于单独演进。

ThresholdPolicy 包装现有 flag_clearance 的售罄率阈值规则，行为不变。
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from allocation_engine.domain.models import ClearanceItem, DemandMap


@runtime_checkable
class ClearancePolicy(Protocol):
    """清仓策略能力接口。"""

    @property
    def threshold(self) -> float:
        """当前生效的判定阈值（供 UI/文字展示）。"""
        ...

    def recommend(self, demand: DemandMap, inventory: dict) -> list[ClearanceItem]:
        """给定预测期需求与在手库存，返回建议清仓的 ClearanceItem 列表。"""
        ...


class ThresholdPolicy:
    """售罄率阈值规则：售罄率（预测期需求/在手库存）低于阈值即建议清仓。"""

    def __init__(self, threshold: float) -> None:
        self._threshold = float(threshold)

    @property
    def threshold(self) -> float:
        return self._threshold

    def recommend(self, demand, inventory) -> list[ClearanceItem]:
        from optimize.allocate import flag_clearance

        return flag_clearance(demand, inventory, self._threshold)
