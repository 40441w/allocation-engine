"""Database bootstrap: drop & recreate schema, then bulk-load synthetic data.

Idempotent. Retries connection because docker-compose health may lag a few
seconds even after the container reports healthy.
"""
from __future__ import annotations

import time

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

import config
from data.generate_data import generate


_DDL_MYSQL = [
    """
    CREATE TABLE stores (
        store_id   INT PRIMARY KEY,
        store_name VARCHAR(50) NOT NULL,
        city       VARCHAR(20) NOT NULL,
        capacity   INT NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE skus (
        sku_id      INT PRIMARY KEY,
        sku_name    VARCHAR(50) NOT NULL,
        category    VARCHAR(20) NOT NULL,
        buyout_cost DECIMAL(10,2) NOT NULL,
        list_price  DECIMAL(10,2) NOT NULL
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE sales (
        dt        DATE NOT NULL,
        store_id  INT NOT NULL,
        sku_id    INT NOT NULL,
        qty       INT NOT NULL,
        price     DECIMAL(10,2) NOT NULL,
        on_promo  TINYINT NOT NULL,
        PRIMARY KEY (dt, store_id, sku_id),
        INDEX idx_store_sku (store_id, sku_id),
        INDEX idx_dt (dt)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
    """
    CREATE TABLE inventory (
        store_id INT NOT NULL,
        sku_id   INT NOT NULL,
        on_hand  INT NOT NULL,
        PRIMARY KEY (store_id, sku_id)
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """,
]

_DDL_SQLITE = [
    "CREATE TABLE stores (store_id INTEGER PRIMARY KEY, store_name TEXT NOT NULL, city TEXT NOT NULL, capacity INTEGER NOT NULL)",
    "CREATE TABLE skus (sku_id INTEGER PRIMARY KEY, sku_name TEXT NOT NULL, category TEXT NOT NULL, buyout_cost REAL NOT NULL, list_price REAL NOT NULL)",
    "CREATE TABLE sales (dt DATE NOT NULL, store_id INTEGER NOT NULL, sku_id INTEGER NOT NULL, qty INTEGER NOT NULL, price REAL NOT NULL, on_promo INTEGER NOT NULL, PRIMARY KEY (dt, store_id, sku_id))",
    "CREATE INDEX idx_store_sku ON sales(store_id, sku_id)",
    "CREATE INDEX idx_dt ON sales(dt)",
    "CREATE TABLE inventory (store_id INTEGER NOT NULL, sku_id INTEGER NOT NULL, on_hand INTEGER NOT NULL, PRIMARY KEY (store_id, sku_id))",
]


def _connect_with_retry(url: str, retries: int = 30, delay: float = 2.0) -> Engine:
    last: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            engine = create_engine(url, pool_pre_ping=True)
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return engine
        except OperationalError as e:
            last = e
            print(f"[init_db] connection attempt {attempt}/{retries} failed: {e.__class__.__name__}")
            time.sleep(delay)
    raise RuntimeError(f"Could not connect to {url} after {retries} attempts") from last


def _drop_all(engine: Engine, is_sqlite: bool) -> None:
    tables = ["sales", "inventory", "skus", "stores"]
    with engine.begin() as conn:
        if not is_sqlite:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for t in tables:
            conn.execute(text(f"DROP TABLE IF EXISTS {t}"))
        if not is_sqlite:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))


def _create_schema(engine: Engine, is_sqlite: bool) -> None:
    ddl = _DDL_SQLITE if is_sqlite else _DDL_MYSQL
    with engine.begin() as conn:
        for stmt in ddl:
            conn.execute(text(stmt))


def _bulk_load(engine: Engine, frames: dict[str, pd.DataFrame]) -> None:
    order = ["stores", "skus", "sales", "inventory"]
    for name in order:
        df = frames[name].copy()
        if name == "sales":
            df["dt"] = pd.to_datetime(df["dt"]).dt.date
        df.to_sql(name, engine, if_exists="append", index=False, chunksize=10_000)


def init_db(cfg=config) -> None:
    """Build schema and load synthetic data. Falls back to SQLite if MySQL refuses."""
    try:
        engine = _connect_with_retry(cfg.DB_URL)
        is_sqlite = engine.url.get_backend_name() == "sqlite"
    except RuntimeError:
        print(f"[init_db] falling back to SQLite: {cfg.DB_URL_FALLBACK}")
        engine = create_engine(cfg.DB_URL_FALLBACK)
        is_sqlite = True

    _drop_all(engine, is_sqlite)
    _create_schema(engine, is_sqlite)

    frames = generate(cfg)
    _bulk_load(engine, frames)

    with engine.connect() as conn:
        for t in ("stores", "skus", "sales", "inventory"):
            n = conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar_one()
            print(f"[init_db] {t}: {n} rows")


def get_engine(cfg=config) -> Engine:
    """Helper used by downstream modules."""
    try:
        return _connect_with_retry(cfg.DB_URL, retries=3, delay=1.0)
    except RuntimeError:
        return create_engine(cfg.DB_URL_FALLBACK)


if __name__ == "__main__":
    init_db()
