"""FileModelRegistry：基于文件系统的 ModelRegistry 实现。

布局：
    <registry_dir>/v1/model.txt + metadata.json
    <registry_dir>/v2/...
「最新版本」= 版本号最大者。save 时同时把模型复制到 legacy_path
（models/lgb_model.txt），使 start.ps1 的存在性检查与旧工具零改动可用。

load_latest 的兜底：若注册表尚为空但 legacy_path 已有模型（重构前遗留或
首次运行），直接加载它，保证预测链路不因引入注册表而中断。

本实现为 LightGBM 专用（用 lgb.Booster 读写文本模型）；这是允许接触具体
模型库的适配器层。
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import lightgbm as lgb

_VERSION_RE = re.compile(r"^v(\d+)$")


class FileModelRegistry:
    def __init__(self, registry_dir: str | Path, legacy_path: str | Path | None = None) -> None:
        self._dir = Path(registry_dir)
        self._legacy_path = Path(legacy_path) if legacy_path else None

    # ---- 内部辅助 ----------------------------------------------------
    def _version_numbers(self) -> list[int]:
        if not self._dir.exists():
            return []
        nums = []
        for p in self._dir.iterdir():
            if p.is_dir():
                m = _VERSION_RE.match(p.name)
                if m:
                    nums.append(int(m.group(1)))
        return sorted(nums)

    def _next_version(self) -> str:
        nums = self._version_numbers()
        return f"v{(nums[-1] + 1) if nums else 1}"

    def _load_meta(self, version: str) -> dict:
        meta_path = self._dir / version / "metadata.json"
        if meta_path.exists():
            return json.loads(meta_path.read_text(encoding="utf-8"))
        return {"version": version}

    # ---- 端口实现 ----------------------------------------------------
    def save(self, model: Any, metadata: dict) -> str:
        version = self._next_version()
        vdir = self._dir / version
        vdir.mkdir(parents=True, exist_ok=True)

        model_path = vdir / "model.txt"
        model.save_model(str(model_path))  # LightGBM Booster.save_model

        meta = dict(metadata)
        meta["version"] = version
        meta.setdefault("created_at", datetime.now(timezone.utc).isoformat())
        meta["model_file"] = "model.txt"
        meta.setdefault("model_type", "lightgbm")
        (vdir / "metadata.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        # 同步「最新模型」到 legacy 路径，保持 start.ps1 与旧工具零改动。
        if self._legacy_path is not None:
            self._legacy_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(model_path, self._legacy_path)
        return version

    def load(self, version: str) -> tuple[Any, dict]:
        model_path = self._dir / version / "model.txt"
        if not model_path.exists():
            raise FileNotFoundError(f"模型版本不存在: {version}")
        return lgb.Booster(model_file=str(model_path)), self._load_meta(version)

    def load_latest(self) -> tuple[Any, dict]:
        nums = self._version_numbers()
        if nums:
            return self.load(f"v{nums[-1]}")
        # 兜底：注册表为空但遗留模型存在。
        if self._legacy_path is not None and self._legacy_path.exists():
            return lgb.Booster(model_file=str(self._legacy_path)), {"version": "legacy"}
        raise FileNotFoundError("注册表为空，且无遗留模型可加载。请先训练。")

    def load_latest_model(self) -> Any:
        """便捷方法：只取最新模型对象（预测链路用）。"""
        return self.load_latest()[0]

    def list_versions(self) -> list[dict]:
        return [self._load_meta(f"v{n}") for n in self._version_numbers()]
