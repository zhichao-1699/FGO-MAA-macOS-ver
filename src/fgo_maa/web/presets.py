"""Thread-safe, atomic preset persistence."""

import json
import os
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path

from fgo_maa.web.schemas import PresetConfig


class PresetStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def _read(self) -> list[PresetConfig]:
        if not self.path.exists():
            return []
        return [PresetConfig.model_validate(p) for p in json.loads(self.path.read_text("utf-8"))]

    def _write(self, presets: list[PresetConfig]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.path.parent, delete=False
            ) as output:
                temporary = Path(output.name)
                json.dump([p.model_dump(mode="json") for p in presets], output, ensure_ascii=False)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None and temporary.exists():
                temporary.unlink()

    def list(self) -> list[PresetConfig]:
        with self._lock:
            presets = sorted(self._read(), key=lambda p: p.name)
            return sorted(presets, key=lambda p: p.updated_at, reverse=True)

    def get(self, preset_id: str) -> PresetConfig | None:
        with self._lock:
            return next((p for p in self._read() if p.id == preset_id), None)

    def upsert(self, preset: PresetConfig) -> PresetConfig:
        with self._lock:
            saved = preset.model_copy(
                deep=True, update={"updated_at": datetime.now(UTC).isoformat()}
            )
            presets = [p for p in self._read() if p.id != saved.id]
            self._write([*presets, saved])
            return saved

    def delete(self, preset_id: str) -> bool:
        with self._lock:
            presets = self._read()
            remaining = [p for p in presets if p.id != preset_id]
            if len(remaining) == len(presets):
                return False
            self._write(remaining)
            return True
