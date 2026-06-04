"""数据 schema 版本线：编号迁移脚本 + 极简执行器。

这是四条版本线中的「数据 schema 版本」（见 docs/ADR.md ADR-006）。每次 schema
变更新增一对 ``NNNN_*.mysql.sql`` / ``NNNN_*.sqlite.sql``，由 runner.apply_all
按序施加并登记到 schema_migrations 表。db.init_db 在重建时调用它，使「建表 DDL」
只有一处事实来源（迁移文件），避免与代码中的 DDL 漂移。
"""
from __future__ import annotations

from migrations.runner import apply_all

__all__ = ["apply_all"]
