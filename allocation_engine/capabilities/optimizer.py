"""Optimizer 能力接口：求解门店间调拨方案。

为什么存在：调拨求解器（MILP/启发式/近似）可替换。调用方只依赖
「给我一个 AllocationPlan」，不关心内部是 PuLP/CBC 还是别的求解器。

MilpOptimizer 包装现有 optimize.allocate.optimize_allocation，目标函数与约束
完全不变（spec 9.2）；成本标量从注入的 CostModel 取，为将来按 SKU/路线
变成本预留了入口（当前 ConstantCostModel 返回常数，行为与重构前一致）。
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from allocation_engine.capabilities.cost_model import CostModel
from allocation_engine.domain.models import AllocationPlan


@runtime_checkable
class Optimizer(Protocol):
    """调拨优化能力接口。"""

    def optimize(
        self,
        demand: dict,
        inventory: dict,
        stores: dict,
        skus: dict,
        cost_model: CostModel,
    ) -> AllocationPlan:
        """给定需求/库存/主数据与成本模型，返回类型化的调拨方案。"""
        ...


class MilpOptimizer:
    """PuLP/CBC 混合整数规划求解器（包装既有 MILP，算法不变）。"""

    def optimize(self, demand, inventory, stores, skus, cost_model) -> AllocationPlan:
        from optimize.allocate import optimize_allocation

        # 当前 MILP 用标量成本；从 CostModel 取全局常数，保持行为不变。
        params = {
            "transfer_cost": cost_model.transfer_cost(),
            "holding_cost": cost_model.holding_cost(),
        }
        return optimize_allocation(
            demand=demand,
            inventory=inventory,
            stores=stores,
            skus=skus,
            params=params,
        )
