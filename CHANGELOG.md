# Changelog

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本 SemVer](https://semver.org/lang/zh-CN/)。

四条版本线的说明见 `docs/ADR.md` ADR-006：本文件记录的是**代码版本**；模型版本由
ModelRegistry 管理，数据 schema 版本由 `migrations/` 管理，公共契约版本为
`allocation_engine.CONTRACT_VERSION`。

## [Unreleased]

## [0.2.0] - 2026-06-04

将可运行的 MVP 重构为「端口与适配器（六边形）」架构，对外行为逐位保持不变
（三个预设问法、无 key 规则降级、MySQL→SQLite 自动兜底均未改变）。

### Added
- 领域模型层 `allocation_engine/domain`：12 个带中文文档的 dataclass（Forecast /
  AllocationPlan / Transfer / ClearanceItem 等），作为各层共享语言。
- 数据访问端口 `DataRepository` 与 SQL 适配器（MySQL / SQLite 双方言）；所有取数
  统一经仓储，核心不再直接持有数据库引擎。
- 四个能力接口（Forecaster / Optimizer / CostModel / ClearancePolicy）及其默认实现，
  调用方只依赖接口，替换实现零改动。
- `ModelRegistry` 端口 + 文件适配器：训练即产出带 metadata 的版本（v1/v2…），并同步
  更新 legacy 模型指针；`DecisionLog` 端口 + 文件适配器：尽力而为地记录每次决策。
- 公共门面 `AllocationEngine`：模块唯一入口，构造注入四能力 + DecisionLog + Settings，
  默认构造等价于重构前行为；并暴露 `CONTRACT_VERSION`。
- 可注入配置对象 `Settings`，将全局 `config` 收敛为不可变值对象。
- 数据 schema 版本线：`migrations/` 下编号迁移脚本（MySQL/SQLite 双方言）+ 极简执行器，
  `db.init_db` 改为以迁移文件为唯一建表 DDL 来源。
- 公共契约版本常量 `CONTRACT_VERSION`；架构决策记录 `docs/ADR.md`（6 条 ADR）。

### Changed
- `db.init_db` 的建表不再内联 DDL，改为施加 `migrations/0001_initial_schema.*`。
- `app.py` 仅依赖门面 `AllocationEngine`，不再直接调用 `run_agent` / 触碰装配细节。
- `agent.run_agent` 退化为向后兼容薄包装（内部委托门面式装配 + `dispatch`）。

### Unchanged（刻意保持的行为契约）
- LightGBM 特征工程（分组 shift 先于 rolling）、时间切分、WMAPE 口径与 baseline 对比。
- MILP 目标函数与约束、清仓为独立售罄率阈值规则（不并入 MILP）。
- `{text, charts}` 返回契约与三个预设问法的输出。

## [0.1.0] - baseline

- 可运行的 MVP（提交 `adbde63`）：合成数据 → LightGBM 预测 → MILP 调拨 + 清仓 →
  DeepSeek/规则 Agent → Streamlit UI。作为本次重构的回滚锚点。

[Unreleased]: https://example.com/compare/v0.2.0...HEAD
[0.2.0]: https://example.com/releases/v0.2.0
[0.1.0]: https://example.com/releases/v0.1.0
