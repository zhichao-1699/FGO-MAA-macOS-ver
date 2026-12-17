"""Import FGA compact commands and exported JSON configurations."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from fgo_maa.domain.plan import (
    AttackAction,
    BattlePlan,
    CardPriorityRule,
    CommandSpellAction,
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
    try:
        return BattlePlan(
            name=data.get("autoskill_name", "unnamed"),
            notes=data.get("autoskill_notes", ""),
            party=None if party == -1 else party + 1,
            waves=tuple(waves),
            default_card_priority=default_priority,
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
