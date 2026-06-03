"""DataRepository 端口：核心读取业务数据的唯一入口。

为什么存在：把「数据从哪来、用什么方言查」这件事收敛到一个接口背后，使
预测/优化/Agent 等核心代码不再直接依赖 SQLAlchemy 引擎或具体 SQL 方言。
将来宿主系统只需提供一个实现了本协议的对象（比如读它自己的数仓），即可
零改动地替换掉内置的 MySQL/SQLite 适配器。

传输格式约定：批量表数据（sales/skus/stores/inventory）以 pandas DataFrame
返回——因为下游预测特征工程本身就是列式运算，转成对象再转回会徒增开销与风险；
而「按 ID 取主数据/库存」这类查找则以 dict 映射返回，便于优化器与装饰逻辑使用。
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

import pandas as pd


@runtime_checkable
class DataRepository(Protocol):
    """业务数据读取接口。所有方法均为只读查询。"""

    @property
    def backend(self) -> str:
        """底层后端名称（如 'mysql' / 'sqlite'），仅用于诊断与方言分支。"""
        ...

    def load_sales(self) -> pd.DataFrame:
        """全量销售明细，列：dt(已解析为日期), store_id, sku_id, qty, price, on_promo。"""
        ...

    def load_skus(self) -> pd.DataFrame:
        """SKU 主数据，列：sku_id, sku_name, category, buyout_cost, list_price。"""
        ...

    def load_stores(self) -> pd.DataFrame:
        """门店主数据，列：store_id, store_name, city, capacity。"""
        ...

    def load_inventory(self) -> pd.DataFrame:
        """在手库存，列：store_id, sku_id, on_hand。"""
        ...

    def query_recent_sales(
        self,
        sku_id: int | None = None,
        store_id: int | None = None,
        days: int = 30,
    ) -> pd.DataFrame:
        """最近 N 天销售明细，可按 SKU/门店过滤。

        「最近 N 天」基于表内 MAX(dt) 回溯，日期 SQL 因方言而异，由适配器内部处理。
        """
        ...

    def store_map(self) -> dict[int, dict]:
        """{store_id: {"capacity", "city", "name"}}，供 MILP 容量约束与名称装饰使用。"""
        ...

    def sku_map(self) -> dict[int, dict]:
        """{sku_id: {"margin", "category", "name"}}，margin=list_price-buyout_cost。"""
        ...

    def inventory_map(self) -> dict[tuple[int, int], int]:
        """{(store_id, sku_id): on_hand}，供优化器与清仓策略使用。"""
        ...
