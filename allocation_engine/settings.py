"""可注入配置对象：把全局 config 收敛成一个不可变的 Settings。

为什么需要它（WHY）：在重构前，所有模块直接 `import config` 读全局常量，
导致「配置」与「代码」强耦合——无法在不改全局状态的前提下，用另一套参数
（不同成本、不同阈值、不同 LLM、不同库路径）装配出一个独立的引擎实例，也
不利于测试。Settings 把这些可调项变成一个可显式传入门面的值对象。

`from_config()` 从现有全局 config 读取，保证「默认装配 == 重构前行为」；门面
的默认构造正是用它，因此 start 脚本零改动。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import config


@dataclass(frozen=True)
class Settings:
    """引擎运行所需的全部可调项（不可变值对象）。

    分组：数据库 / 预测 / 成本与清仓 / LLM / 文件路径。仅收纳「会随部署或
    场景变化」的项；纯算法常量（lag 窗口、随机种子等）仍留在各自模块/ config，
    不在此过度抽象（见 ADR：避免为不变之物造抽象）。
    """

    # —— 数据库 ——
    db_url: str
    db_url_fallback: str

    # —— 预测 ——
    forecast_horizon: int

    # —— 成本与清仓 ——
    transfer_cost_per_unit: float
    holding_cost_per_unit: float
    clearance_threshold: float

    # —— LLM（DeepSeek，OpenAI 兼容）——
    use_llm: bool
    deepseek_api_key: str
    deepseek_base_url: str
    deepseek_model: str

    # —— 文件路径（模型注册表 / legacy 模型指针 / 决策日志）——
    model_path: Path
    model_registry_dir: Path
    decision_log_path: Path

    @classmethod
    def from_config(cls, cfg=config) -> "Settings":
        """从全局 config 读取，得到「与重构前一致」的默认配置。"""
        return cls(
            db_url=cfg.DB_URL,
            db_url_fallback=cfg.DB_URL_FALLBACK,
            forecast_horizon=cfg.FORECAST_HORIZON,
            transfer_cost_per_unit=cfg.TRANSFER_COST_PER_UNIT,
            holding_cost_per_unit=cfg.HOLDING_COST_PER_UNIT,
            clearance_threshold=cfg.CLEARANCE_SELLTHROUGH_THRESHOLD,
            use_llm=cfg.USE_LLM,
            deepseek_api_key=cfg.DEEPSEEK_API_KEY,
            deepseek_base_url=cfg.DEEPSEEK_BASE_URL,
            deepseek_model=cfg.DEEPSEEK_MODEL,
            model_path=cfg.MODEL_PATH,
            model_registry_dir=cfg.MODEL_REGISTRY_DIR,
            decision_log_path=cfg.DECISION_LOG_PATH,
        )
