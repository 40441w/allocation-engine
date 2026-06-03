"""Global configuration constants.

All other modules import from here so that tuning happens in one place.
Anything marked TODO(business) needs human calibration with real domain
data before going to production.
"""
from __future__ import annotations

import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

ROOT_DIR = Path(__file__).resolve().parent
MODELS_DIR = ROOT_DIR / "models"
MODELS_DIR.mkdir(exist_ok=True)
MODEL_PATH = MODELS_DIR / "lgb_model.txt"  # legacy「最新模型」指针，注册表 save 时同步更新
MODEL_REGISTRY_DIR = MODELS_DIR / "registry"  # 带版本与元数据的模型注册表
LOGS_DIR = ROOT_DIR / "logs"
DECISION_LOG_PATH = LOGS_DIR / "decisions.jsonl"  # 预测/决策追加日志（JSONL）

RANDOM_SEED = 42

DB_URL = os.getenv(
    "DB_URL",
    "mysql+pymysql://root:mvppass123@localhost:3307/inventory_mvp",
)
DB_URL_FALLBACK = f"sqlite:///{ROOT_DIR / 'inventory.db'}"

N_STORES = 5
N_SKUS = 50
START_DATE = "2024-12-01"
END_DATE = "2026-05-30"
CITIES = ["天津", "北京", "上海", "成都", "武汉"]
CATEGORIES = ["上衣", "裤装", "外套", "鞋", "配件"]

FORECAST_HORIZON = 7
VALID_DAYS = 60
LAGS = [1, 7, 14, 28]
ROLL_WINDOWS = [7, 28]

# TODO(business): calibrate with real ops cost data
TRANSFER_COST_PER_UNIT = 2.0
HOLDING_COST_PER_UNIT = 1.0
CLEARANCE_SELLTHROUGH_THRESHOLD = 0.2

DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
USE_LLM = bool(DEEPSEEK_API_KEY) and os.getenv("USE_LLM", "1") not in ("0", "false", "False")
