"""DataRepository 的 SQL 适配器：MySQL 与 SQLite 两套实现 + 自动兜底工厂。

设计要点：
- 两个后端 99% 的读取逻辑相同，差异仅在「最近 N 天」的日期 SQL 方言，
  因此用 SqlDataRepository 收敛公共逻辑，子类只覆写日期谓词。
- create_repository() 复用 db.init_db.get_engine() 的「重试 + MySQL→SQLite
  自动兜底」逻辑，再按引擎方言挑选对应子类，保留原有兜底行为不变。
- 这是允许直接 import 数据库引擎的适配器层；核心代码不再直连 DB。
"""
from __future__ import annotations

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

from db.init_db import get_engine


class SqlDataRepository:
    """基于 SQLAlchemy 引擎的 DataRepository 实现（方言无关部分）。"""

    # 子类覆写：最近 N 天的日期过滤谓词（含 :days 占位符）。
    _RECENT_PREDICATE = "dt >= (SELECT MIN(dt) FROM sales)"

    def __init__(self, engine: Engine) -> None:
        self._engine = engine

    @property
    def backend(self) -> str:
        return self._engine.url.get_backend_name()

    def load_sales(self) -> pd.DataFrame:
        return pd.read_sql(text("SELECT * FROM sales"), self._engine, parse_dates=["dt"])

    def load_skus(self) -> pd.DataFrame:
        return pd.read_sql(text("SELECT * FROM skus"), self._engine)

    def load_stores(self) -> pd.DataFrame:
        return pd.read_sql(text("SELECT * FROM stores"), self._engine)

    def load_inventory(self) -> pd.DataFrame:
        return pd.read_sql(text("SELECT * FROM inventory"), self._engine)

    def query_recent_sales(
        self,
        sku_id: int | None = None,
        store_id: int | None = None,
        days: int = 30,
    ) -> pd.DataFrame:
        where = [self._RECENT_PREDICATE]
        params: dict = {"days": int(days)}
        if sku_id is not None:
            where.append("sku_id = :sku_id")
            params["sku_id"] = int(sku_id)
        if store_id is not None:
            where.append("store_id = :store_id")
            params["store_id"] = int(store_id)
        sql = (
            "SELECT dt, store_id, sku_id, qty, price, on_promo "
            f"FROM sales WHERE {' AND '.join(where)}"
        )
        return pd.read_sql(text(sql), self._engine, params=params)

    def store_map(self) -> dict[int, dict]:
        df = self.load_stores()
        return {
            int(r.store_id): {"capacity": int(r.capacity), "city": r.city, "name": r.store_name}
            for r in df.itertuples()
        }

    def sku_map(self) -> dict[int, dict]:
        df = self.load_skus()
        return {
            int(r.sku_id): {
                "margin": float(r.list_price) - float(r.buyout_cost),
                "category": r.category,
                "name": r.sku_name,
            }
            for r in df.itertuples()
        }

    def inventory_map(self) -> dict[tuple[int, int], int]:
        df = self.load_inventory()
        return {(int(r.store_id), int(r.sku_id)): int(r.on_hand) for r in df.itertuples()}


class MySQLRepository(SqlDataRepository):
    """MySQL 适配器：用 DATE_SUB 计算最近 N 天。"""

    _RECENT_PREDICATE = "dt >= (SELECT DATE_SUB(MAX(dt), INTERVAL :days DAY) FROM sales)"


class SQLiteRepository(SqlDataRepository):
    """SQLite 适配器：用 date(MAX(dt), '-N day') 计算最近 N 天。"""

    _RECENT_PREDICATE = "dt >= (SELECT date(MAX(dt), '-' || :days || ' day') FROM sales)"


def create_repository(engine: Engine | None = None) -> SqlDataRepository:
    """装配数据仓储。

    默认通过 get_engine() 取得引擎（含重试与 MySQL→SQLite 自动兜底），再按
    实际方言返回对应适配器。允许显式传入 engine 以便测试或宿主系统注入。
    """
    engine = engine or get_engine()
    if engine.url.get_backend_name() == "sqlite":
        return SQLiteRepository(engine)
    return MySQLRepository(engine)
