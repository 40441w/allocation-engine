# 库存调拨智能助手 (MVP)

# 在项目根目录，用已训练好的模型评估（秒级）
.\.venv\Scripts\python.exe view_accuracy.py

# 或先重训再评估
.\.venv\Scripts\python.exe view_accuracy.py --retrain

自然语言提问 → 销量预测 → 门店间最优调拨 + 清仓建议。

- **数据**：合成（schema 与真实零售兼容，可零改替换）
- **预测**：LightGBM 时序回归（vs seasonal-naive baseline）
- **优化**：PuLP/CBC MILP，最大化预期毛利
- **Agent**：DeepSeek API tool-calling；无 key 时自动走规则降级
- **UI**：Streamlit

---

## 一键启动（推荐）

### PowerShell
```powershell
.\start.ps1            # SQLite 后端（零依赖，最快）
.\start.ps1 -Mysql     # 用 docker compose 起 MySQL
.\start.ps1 -Retrain   # 强制重建数据 + 重训模型
.\start.ps1 -SkipUi    # 只跑数据 + 训练，不开 UI
```

### CMD
```cmd
start.bat
start.bat -Mysql
start.bat -Retrain
```

脚本会自动：
1. 创建 `.venv` 虚拟环境（如果不存在）
2. 装 `requirements.txt`（带 stamp 文件，已装过则跳过）
3. 起后端（SQLite 直接用，MySQL 走 `docker compose up -d`）
4. 初始化 schema + 生成合成数据（`inventory.db` 已存在则跳过）
5. 训练 LightGBM（`models/lgb_model.txt` 已存在则跳过）
6. 启动 Streamlit (`http://localhost:8501`)

### DeepSeek key（可选）
不配 key 默认走关键词规则降级，三条预设问题仍能跑通。
若要启用 LLM 自然语言总结：
```powershell
copy .env.example .env
# 编辑 .env，填入 DEEPSEEK_API_KEY=sk-xxxx
```
从 https://platform.deepseek.com 获取 key。

---

## 手动分步（如果不用 start 脚本）

```powershell
docker compose up -d                       # 仅在用 MySQL 时
python -m venv .venv ; .venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env                     # 可选
python -m db.init_db
python -m forecast.train                   # 打印 wmape_model vs baseline
streamlit run app.py
```

---

## 三个预设问法（demo 验收）

| 问法 | 路由 | 期望产出 |
|---|---|---|
| 下周哪些 SKU 可能滞销？ | `recommend_clearance` | 滞销 SKU 列表 + 售罄率柱状图 |
| 怎么在各门店之间调货最划算？ | `recommend_transfer` | MILP 调拨方案 + 流向柱状图 |
| 成都店的外套下周大概能卖多少？ | `forecast_demand` | 数字 + 7 日折线图 |

---

## 目录结构
```
.
├── start.ps1 / start.bat    # 一键启动
├── config.py                # 全部常量与开关
├── docker-compose.yml       # MySQL 8（可选）
├── requirements.txt
├── .env.example
├── data/generate_data.py    # 合成数据生成
├── db/init_db.py            # 建表 + 入库（重试 + SQLite 兜底）
├── forecast/
│   ├── baseline.py          # seasonal-naive
│   ├── features.py          # lag / roll / 价格 / 促销 / 时间 / 品类城市
│   ├── train.py             # 时间切分训练 + WMAPE 对比
│   └── predict.py           # 递归多步预测 + 聚合需求
├── optimize/allocate.py     # MILP 调拨 + 清仓规则
├── agent/
│   ├── tools.py             # 4 个工具 + OpenAI tool 描述
│   └── agent.py             # DeepSeek 编排 + 规则降级
├── app.py                   # Streamlit UI
└── models/lgb_model.txt     # 训练产物（git 忽略）
```

---

## 核心契约（修改前务必查）

| 模块 | 输出 |
|---|---|
| `predict_all()` | DataFrame[store_id, sku_id, date, pred_qty] |
| `aggregate_demand()` | dict{(store_id, sku_id): total_qty} |
| `optimize_allocation()` | {status, objective_profit, transfers[], summary} |
| `flag_clearance()` | list[{store_id, sku_id, sell_through, reason}] |
| `run_agent()` | {text:str, charts:list[{type,title,data}]} |

---

## 故障排查
- **PowerShell 拒执行 `.ps1`**：用 `start.bat`，或在管理员 PowerShell 跑一次 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`。
- **MySQL 连不上**：`docker compose ps`、`docker compose logs mysql`；或直接用默认 SQLite 模式。
- **WMAPE 模型 > baseline**：常见原因是特征里发生数据穿越，检查 `forecast/features.py` 的 `shift` 是否分组。
- **PuLP 报 `Cbc` 找不到**：Windows 上 PuLP 自带 CBC 二进制；若被杀毒拦截，把 `pulp` 重装一次。
- **LLM 不响应**：清空 `.env` 中的 `DEEPSEEK_API_KEY` 重启即可走规则降级。

---

## 不在 MVP 范围
- 清仓 + 调拨联合优化（双线性项，见架构文档 ADR-003）
- 深度学习模型（GBDT 在本数据量上足够，见 ADR-002）
- 多步概率预测、用户权限、CI/CD
