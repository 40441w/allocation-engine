"""FileDecisionLog：基于追加 JSONL 文件的 DecisionLog 实现。

每条记录一行 JSON，自动补 ts（UTC ISO 时间戳）。record 内部不抛异常吞掉——
但调用方仍应把整体 record 调用包在 try/except 里，确保日志问题绝不影响主流程。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


class FileDecisionLog:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    def record(self, entry: dict) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        row = {"ts": datetime.now(timezone.utc).isoformat(), **entry}
        with self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")

    def read_all(self) -> list[dict]:
        if not self._path.exists():
            return []
        rows = []
        with self._path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    rows.append(json.loads(line))
        return rows
