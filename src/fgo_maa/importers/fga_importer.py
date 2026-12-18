"""Import FGA compact commands and exported JSON configurations."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from fgo_maa.domain.plan import (
    AdvancedCardOptions,
    AttackAction,
    BattlePlan,
    BraveChainMode,
    CardPriorityRule,
    CommandSpellAction,
    MasterSkillAction,
    NoOpAction,
    OrderChangeAction,
    PlanParseError,
    ServantSkillAction,
    ShuffleMode,
    SkillTarget,
    TargetEnemyAction,
    TurnAction,
    TurnPlan,
    WavePlan,
)
from fgo_maa.domain.support_policy import (
    SupportClass,
    SupportFallbackMode,
    SupportPolicy,
    SupportSelectionMode,
)

_TARGETS: dict[str, SkillTarget] = {
    "1": SkillTarget.SERVANT_1,
    "2": SkillTarget.SERVANT_2,
    "3": SkillTarget.SERVANT_3,
    "7": SkillTarget.LEFT,
    "8": SkillTarget.RIGHT,
    "K": SkillTarget.CHOICE_2_A,
    "U": SkillTarget.CHOICE_2_B,
    "M": SkillTarget.TRANSFORM,
    "[Ch2A]": SkillTarget.CHOICE_2_A,
    "[Ch2B]": SkillTarget.CHOICE_2_B,
    "[Ch3A]": SkillTarget.CHOICE_3_A,
    "[Ch3B]": SkillTarget.CHOICE_3_B,
    "[Ch3C]": SkillTarget.CHOICE_3_C,
}


class _TurnParser:
    def __init__(self, source: str) -> None:
        self.source = source
        self.position = 0

    def error(self, message: str) -> PlanParseError:
        return PlanParseError(f"{message} at offset {self.position} in turn {self.source!r}")

    def target(self) -> SkillTarget | None:
        if self.position == len(self.source):
            return None
        token = self.source[self.position]
        if token == "[":
            end = self.source.find("]", self.position)
            if end == -1:
                raise self.error("unclosed special target '['")
            token = self.source[self.position : end + 1]
            if token not in _TARGETS:
                raise self.error(f"unknown special target {token!r}")
        if token not in _TARGETS:
            return None
        self.position += len(token)
        return _TARGETS[token]

    def targets(self) -> tuple[SkillTarget, ...]:
        if self.source[self.position : self.position + 1] != "(":
            target = self.target()
            return () if target is None else (target,)
        self.position += 1
        targets: list[SkillTarget] = []
        while self.position < len(self.source) and self.source[self.position] != ")":
            target = self.target()
            if target is None:
                raise self.error("invalid multi-target character")
            targets.append(target)
        if self.position == len(self.source):
            raise self.error("unclosed multi-target '('")
        self.position += 1
        return tuple(targets)

    def digit(self, allowed: str, instruction: str) -> int:
        if self.position == len(self.source) or self.source[self.position] not in allowed:
            raise self.error(f"{instruction} requires a digit in {allowed}")
        value = int(self.source[self.position])
        self.position += 1
        return value

    def parse(self) -> TurnPlan:
        actions: list[TurnAction] = []
        while self.position < len(self.source):
            token = self.source[self.position]
            self.position += 1
            action: TurnAction
            if token in "abcdefghi":
                index = ord(token) - ord("a")
                action = ServantSkillAction(
                    servant=index // 3 + 1, skill=index % 3 + 1, targets=self.targets()
                )
            elif token in "jkl":
                action = MasterSkillAction(skill=ord(token) - ord("j") + 1, target=self.target())
            elif token == "o":
                action = CommandSpellAction(target=self.target())
            elif token == "x":
                action = OrderChangeAction(
                    starting=self.digit("123", "x starting"), sub=self.digit("123", "x sub")
                )
            elif token == "t":
                action = TargetEnemyAction(enemy=self.digit("123", "t"))
            elif token in "456":
                action = AttackAction(nps=(int(token) - 3,))
            elif token == "n":
                action = AttackAction(cards_before_np=self.digit("012", "n"))
            elif token == "0":
                action = NoOpAction()
            else:
                raise self.error(f"unknown command character {token!r}")
            if (
                isinstance(action, AttackAction)
                and actions
                and isinstance(actions[-1], AttackAction)
            ):
                actions[-1] = actions[-1].merge(action)
            else:
                actions.append(action)
        return TurnPlan(actions=tuple(actions))


def parse_fga_command(command: str) -> tuple[WavePlan, ...]:
    if not isinstance(command, str):
        raise PlanParseError("FGA command must be a string")
    compact = "".join(command.split())
    return tuple(
        WavePlan(turns=tuple(_TurnParser(turn).parse() for turn in wave.split(",")))
        for wave in compact.split(",#,")
    )


def _parse_fga_support(data: Mapping[str, Any]) -> SupportPolicy | None:
    keys = (
        "support_selection_mode",
        "support_mode",
        "support_class",
        "support_also_check_all",
        "support_servants",
        "support_ces",
        "support_mlb",
        "support_friends_only",
        "support_fallback",
        "support_skill_max",
    )
    if not any(k in data for k in keys):
        return None

    raw_mode = str(data.get("support_selection_mode", data.get("support_mode", "first"))).lower()
    mode_map = {
        "first": SupportSelectionMode.FIRST,
        "preferred": SupportSelectionMode.PREFERRED,
        "manual": SupportSelectionMode.MANUAL,
    }
    if raw_mode not in mode_map:
        raise PlanParseError(f"invalid FGA support_selection_mode: {raw_mode!r}")

    raw_class = str(data.get("support_class", "none")).lower()
    try:
        support_class = SupportClass(raw_class)
    except ValueError as exc:
        raise PlanParseError(f"invalid FGA support_class: {raw_class!r}") from exc

    raw_fallback = str(data.get("support_fallback", "manual")).lower()
    if raw_fallback == "first":
        raw_fallback = "manual"
    try:
        fallback = SupportFallbackMode(raw_fallback)
    except ValueError as exc:
        raise PlanParseError(f"invalid FGA support_fallback: {raw_fallback!r}") from exc

    def _to_names(val: Any) -> tuple[str, ...]:
        if val is None:
            return ()
        if isinstance(val, str):
            return tuple(x.strip() for x in val.split(",") if x.strip())
        if isinstance(val, (list, tuple)):
            return tuple(str(x).strip() for x in val if str(x).strip())
        raise PlanParseError(f"invalid FGA support list value: {val!r}")

    raw_skills = data.get("support_skill_max", (False, False, False))
    if not isinstance(raw_skills, (list, tuple)) or len(raw_skills) != 3:
        raise PlanParseError("support_skill_max must be a 3-element boolean sequence")
    skill_max = (bool(raw_skills[0]), bool(raw_skills[1]), bool(raw_skills[2]))

    return SupportPolicy(
        mode=mode_map[raw_mode],
        support_class=support_class,
        also_check_all=bool(data.get("support_also_check_all", False)),
        servants=_to_names(data.get("support_servants")),
        craft_essences=_to_names(data.get("support_ces")),
        mlb_only=bool(data.get("support_mlb", False)),
        friends_only=bool(data.get("support_friends_only", False)),
        skill_max=skill_max,
        fallback=fallback,
    )


def _parse_fga_card_options(data: Mapping[str, Any]) -> AdvancedCardOptions | None:
    keys = (
        "rearrange_cards",
        "brave_chains",
        "shuffle_cards",
        "use_servant_priority",
        "servant_priority",
        "use_chain_priority",
    )
    if not any(k in data for k in keys):
        return None

    brave_map = {
        "none": BraveChainMode.NONE,
        "withnp": BraveChainMode.WITH_NP,
        "with_np": BraveChainMode.WITH_NP,
        "avoid": BraveChainMode.AVOID,
        "always": BraveChainMode.ALWAYS,
    }
    raw_brave = str(data.get("brave_chains", "none")).lower()
    if raw_brave not in brave_map:
        raise PlanParseError(f"invalid FGA brave_chains: {raw_brave!r}")

    shuffle_map = {
        "none": ShuffleMode.NONE,
        "noeffective": ShuffleMode.NO_EFFECTIVE,
        "no_effective": ShuffleMode.NO_EFFECTIVE,
        "nonpmatching": ShuffleMode.NO_NP_MATCHING,
        "no_np_matching": ShuffleMode.NO_NP_MATCHING,
    }
    raw_shuffle = str(data.get("shuffle_cards", "none")).lower()
    if raw_shuffle not in shuffle_map:
        raise PlanParseError(f"invalid FGA shuffle_cards: {raw_shuffle!r}")

    raw_sp = data.get("servant_priority", (1, 2, 3))
    if isinstance(raw_sp, str):
        sp = tuple(int(tok.strip()) for tok in raw_sp.split(",") if tok.strip())
    elif isinstance(raw_sp, (list, tuple)):
        sp = tuple(int(x) for x in raw_sp)
    else:
        raise PlanParseError(f"invalid servant_priority: {raw_sp!r}")

    return AdvancedCardOptions(
        use_servant_priority=bool(data.get("use_servant_priority", False)),
        servant_priority=sp,
        brave_chain=brave_map[raw_brave],
        use_chain_priority=bool(data.get("use_chain_priority", False)),
        rearrange_cards=bool(data.get("rearrange_cards", False)),
        shuffle_mode=shuffle_map[raw_shuffle],
    )


def import_fga_config(data: Mapping[str, Any]) -> BattlePlan:
    if not isinstance(data, Mapping):
        raise PlanParseError("FGA configuration must be an object")
    party = data.get("party", -1)
    if type(party) is not int or not -1 <= party <= 14:
        raise PlanParseError("FGA party must be an integer from -1 to 14")
    waves = list(parse_fga_command(data.get("autoskill_cmd", "")))
    default_priority = CardPriorityRule()
    if "card_priority" in data:
        raw = data["card_priority"]
        if not isinstance(raw, str):
            raise PlanParseError("FGA card_priority must be a string")
        lines = raw.splitlines()
        if not lines:
            raise PlanParseError("FGA card_priority must not be empty")
        priorities = [CardPriorityRule.from_fga_string(line) for line in lines]
        if len(priorities) == 1:
            default_priority = priorities[0]
        else:
            while len(waves) < len(priorities):
                waves.append(WavePlan())
            for index, priority in enumerate(priorities):
                waves[index] = WavePlan(turns=waves[index].turns, card_priority=priority)
    support_policy = _parse_fga_support(data)
    default_card_options = _parse_fga_card_options(data)
    try:
        return BattlePlan(
            name=data.get("autoskill_name", "unnamed"),
            notes=data.get("autoskill_notes", ""),
            party=None if party == -1 else party + 1,
            waves=tuple(waves),
            default_card_priority=default_priority,
            default_card_options=default_card_options,
            support=support_policy,
        )
    except ValidationError as exc:
        raise PlanParseError(f"invalid FGA configuration: {exc}") from exc


def load_fga_json_file(path: Path) -> BattlePlan:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise PlanParseError(f"cannot read FGA JSON {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise PlanParseError("FGA JSON must have an object at the top level")
    return import_fga_config(data)
