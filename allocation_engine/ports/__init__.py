"""端口层：核心与外部世界（数据库、文件、注册表）之间的接口。

端口只声明「核心需要什么能力」，不关心如何实现。具体实现放在 adapters 层。
核心代码一律依赖这里的接口，**不得**直接 import 数据库引擎或文件系统细节，
这样将来的宿主系统可以用自己的数据源/存储替换适配器而不动核心。
"""
from __future__ import annotations

from allocation_engine.ports.decision_log import DecisionLog
from allocation_engine.ports.model_registry import ModelRegistry
from allocation_engine.ports.repository import DataRepository

__all__ = ["DataRepository", "DecisionLog", "ModelRegistry"]
