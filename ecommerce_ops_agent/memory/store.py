from pathlib import Path
from typing import Any

import yaml


class MemoryStore:
    def __init__(self, memory_dir: Path = Path("memory")) -> None:
        self.memory_dir = memory_dir

    def load_yaml(self, filename: str) -> dict[str, Any]:
        path = self.memory_dir / filename
        if not path.exists():
            return {}
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        return data or {}

    def load_sku_notes(self) -> dict[str, Any]:
        return self.load_yaml("sku_notes.yaml")

    def get_sku_note(self, sku: str) -> str | None:
        """读取某个 SKU 的业务备注。

        返回 None 表示 memory 中还没有这个 SKU 的长期记忆。
        """
        note = self.load_sku_notes().get(sku, {}).get("note")
        return str(note) if note else None
