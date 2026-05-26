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
