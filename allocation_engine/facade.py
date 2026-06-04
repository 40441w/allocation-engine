"""公共门面：AllocationEngine —— 本模块对外的唯一入口。

设计意图（WHY）：
- 把「装配」收敛到一处。四个能力（预测/优化/成本/清仓）、决策日志、以及它们
  消费的 Settings，全部在门面构造时组装；其余代码（UI、调用方）只认门面，不再
  各自 `import config` 或自行 new 能力实现。
- 依赖倒置 + 构造注入。默认构造 == 重构前行为（start 脚本零改动）；要替换任一
  实现（如换 BaselineForecaster、换成本模型、改清仓阈值、注入内存版 DecisionLog
  做测试），只需在构造时传参，调用方代码一行不动。
- 同时暴露两种用法：`ask()` 走自然语言 + 工具编排；`recommend_transfer/`
  `recommend_clearance/forecast` 是绕过 LLM 的直连方法，便于脚本化与测试。
"""
from __future__ import annotations

from agent.agent import dispatch
from agent.tools import build_tool_registry
from allocation_engine import CONTRACT_VERSION
from allocation_engine.adapters.decision_log_file import FileDecisionLog
from allocation_engine.capabilities import (
    ClearancePolicy,
    ConstantCostModel,
    CostModel,
    Forecaster,
    LGBMForecaster,
    MilpOptimizer,
    Optimizer,
    ThresholdPolicy,
)
from allocation_engine.ports import DecisionLog
from allocation_engine.settings import Settings


class AllocationEngine:
    """库存调拨智能助手的公共门面。

    构造参数全部可选；不传即用 Settings 装出与重构前一致的默认实现。
    """

    #: 对外公共契约版本，供调用方做兼容性判断（见 allocation_engine.CONTRACT_VERSION）。
    contract_version = CONTRACT_VERSION

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        forecaster: Forecaster | None = None,
        optimizer: Optimizer | None = None,
        cost_model: CostModel | None = None,
        clearance_policy: ClearancePolicy | None = None,
        decision_log: DecisionLog | None = None,
    ) -> None:
        self.settings = settings or Settings.from_config()

        # —— 默认装配：与重构前行为逐位一致 ——
        self.forecaster = forecaster or LGBMForecaster()
        self.optimizer = optimizer or MilpOptimizer()
        self.cost_model = cost_model or ConstantCostModel(
            self.settings.transfer_cost_per_unit,
            self.settings.holding_cost_per_unit,
        )
        self.clearance_policy = clearance_policy or ThresholdPolicy(
            self.settings.clearance_threshold
        )
        self.decision_log = decision_log or FileDecisionLog(self.settings.decision_log_path)

        # 把能力预绑定成一张工具表，供自然语言编排与直连方法共用。
        self._registry = build_tool_registry(
            forecaster=self.forecaster,
            optimizer=self.optimizer,
            cost_model=self.cost_model,
            clearance_policy=self.clearance_policy,
        )

    # —— 自然语言入口 ——
    def ask(self, question: str, history: list | None = None) -> dict:
        """自然语言提问 → {'text', 'charts'}。LLM 模式优先，异常自动降级规则模式。"""
        return dispatch(
            question,
            history or [],
            registry=self._registry,
            decision_log=self.decision_log,
            settings=self.settings,
        )

    # —— 直连方法（绕过 LLM，便于脚本化/测试）——
    def recommend_transfer(self) -> dict:
        """直接给出门店间最优调拨方案（JSON 可序列化 dict）。"""
        return self._registry["recommend_transfer"]()

    def recommend_clearance(self, threshold: float | None = None) -> dict:
        """直接给出清仓候选清单；threshold 缺省用装配时的清仓策略阈值。"""
        return self._registry["recommend_clearance"](threshold=threshold)

    def forecast(self, **kwargs) -> dict:
        """直接给出未来需求预测；支持 sku_id/store_id/city/category/horizon 过滤。"""
        return self._registry["forecast_demand"](**kwargs)
