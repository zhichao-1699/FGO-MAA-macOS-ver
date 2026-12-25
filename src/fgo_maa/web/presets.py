"""Thread-safe, atomic persistence for formation presets and independent run settings."""

import json
import os
import tempfile
import threading
from datetime import UTC, datetime
from pathlib import Path

from fgo_maa.web.schemas import PRESET_PERSIST_FIELDS, PresetConfig, RunSettings


def _atomic_write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as output:
            temporary = Path(output.name)
            json.dump(payload, output, ensure_ascii=False, indent=2)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


class PresetStore:
    """Stores formation, support filter, and battle plan presets (no run-count/apple knobs)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def _read(self) -> list[PresetConfig]:
        if not self.path.exists():
            return []
        raw_items = json.loads(self.path.read_text("utf-8"))
        cleaned = [
            {k: v for k, v in item.items() if k in PRESET_PERSIST_FIELDS}
            if isinstance(item, dict)
            else item
            for item in raw_items
        ]
        return [PresetConfig.model_validate(p) for p in cleaned]

    def _write(self, presets: list[PresetConfig]) -> None:
        _atomic_write_json(self.path, [p.to_formation_dict() for p in presets])

    def list(self) -> list[PresetConfig]:
        with self._lock:
            presets = sorted(self._read(), key=lambda p: p.name)
            return sorted(presets, key=lambda p: p.updated_at, reverse=True)

    def get(self, preset_id: str) -> PresetConfig | None:
        with self._lock:
            return next((p for p in self._read() if p.id == preset_id), None)

    def upsert(self, preset: PresetConfig) -> PresetConfig:
        with self._lock:
            stamped = preset.model_copy(
                deep=True, update={"updated_at": datetime.now(UTC).isoformat()}
            )
            # Strip transient run-settings fields so persisted presets are pure formation data.
            saved = PresetConfig.model_validate(stamped.to_formation_dict())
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


class RunSettingsStore:
    """Stores independent farming session settings (runs, apples, teapots, bond guards)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()

    def get(self) -> RunSettings:
        with self._lock:
            if not self.path.exists():
                return RunSettings()
            raw = json.loads(self.path.read_text("utf-8"))
            if (
                isinstance(raw, dict)
                and isinstance(raw.get("max_runs"), int)
                and raw["max_runs"] < 1
            ):
                raw["max_runs"] = 1
            return RunSettings.model_validate(raw)

    def save(self, settings: RunSettings) -> RunSettings:
        with self._lock:
            saved = RunSettings.model_validate(settings.model_dump(mode="json"))
            _atomic_write_json(self.path, saved.model_dump(mode="json"))
            return saved
