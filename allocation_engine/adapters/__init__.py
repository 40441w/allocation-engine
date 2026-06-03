"""适配器层：端口接口的具体实现。

这里是**唯一**允许直接接触数据库引擎、文件系统等基础设施的地方。核心代码
通过端口与这些适配器交互，从而与具体技术选型解耦。
"""
from __future__ import annotations

from allocation_engine.adapters.decision_log_file import FileDecisionLog
from allocation_engine.adapters.model_registry_file import FileModelRegistry
from allocation_engine.adapters.repository_sql import (
    MySQLRepository,
    SQLiteRepository,
    SqlDataRepository,
    create_repository,
)

__all__ = [
    "FileDecisionLog",
    "FileModelRegistry",
    "MySQLRepository",
    "SQLiteRepository",
    "SqlDataRepository",
    "create_repository",
]
