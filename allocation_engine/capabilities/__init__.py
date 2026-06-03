"""能力层：四个可替换的核心能力接口及其默认实现。

每个能力都是一个 Protocol + 一个或多个实现。调用方只依赖接口，新增第二种
实现不改调用方。下面的 default_* 工厂是当前的「装配点」——从全局 config 读取
默认参数装出现有行为；Phase 5 的门面会用注入的 Settings 取代这些默认装配，
从而做到「改装配/配置即可切换实现，调用方零改动」。
"""
from __future__ import annotations

import config
from allocation_engine.capabilities.clearance import ClearancePolicy, ThresholdPolicy
from allocation_engine.capabilities.cost_model import ConstantCostModel, CostModel
from allocation_engine.capabilities.forecaster import (
    BaselineForecaster,
    Forecaster,
    LGBMForecaster,
)
from allocation_engine.capabilities.optimizer import MilpOptimizer, Optimizer

__all__ = [
    "ClearancePolicy",
    "ThresholdPolicy",
    "CostModel",
    "ConstantCostModel",
    "Forecaster",
    "LGBMForecaster",
    "BaselineForecaster",
    "Optimizer",
    "MilpOptimizer",
    "default_forecaster",
    "default_optimizer",
    "default_cost_model",
    "default_clearance_policy",
]


def default_forecaster() -> Forecaster:
    """默认预测器：LightGBM。"""
    return LGBMForecaster()


def default_optimizer() -> Optimizer:
    """默认优化器：PuLP/CBC MILP。"""
    return MilpOptimizer()


def default_cost_model() -> CostModel:
    """默认成本模型：取 config 中的常数单价。"""
    return ConstantCostModel(config.TRANSFER_COST_PER_UNIT, config.HOLDING_COST_PER_UNIT)


def default_clearance_policy(threshold: float | None = None) -> ClearancePolicy:
    """默认清仓策略：售罄率阈值规则（阈值缺省取 config）。"""
    t = threshold if threshold is not None else config.CLEARANCE_SELLTHROUGH_THRESHOLD
    return ThresholdPolicy(t)
