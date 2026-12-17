"""Safe YAML loading and human-readable battle plan serialization."""

from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from fgo_maa.domain.plan import BattlePlan, CardPriorityRule, PlanParseError
from fgo_maa.importers.fga_importer import parse_fga_command


def _expand_priority(data: dict[str, Any], key: str) -> None:
    if isinstance(data.get(key), str):
        data[key] = CardPriorityRule.from_fga_string(data[key])


def load_plan_yaml(path: Path) -> BattlePlan:
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise PlanParseError("YAML plan must have a mapping at the top level")
        if "fga_command" in data:
            if "waves" in data:
                raise PlanParseError("waves and fga_command cannot both be provided")
            data["waves"] = parse_fga_command(data.pop("fga_command"))
        _expand_priority(data, "default_card_priority")
        waves = data.get("waves", ())
        if isinstance(waves, (list, tuple)):
            for wave in waves:
                if isinstance(wave, dict):
                    _expand_priority(wave, "card_priority")
        return BattlePlan.model_validate(data)
    except (OSError, UnicodeError, yaml.YAMLError, ValidationError, TypeError) as exc:
        raise PlanParseError(f"invalid YAML plan {path}: {exc}") from exc


def dump_plan_yaml(plan: BattlePlan) -> str:
    return yaml.safe_dump(plan.model_dump(mode="json"), sort_keys=False, allow_unicode=True)


def save_plan_yaml(plan: BattlePlan, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_plan_yaml(plan), encoding="utf-8")
