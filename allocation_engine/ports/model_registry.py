"""ModelRegistry 端口：模型版本的保存、加载与罗列。

为什么存在：重构前训练是「覆盖一个裸文件 models/lgb_model.txt」，无法回溯
某次预测用的是哪版模型、当时精度如何。把模型存取放到接口背后并强制带元数据，
即可实现「训练 = 产出一个新版本」，支持按版本加载、列出历史、对比精度。

元数据约定（建议字段）：version, created_at, train_start, train_end,
valid_split_dt, feature_columns, wmape_model, wmape_baseline, improvement_pct,
n_train_rows, n_valid_rows, model_type。
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class ModelRegistry(Protocol):
    """模型版本仓库接口。"""

    def save(self, model: Any, metadata: dict) -> str:
        """保存一个模型为新版本并附元数据，返回版本号（如 'v3'）。"""
        ...

    def load_latest(self) -> tuple[Any, dict]:
        """加载最新版本，返回 (模型对象, 元数据)。"""
        ...

    def load(self, version: str) -> tuple[Any, dict]:
        """按版本号加载，返回 (模型对象, 元数据)。"""
        ...

    def list_versions(self) -> list[dict]:
        """列出全部版本的元数据，按版本号升序。"""
        ...
