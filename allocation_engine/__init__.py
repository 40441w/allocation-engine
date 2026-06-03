"""AllocationEngine —— 库存调拨智能助手的核心模块包。

本包采用「端口与适配器（六边形）」架构组织内部能力，目标是让会变化的能力
（预测模型、优化器、成本估计、清仓策略、数据源）可被独立替换，并最终通过
一个公共门面对外暴露，便于将来被更大的系统嵌入。

重构进行中，分阶段引入：domain（领域模型）→ ports/adapters（数据访问）→
capabilities（能力接口）→ service（门面）。每个阶段都保持现有 demo 行为不变。
"""
from __future__ import annotations
