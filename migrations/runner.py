"""极简迁移执行器：按编号顺序施加 SQL 迁移，并记录已应用版本。

为什么自带而不引第三方（WHY）：本项目只需「编号迁移 + 版本登记」这一最小能力，
Alembic 等工具的体量与心智成本对 MVP 是过度工程（见 ADR-006）。runner 故意保持
几十行：找文件 → 按方言选 → 未应用则执行 → 登记到 schema_migrations。

约定：
- 文件名形如 ``NNNN_描述.<dialect>.sql``，``<dialect>`` ∈ {mysql, sqlite}。
- 同一 NNNN 的两个方言文件表达同一逻辑变更，二选一执行（按当前后端）。
- 语句以 ';' 分隔；迁移内不写内嵌分号（注释行以 '--' 开头，执行前剔除）。
"""
from __future__ import annotations

import re
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.engine import Engine

MIGRATIONS_DIR = Path(__file__).resolve().parent

# 版本登记表：记录每个已应用迁移的编号与时间，使迁移可幂等、可追溯。
_VERSION_TABLE_DDL = (
    "CREATE TABLE IF NOT EXISTS schema_migrations ("
    "version VARCHAR(64) PRIMARY KEY, "
    "applied_at TIMESTAMP NOT NULL"
    ")"
)

_FNAME_RE = re.compile(r"^(\d{4})_.*\.(mysql|sqlite)\.sql$")


def _split_statements(sql: str) -> list[str]:
    """剔除 '--' 注释行后按 ';' 切分为非空语句列表。"""
    lines = [ln for ln in sql.splitlines() if not ln.strip().startswith("--")]
    body = "\n".join(lines)
    return [s.strip() for s in body.split(";") if s.strip()]


def _discover(dialect: str) -> list[tuple[str, Path]]:
    """返回按版本号升序排列的 (version, path) —— 仅匹配当前方言的迁移文件。"""
    found: list[tuple[str, Path]] = []
    for p in MIGRATIONS_DIR.glob(f"*.{dialect}.sql"):
        m = _FNAME_RE.match(p.name)
        if m:
            found.append((m.group(1), p))
    return sorted(found, key=lambda t: t[0])


def _applied_versions(engine: Engine) -> set[str]:
    with engine.begin() as conn:
        conn.execute(text(_VERSION_TABLE_DDL))
        rows = conn.execute(text("SELECT version FROM schema_migrations")).fetchall()
    return {r[0] for r in rows}


def apply_all(engine: Engine, is_sqlite: bool) -> list[str]:
    """按顺序施加尚未应用的迁移，返回本次新应用的版本号列表。"""
    dialect = "sqlite" if is_sqlite else "mysql"
    applied = _applied_versions(engine)
    newly: list[str] = []
    for version, path in _discover(dialect):
        if version in applied:
            continue
        statements = _split_statements(path.read_text(encoding="utf-8"))
        with engine.begin() as conn:
            for stmt in statements:
                conn.execute(text(stmt))
            conn.execute(
                text(
                    "INSERT INTO schema_migrations (version, applied_at) "
                    "VALUES (:v, CURRENT_TIMESTAMP)"
                ),
                {"v": version},
            )
        newly.append(version)
    return newly
