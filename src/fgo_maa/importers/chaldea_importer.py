"""Offline conversion of Chaldea and Laplace JSON battle plans."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fgo_maa.domain.plan import (
    AdvancedCardOptions,
    AttackAction,
    BattlePlan,
    CardPriorityRule,
    CommandSpellAction,
    CommandSpellEffect,
    MasterSkillAction,
    NoOpAction,
    OrderChangeAction,
    PlanParseError,
    ServantSkillAction,
    SkillTarget,
    TargetEnemyAction,
    TurnAction,
    TurnPlan,
    WavePlan,
)
from fgo_maa.domain.support_policy import SupportPolicy


def is_chaldea_format(data: Mapping[str, Any]) -> bool:
    if not isinstance(data, Mapping) or not data or "autoskill_cmd" in data:
        return False
    return (
        any(
            marker in str(data.get(key, "")).lower()
            for key in ("format", "source")
            for marker in ("chaldea", "laplace")
        )
        or any(key in data for key in ("laplace", "battle_actions", "turns"))
        or isinstance(data.get("waves"), list)
    )


def _integer(value: Any, name: str, low: int, high: int | None = None) -> int:
    if type(value) is not int or value < low or (high is not None and value > high):
        raise PlanParseError(f"invalid {name}: {value!r}")
    return value


def _target(value: Any) -> SkillTarget | None:
    if value is None:
        return None
    if type(value) is int or isinstance(value, str) and value in ("1", "2", "3"):
        value = f"servant_{_integer(int(value), 'target', 1, 3)}"
    return SkillTarget(value)


def _alias(data: Mapping[str, Any], *keys: str, default: Any = None) -> Any:
    return next((data[key] for key in keys if key in data), default)


def _action(data: Any) -> TurnAction:
    if not isinstance(data, Mapping):
        raise PlanParseError("action must be an object")
    kind = str(_alias(data, "type", "kind", default="")).lower()
    if kind in ("servant_skill", "skill", "s"):
        if "index" in data:
            index = _integer(data["index"], "index", 1, 9) - 1
            servant, skill = index // 3 + 1, index % 3 + 1
        else:
            servant = _integer(data.get("servant"), "servant", 1, 3)
            skill = _integer(data.get("skill"), "skill", 1, 3)
        targets = data.get("targets", [data["target"]] if data.get("target") is not None else [])
        if not isinstance(targets, list) or any(target is None for target in targets):
            raise PlanParseError("targets must be a list of skill targets")
        return ServantSkillAction(
            servant=servant, skill=skill, targets=tuple(_target(target) for target in targets)
        )
    if kind in ("master_skill", "master", "m"):
        return MasterSkillAction(
            skill=_integer(data.get("skill"), "skill", 1, 3), target=_target(data.get("target"))
        )
    if kind in ("order_change", "swap", "x"):
        return OrderChangeAction(
            starting=_integer(_alias(data, "starting", "front", "from"), "starting", 1, 3),
            sub=_integer(_alias(data, "sub", "back", "to"), "sub", 1, 3),
        )
    if kind in ("target_enemy", "enemy", "t"):
        return TargetEnemyAction(enemy=_integer(_alias(data, "enemy", "target"), "enemy", 1, 3))
    if kind in ("command_spell", "cs"):
        effect = CommandSpellEffect(data.get("effect", CommandSpellEffect.NP_CHARGE))
        return CommandSpellAction(
            spell=_integer(data.get("spell", 1), "spell", 1, 3),
            target=_target(data.get("target")),
            effect=effect,
        )
    if kind in ("np", "attack", "a"):
        nps = data.get("nps", [data["servant"]] if "servant" in data else [])
        if not isinstance(nps, list):
            raise PlanParseError("nps must be a list")
        return AttackAction(
            nps=tuple(_integer(np, "np servant", 1, 3) for np in nps),
            cards_before_np=_integer(data.get("cards_before_np", 0), "cards_before_np", 0, 2),
        )
    if kind in ("noop", "pass"):
        return NoOpAction()
    raise PlanParseError(f"unknown action: {kind!r}")


def _list(value: Any, name: str) -> list:
    if not isinstance(value, list):
        raise PlanParseError(f"{name} must be a list")
    return value


def _turn(data: Any) -> TurnPlan:
    raw = data.get("actions", []) if isinstance(data, Mapping) else data
    actions = []
    for value in _list(raw, "actions"):
        action = _action(value)
        if actions and isinstance(actions[-1], AttackAction) and isinstance(action, AttackAction):
            actions[-1] = actions[-1].merge(action)
        else:
            actions.append(action)
    return TurnPlan(actions=tuple(actions))


def _priority(value: Any) -> CardPriorityRule:
    if isinstance(value, str):
        return CardPriorityRule.from_fga_string(value)
    return CardPriorityRule.model_validate(value)


def import_chaldea_config(data: Mapping[str, Any]) -> BattlePlan:
    """Convert either wave-grouped or flat turns; reject malformed values uniformly."""
    if not isinstance(data, Mapping):
        raise PlanParseError("Chaldea config must be an object")
    try:
        waves = []
        if "waves" in data:
            for wave in _list(data["waves"], "waves"):
                meta = wave if isinstance(wave, Mapping) else {}
                turns = meta.get("turns", []) if isinstance(wave, Mapping) else wave
                waves.append(
                    WavePlan(
                        turns=tuple(_turn(turn) for turn in _list(turns, "turns")),
                        card_priority=_priority(meta["card_priority"])
                        if "card_priority" in meta
                        else None,
                        card_options=AdvancedCardOptions.model_validate(meta["card_options"])
                        if "card_options" in meta
                        else None,
                    )
                )
        else:
            grouped: dict[int, list[TurnPlan]] = {}
            for turn in _list(_alias(data, "turns", "battle_actions", default=[]), "turns"):
                if not isinstance(turn, Mapping):
                    raise PlanParseError("flat turn must be an object")
                wave_no = _integer(turn.get("wave", 1), "wave", 1)
                grouped.setdefault(wave_no, []).append(_turn(turn))
            waves = [
                WavePlan(turns=tuple(grouped.get(i, [])))
                for i in range(1, max(grouped, default=0) + 1)
            ]
        extensions = data.get("extensions", {})
        if not isinstance(extensions, Mapping):
            raise PlanParseError("extensions must be an object")
        extensions = dict(extensions)
        extensions.setdefault("source", "chaldea")
        priority = _alias(data, "card_priority", "default_card_priority")
        options = _alias(data, "card_options", "default_card_options")
        return BattlePlan(
            name=data.get("name") or data.get("title") or "unnamed",
            notes=data.get("notes") or data.get("description") or "",
            party=_integer(data["party"], "party", 1, 15) if "party" in data else None,
            waves=tuple(waves),
            default_card_priority=_priority(priority)
            if priority is not None
            else CardPriorityRule(),
            default_card_options=AdvancedCardOptions.model_validate(options)
            if options is not None
            else None,
            support=SupportPolicy.model_validate(data["support"])
            if data.get("support") is not None
            else None,
            extensions=extensions,
        )
    except (ValueError, TypeError) as exc:
        raise PlanParseError(f"invalid Chaldea config: {exc}") from exc


def load_chaldea_json_file(path: Path) -> BattlePlan:
    try:
        return import_chaldea_config(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        raise PlanParseError(f"cannot load Chaldea plan {path}: {exc}") from exc
