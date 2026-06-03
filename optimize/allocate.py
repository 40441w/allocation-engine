"""Inter-store transshipment MILP plus a clearance rule.

The MILP follows spec section 9.2 exactly: maximise expected gross margin
minus transfer and holding costs, subject to per-store capacity and
no-overshipping constraints. CBC ships with PuLP so no extra solver is
required.
"""
from __future__ import annotations

import pulp

from allocation_engine.domain.models import (
    AllocationPlan,
    AllocationSummary,
    ClearanceItem,
    Transfer,
)


def optimize_allocation(
    demand: dict,
    inventory: dict,
    stores: dict,
    skus: dict,
    params: dict,
) -> AllocationPlan:
    """求解门店间调拨 MILP，返回类型化的 AllocationPlan（取代旧的裸 dict）。

    目标与约束与重构前完全一致（spec 9.2）：最大化预期毛利减调拨成本减持有成本，
    受每店容量与不超发约束。返回对象的 ``to_dict()`` 与旧契约逐字段一致，
    因此 LLM 工具链与 UI 无需改动。
    """
    store_ids = sorted(stores.keys())
    sku_ids = sorted(skus.keys())

    t = float(params.get("transfer_cost", 2.0))
    h = float(params.get("holding_cost", 1.0))

    prob = pulp.LpProblem("inventory_transshipment", pulp.LpMaximize)

    x = {
        (i, j, k): pulp.LpVariable(f"x_{i}_{j}_{k}", lowBound=0, cat="Integer")
        for i in store_ids for j in store_ids for k in sku_ids if i != j
    }
    sold = {
        (j, k): pulp.LpVariable(f"sold_{j}_{k}", lowBound=0, cat="Continuous")
        for j in store_ids for k in sku_ids
    }
    iprime = {
        (j, k): pulp.LpVariable(f"iprime_{j}_{k}", lowBound=0, cat="Continuous")
        for j in store_ids for k in sku_ids
    }
    leftover = {
        (j, k): pulp.LpVariable(f"left_{j}_{k}", lowBound=0, cat="Continuous")
        for j in store_ids for k in sku_ids
    }

    margin = {k: float(skus[k]["margin"]) for k in sku_ids}
    cap = {j: float(stores[j]["capacity"]) for j in store_ids}
    inv = {(j, k): float(inventory.get((j, k), 0)) for j in store_ids for k in sku_ids}
    d = {(j, k): float(demand.get((j, k), 0.0)) for j in store_ids for k in sku_ids}

    prob += (
        pulp.lpSum(margin[k] * sold[(j, k)] for j in store_ids for k in sku_ids)
        - pulp.lpSum(t * x[(i, j, k)] for (i, j, k) in x)
        - pulp.lpSum(h * leftover[(j, k)] for j in store_ids for k in sku_ids)
    )

    for j in store_ids:
        for k in sku_ids:
            inflow = pulp.lpSum(x[(i, j, k)] for i in store_ids if i != j)
            outflow = pulp.lpSum(x[(j, l, k)] for l in store_ids if l != j)
            prob += iprime[(j, k)] == inv[(j, k)] + inflow - outflow, f"inv_{j}_{k}"
            prob += outflow <= inv[(j, k)], f"out_lim_{j}_{k}"
            prob += sold[(j, k)] <= d[(j, k)], f"sold_dem_{j}_{k}"
            prob += sold[(j, k)] <= iprime[(j, k)], f"sold_stk_{j}_{k}"
            prob += leftover[(j, k)] == iprime[(j, k)] - sold[(j, k)], f"left_{j}_{k}"

    for j in store_ids:
        prob += pulp.lpSum(iprime[(j, k)] for k in sku_ids) <= cap[j], f"cap_{j}"

    solver = pulp.PULP_CBC_CMD(msg=False, timeLimit=60)
    prob.solve(solver)
    status = pulp.LpStatus[prob.status]

    transfers: list[Transfer] = []
    if status == "Optimal":
        for (i, j, k), var in x.items():
            qty = var.value() or 0.0
            qty_int = int(round(qty))
            if qty_int > 0:
                transfers.append(
                    Transfer(from_store=int(i), to_store=int(j), sku_id=int(k), qty=qty_int)
                )

    objective = float(pulp.value(prob.objective)) if prob.objective is not None else 0.0
    stores_involved = len({m.from_store for m in transfers} | {m.to_store for m in transfers})

    return AllocationPlan(
        status=status,
        objective_profit=round(objective, 2),
        transfers=transfers,
        summary=AllocationSummary(
            total_moved=int(sum(m.qty for m in transfers)),
            stores_involved=int(stores_involved),
            num_transfers=len(transfers),
        ),
    )


def flag_clearance(demand: dict, inventory: dict, threshold: float) -> list[ClearanceItem]:
    """标记售罄率低于阈值的 (门店, SKU)，返回类型化的 ClearanceItem 列表。

    售罄率 = 预测期需求 / 在手库存（业务含义：库存在预测期内能卖掉的比例）。
    清仓刻意不并入 MILP（ADR-003），保持为独立的阈值规则。
    """
    rows: list[ClearanceItem] = []
    for (store_id, sku_id), on_hand in inventory.items():
        if on_hand <= 0:
            continue
        pred = float(demand.get((store_id, sku_id), 0.0))
        sell_through = pred / float(on_hand)
        if sell_through < threshold:
            rows.append(
                ClearanceItem(
                    store_id=int(store_id),
                    sku_id=int(sku_id),
                    sell_through=round(sell_through, 4),
                    on_hand=int(on_hand),
                    predicted_demand=round(pred, 2),
                    reason="low_sell_through",
                )
            )
    rows.sort(key=lambda r: r.sell_through)
    return rows
