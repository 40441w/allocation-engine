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
from migrations import apply_all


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
    # 同时丢弃 schema_migrations，使全量重建后迁移能从头重跑（重建语义保持幂等）。
    tables = ["sales", "inventory", "skus", "stores", "schema_migrations"]
    with engine.begin() as conn:
        if not is_sqlite:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 0"))
        for t in tables:
            conn.execute(text(f"DROP TABLE IF EXISTS {t}"))
        if not is_sqlite:
            conn.execute(text("SET FOREIGN_KEY_CHECKS = 1"))


def _create_schema(engine: Engine, is_sqlite: bool) -> None:
    # 建表 DDL 的唯一事实来源是 migrations/ 下的编号迁移脚本（数据 schema 版本线）。
    applied = apply_all(engine, is_sqlite)
    print(f"[init_db] migrations applied: {applied or '(none new)'}")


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
