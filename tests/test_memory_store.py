from pathlib import Path

from ecommerce_ops_agent.memory.store import MemoryStore


def test_memory_store_loads_sku_notes(tmp_path: Path):
    memory_dir = tmp_path / "memory"
    memory_dir.mkdir()
    (memory_dir / "sku_notes.yaml").write_text(
        "SKU-A:\n  priority: true\n  note: 高毛利重点品\n",
        encoding="utf-8",
    )

    store = MemoryStore(memory_dir)
    notes = store.load_sku_notes()

    assert notes["SKU-A"]["priority"] is True
