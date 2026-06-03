"""Forecaster 能力接口：需求预测。

为什么存在：预测方法是最可能被替换的能力（换模型、换特征、上线深度模型等）。
把它放到接口背后，调用方（调拨/清仓用例）只依赖「给我一个 Forecast」，
不关心底层是 LightGBM 还是别的。新增第二种预测器无需改调用方。

现有两种实现都包装既有逻辑、行为不变：
- LGBMForecaster   包装 forecast.train（fit）+ forecast.predict（递归多步预测）
- BaselineForecaster 包装 forecast.baseline 的 seasonal-naive，作为对照与降级
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

import config
from allocation_engine.domain.models import Forecast


@runtime_checkable
class Forecaster(Protocol):
    """预测能力接口。"""

    def fit(self) -> dict:
        """训练/拟合模型，返回指标 dict（无需训练的实现可返回空 dict）。"""
        ...

    def predict_all(self, horizon: int | None = None) -> Forecast:
        """对所有 (门店, SKU) 预测未来 horizon 天，返回领域 Forecast 对象。"""
        ...


class LGBMForecaster:
    """LightGBM 预测器：包装现有训练与递归多步预测逻辑，算法不变。"""

    def fit(self) -> dict:
        # 委托既有训练流程：时间切分拟合并保存 booster，返回 WMAPE 对比。
        from forecast.train import main as _train_main

        return _train_main()

    def predict_all(self, horizon: int | None = None) -> Forecast:
        # 委托既有递归多步预测（内部经 DataRepository 取数、加载已存模型）。
        from forecast.predict import predict_all as _predict_all

        df = _predict_all(horizon=horizon)
        return Forecast.from_points(df.to_dict("records"))


class BaselineForecaster:
    """季节性朴素预测器（上周同一星期几）：模型必须超越的下限（ADR-001）。"""

    def __init__(self, repo=None) -> None:
        self._repo = repo

    def fit(self) -> dict:
        # 季节性朴素无需训练。
        return {}

    def predict_all(self, horizon: int | None = None) -> Forecast:
        from allocation_engine.adapters.repository_sql import create_repository
        from forecast.baseline import seasonal_naive

        repo = self._repo or create_repository()
        sales = repo.load_sales()
        h = horizon or config.FORECAST_HORIZON
        df = seasonal_naive(sales, h)
        return Forecast.from_points(df.to_dict("records"))
