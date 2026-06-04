"""AllocationEngine —— 库存调拨智能助手的核心模块包。

本包采用「端口与适配器（六边形）」架构组织内部能力，目标是让会变化的能力
（预测模型、优化器、成本估计、清仓策略、数据源）可被独立替换，并最终通过
一个公共门面对外暴露，便于将来被更大的系统嵌入。

重构进行中，分阶段引入：domain（领域模型）→ ports/adapters（数据访问）→
capabilities（能力接口）→ service（门面）。每个阶段都保持现有 demo 行为不变。

四条独立的版本线（见 docs/ADR.md ADR-006 与 CHANGELOG.md）：
  1. ``__version__``        —— 代码版本（SemVer，对应 git tag 与 CHANGELOG）。
  2. ``CONTRACT_VERSION``   —— 对外公共契约版本：门面方法签名与返回结构的兼容标识；
                               只要外部可见的输入/输出形状变化才递增。
  3. 模型版本              —— 由 ModelRegistry 以 v1/v2… + metadata 管理（训练即产出）。
  4. 数据 schema 版本       —— 由 migrations/ 下的编号迁移脚本管理。
这四条相互解耦：换模型不动代码版本，改 DDL 不动契约版本，互不牵连。
"""
from __future__ import annotations

#: 代码语义化版本（与 git tag / CHANGELOG.md 对齐）。
__version__ = "0.2.0"

#: 对外公共契约版本。门面（AllocationEngine）暴露的方法签名与 {text, charts} /
#: 工具返回 dict 的结构若发生不兼容变化，递增此值；纯内部重构不动它。
CONTRACT_VERSION = "1.0"

__all__ = ["__version__", "CONTRACT_VERSION"]
