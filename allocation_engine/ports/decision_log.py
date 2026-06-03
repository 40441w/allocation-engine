"""DecisionLog 端口：记录每次预测/决策（及将来回填的实际结果）。

为什么存在：为将来的因果分析与效果回溯留种子。每当 Agent 调用一个工具做出
「预测 + 决策」，就追加一条记录；将来可把真实销售/调拨结果回填到同一条目，
从而分析「当时的建议是否正确」。这是新增能力，已接入 Agent 的决策路径。

实现要求：记录必须是**尽力而为**的——日志失败绝不可影响主流程（调用方负责
吞掉异常）。
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class DecisionLog(Protocol):
    """决策日志接口。"""

    def record(self, entry: dict) -> None:
        """追加一条决策记录（实现应自动补上时间戳）。"""
        ...

    def read_all(self) -> list[dict]:
        """读出全部历史记录，供分析使用。"""
        ...
