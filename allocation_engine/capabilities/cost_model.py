"""CostModel 能力接口：调拨成本与持有成本估计。

为什么存在：成本结构将来很可能从「全局常数」演进为「按 SKU / 按门店对（路线）
不同」的矩阵或函数。把取成本这件事放到接口背后，优化器只管调用
transfer_cost(...) / holding_cost(...)，无需知道成本是常数还是查表。

本次只实现 ConstantCostModel（包当前的两个常数）；接口已为按 SKU/路线返回
不同成本预留了参数，未来新增 MatrixCostModel 时优化器代码零改动。
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class CostModel(Protocol):
    """成本估计接口。参数均可选，便于未来按 SKU/路线细化。"""

    def transfer_cost(
        self,
        sku_id: int | None = None,
        from_store: int | None = None,
        to_store: int | None = None,
    ) -> float:
        """从 from_store 调一件 sku 到 to_store 的单位调拨成本。"""
        ...

    def holding_cost(self, sku_id: int | None = None, store_id: int | None = None) -> float:
        """某门店持有一件 sku 一个周期的单位持有成本。"""
        ...


class ConstantCostModel:
    """常数成本模型：所有 SKU/路线统一单价（当前 MVP 行为）。"""

    def __init__(self, transfer_cost_per_unit: float, holding_cost_per_unit: float) -> None:
        self._transfer = float(transfer_cost_per_unit)
        self._holding = float(holding_cost_per_unit)

    def transfer_cost(self, sku_id=None, from_store=None, to_store=None) -> float:
        return self._transfer

    def holding_cost(self, sku_id=None, store_id=None) -> float:
        return self._holding
