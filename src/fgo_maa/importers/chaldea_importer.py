"""Offline conversion of Chaldea and Laplace JSON battle plans."""

import base64
import binascii
import gzip
import json
import zlib
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from fgo_maa.domain.game_data import GameDataCatalog, SkillTargetKind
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
        or isinstance(data.get("actions"), list)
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


def import_chaldea_config(
    data: Mapping[str, Any], *, catalog: GameDataCatalog | None = None
) -> BattlePlan:
    """Convert either wave-grouped or flat turns; reject malformed values uniformly."""
    if not isinstance(data, Mapping):
        raise PlanParseError("Chaldea config must be an object")
    try:
        waves = []
        if "actions" in data and "waves" not in data and "turns" not in data:
            waves = _laplace_waves(data, catalog)
        elif "waves" in data:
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
            name=data.get("name") or data.get("title") or _laplace_name(data),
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


def _share_data(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("expected an HTTP(S) share URL")
    values = parse_qs(parsed.query).get("data", [])
    if len(values) != 1 or not values[0]:
        raise ValueError("expected one nonempty data parameter")
    return values[0]


def is_chaldea_share_url(text: str) -> bool:
    try:
        payload = _share_data(text)
        parsed = urlsplit(text)
        return (
            parsed.hostname == "link.chaldea.center"
            and parsed.path == "/laplace/share"
            or payload.startswith(("G", "H4sI"))
        )
    except (ValueError, TypeError, AttributeError):
        return False


def decode_chaldea_share_url(url: str) -> dict[str, Any]:
    try:
        payload = _share_data(url)
        if payload.startswith("G"):
            payload = payload[1:]
        compressed = base64.b64decode(
            payload + "=" * (-len(payload) % 4), altchars=b"-_", validate=True
        )
        raw = json.loads(gzip.decompress(compressed).decode("utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("share payload must be an object")
        return raw
    except (
        ValueError,
        TypeError,
        AttributeError,
        OSError,
        EOFError,
        binascii.Error,
        zlib.error,
    ) as exc:
        raise PlanParseError(f"invalid Chaldea share URL: {exc}") from exc


def import_chaldea_share_url(url: str, *, catalog: GameDataCatalog | None = None) -> BattlePlan:
    return import_chaldea_config(decode_chaldea_share_url(url), catalog=catalog)


def _laplace_name(data: Mapping[str, Any]) -> str:
    team = data.get("team", {})
    if isinstance(team, Mapping) and team.get("name"):
        return team["name"]
    quest = _alias(data, "questId", "quest_id")
    if quest is None and isinstance(data.get("quest"), Mapping):
        quest = data["quest"].get("id")
    return f"chaldea-quest-{quest}" if quest is not None else "unnamed"


def _laplace_target(options: Mapping[str, Any]) -> SkillTarget | None:
    value = options.get("explicitTarget", options.get("playerTarget"))
    if type(value) is int and 0 <= value <= 2:
        return SkillTarget(f"servant_{value + 1}")
    if "explicitTarget" in options and isinstance(value, str):
        return SkillTarget(value)
    return None


def _laplace_waves(data: Mapping[str, Any], catalog: GameDataCatalog | None) -> list[WavePlan]:
    team = data.get("team", {})
    if not isinstance(team, Mapping):
        raise PlanParseError("team must be an object")
    roster = _list(team.get("onFieldSvts", []), "onFieldSvts")
    grouped: dict[int, list[TurnPlan]] = {}
    pending: list[TurnAction] = []
    wave = 0
    for item in _list(data["actions"], "actions"):
        if not isinstance(item, Mapping):
            raise PlanParseError("action must be an object")
        options = item.get("options", {})
        if options is None:
            options = {}
        if not isinstance(options, Mapping):
            raise PlanParseError("action options must be an object")
        # Laplace waveIndex is zero-based; legacy wave metadata is one-based.
        explicit_wave = _alias(item, "waveIndex", "wave_index")
        if explicit_wave is not None:
            wave = _integer(explicit_wave, "wave index", 0)
        elif "wave" in item:
            wave = _integer(item["wave"], "wave", 1) - 1
        kind = item.get("type")
        if kind == "skill":
            svt = _integer(item.get("svt"), "svt", 0, 2)
            skill = _integer(item.get("skill"), "skill", 0, 2)
            target = _laplace_target(options)
            member = roster[svt] if svt < len(roster) else None
            meta = (
                catalog.get_by_sn(str(member.get("svtId")))
                if catalog is not None and isinstance(member, Mapping)
                else None
            )
            if meta and skill < len(meta.skill_target_kinds):
                if meta.skill_target_kinds[skill] == SkillTargetKind.SELF_OR_PARTY:
                    target = None
            pending.append(
                ServantSkillAction(
                    servant=svt + 1, skill=skill + 1, targets=(target,) if target else ()
                )
            )
        elif kind in ("masterSkill", "master_skill"):
            pending.append(
                MasterSkillAction(
                    skill=_integer(item.get("skill"), "skill", 0, 2) + 1,
                    target=_laplace_target(options),
                )
            )
        elif kind in ("orderChange", "order_change"):
            pending.append(
                OrderChangeAction(
                    starting=_integer(_alias(item, "starting", "svt"), "starting", 0, 2) + 1,
                    sub=_integer(_alias(item, "sub", "target"), "sub", 0, 2) + 1,
                )
            )
        elif kind == "target":
            pending.append(
                TargetEnemyAction(
                    enemy=_integer(_alias(item, "target", "enemy"), "enemy", 0, 2) + 1
                )
            )
        elif kind == "attack":
            nps, leading = [], 0
            for attack in _list(item.get("attacks", []), "attacks"):
                if not isinstance(attack, Mapping):
                    raise PlanParseError("attack entry must be an object")
                if attack.get("isTD") is True:
                    nps.append(_integer(attack.get("svt"), "NP svt", 0, 2) + 1)
                elif not nps:
                    leading += 1
            pending.append(
                AttackAction(nps=tuple(nps), cards_before_np=min(2, leading) if nps else 0)
            )
            grouped.setdefault(wave, []).append(TurnPlan(actions=tuple(pending)))
            pending = []
            wave += 1
        else:
            raise PlanParseError(f"unknown Laplace action: {kind!r}")
    if pending:
        grouped.setdefault(wave, []).append(TurnPlan(actions=tuple(pending)))
    return [WavePlan(turns=tuple(grouped.get(i, []))) for i in range(max(grouped, default=-1) + 1)]
