"""Offline contract coverage for the battle plan IR and importers."""

import json
from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from fgo_maa.domain import (
    DEFAULT_CARD_PRIORITY,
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
    TurnPlan,
    WavePlan,
)
from fgo_maa.importers import (
    dump_plan_yaml,
    import_fga_config,
    load_fga_json_file,
    load_plan_yaml,
    parse_fga_command,
    save_plan_yaml,
)

PRIORITY = "WB, WA, WQ, B, A, Q, RB, RA, RQ"
ALTERNATE = "WA, WB, WQ, A, B, Q, RA, RB, RQ"


def test_three_turn_command() -> None:
    waves = parse_fga_command(" a1b c3 j2 k l8 x21 t2 n154 ,#, d2 e f ,#, g h i o1 60 , ")
    assert len(waves) == 3
    assert waves[0].turns[0].actions == (
        ServantSkillAction(servant=1, skill=1, targets=(SkillTarget.SERVANT_1,)),
        ServantSkillAction(servant=1, skill=2),
        ServantSkillAction(servant=1, skill=3, targets=(SkillTarget.SERVANT_3,)),
        MasterSkillAction(skill=1, target=SkillTarget.SERVANT_2),
        MasterSkillAction(skill=2),
        MasterSkillAction(skill=3, target=SkillTarget.RIGHT),
        OrderChangeAction(starting=2, sub=1),
        TargetEnemyAction(enemy=2),
        AttackAction(nps=(2, 1), cards_before_np=1),
    )
    assert waves[1].turns[0].actions == (
        ServantSkillAction(servant=2, skill=1, targets=(SkillTarget.SERVANT_2,)),
        ServantSkillAction(servant=2, skill=2),
        ServantSkillAction(servant=2, skill=3),
    )
    assert waves[2].turns[0].actions == (
        ServantSkillAction(servant=3, skill=1),
        ServantSkillAction(servant=3, skill=2),
        ServantSkillAction(servant=3, skill=3),
        CommandSpellAction(target=SkillTarget.SERVANT_1),
        AttackAction(nps=(3,)),
        NoOpAction(),
    )
    assert waves[2].turns[1] == TurnPlan()


@pytest.mark.parametrize("command", ["", " \n\t", ",#,4", ","])
def test_empty_turns(command: str) -> None:
    assert parse_fga_command(command)[0].turns[0] == TurnPlan()


@pytest.mark.parametrize(
    ("token", "target"),
    [
        ("1", SkillTarget.SERVANT_1),
        ("2", SkillTarget.SERVANT_2),
        ("3", SkillTarget.SERVANT_3),
        ("7", SkillTarget.LEFT),
        ("8", SkillTarget.RIGHT),
        ("K", SkillTarget.CHOICE_2_A),
        ("U", SkillTarget.CHOICE_2_B),
        ("M", SkillTarget.TRANSFORM),
        ("[Ch2A]", SkillTarget.CHOICE_2_A),
        ("[Ch2B]", SkillTarget.CHOICE_2_B),
        ("[Ch3A]", SkillTarget.CHOICE_3_A),
        ("[Ch3B]", SkillTarget.CHOICE_3_B),
        ("[Ch3C]", SkillTarget.CHOICE_3_C),
    ],
)
def test_single_targets(token: str, target: SkillTarget) -> None:
    actions = parse_fga_command(f"a{token}j{token}o{token}")[0].turns[0].actions
    assert actions == (
        ServantSkillAction(servant=1, skill=1, targets=(target,)),
        MasterSkillAction(skill=1, target=target),
        CommandSpellAction(target=target),
    )


def test_multiple_targets() -> None:
    assert parse_fga_command("a(1[Ch2A])d(23)g([Ch3B]1)")[0].turns[0].actions == (
        ServantSkillAction(
            servant=1, skill=1, targets=(SkillTarget.SERVANT_1, SkillTarget.CHOICE_2_A)
        ),
        ServantSkillAction(
            servant=2, skill=1, targets=(SkillTarget.SERVANT_2, SkillTarget.SERVANT_3)
        ),
        ServantSkillAction(
            servant=3, skill=1, targets=(SkillTarget.CHOICE_3_B, SkillTarget.SERVANT_1)
        ),
    )


@pytest.mark.parametrize(
    "command",
    [
        "a[",
        "a(",
        "a(1",
        "a[]",
        "a[Foo]",
        "a(4)",
        "a([Ch3A]",
        "z",
        "#",
        "x",
        "x2",
        "x41",
        "x10",
        "t",
        "t0",
        "t4",
        "n",
        "n3",
        "j(12)",
        "o(1)",
        "a11",
        "[Ch2A]",
        "a)",
        "a(1[Foo])",
        "a(1[",
        None,
        123,
    ],
)
def test_invalid_commands(command: object) -> None:
    with pytest.raises(PlanParseError):
        parse_fga_command(command)  # type: ignore[arg-type]


def test_attack_merging_and_boundaries() -> None:
    assert parse_fga_command("n145n0n26")[0].turns[0].actions == (
        AttackAction(nps=(1, 2, 3), cards_before_np=2),
    )
    assert parse_fga_command("5406,4")[0].turns == (
        TurnPlan(actions=(AttackAction(nps=(2, 1)), NoOpAction(), AttackAction(nps=(3,)))),
        TurnPlan(actions=(AttackAction(nps=(1,)),)),
    )
    assert AttackAction(cards_before_np=1).merge(AttackAction()) == AttackAction(cards_before_np=1)


def test_priority_conversion() -> None:
    rule = CardPriorityRule.from_fga_string(" wb, wa, wq, xb, xa, xq, rb, ra, rq ")
    assert rule.items == DEFAULT_CARD_PRIORITY
    assert rule.to_fga_string() == PRIORITY
    assert CardPriorityRule.from_fga_string(ALTERNATE).to_fga_string() == ALTERNATE


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "B",
        PRIORITY + ",B",
        PRIORITY.replace("WA", "WB"),
        PRIORITY.replace("WB", "NB"),
        PRIORITY.replace("WB", "WWW"),
        PRIORITY.replace("WB", "WZ"),
        None,
    ],
)
def test_invalid_priority(raw: object) -> None:
    with pytest.raises(PlanParseError):
        CardPriorityRule.from_fga_string(raw)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "data",
    [
        {"kind": "servant_skill", "servant": 0, "skill": 1},
        {"kind": "servant_skill", "servant": 1, "skill": 4},
        {"kind": "master_skill", "skill": 0},
        {"kind": "order_change", "starting": 4, "sub": 1},
        {"kind": "order_change", "starting": 1, "sub": 0},
        {"kind": "target_enemy", "enemy": 4},
        {"kind": "attack", "nps": [0]},
        {"kind": "attack", "nps": [4]},
        {"kind": "attack", "cards_before_np": -1},
        {"kind": "attack", "cards_before_np": 3},
        {"kind": "unknown"},
    ],
)
def test_action_validation(data: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        TurnPlan.model_validate({"actions": [data]})


def test_models_are_frozen_and_defaults_are_independent() -> None:
    with pytest.raises(ValidationError):
        BattlePlan().name = "changed"
    with pytest.raises(ValidationError):
        AttackAction().cards_before_np = 1
    with pytest.raises(ValidationError):
        CardPriorityRule(items=DEFAULT_CARD_PRIORITY[:-1])
    with pytest.raises(ValidationError):
        CardPriorityRule(items=(DEFAULT_CARD_PRIORITY[0],) * 9)
    first = BattlePlan()
    first.extensions["key"] = 1
    assert BattlePlan().extensions == {}


@pytest.mark.parametrize(("party", "expected"), [(-1, None), (0, 1), (14, 15)])
def test_fga_json_import(tmp_path: Path, party: int, expected: int | None) -> None:
    data = {
        "autoskill_name": "三回合",
        "autoskill_notes": "说明",
        "autoskill_cmd": "4,#,5",
        "party": party,
        "card_priority": f"{PRIORITY}\n{ALTERNATE}\n{PRIORITY}",
        "future_key": {"ignored": True},
    }
    path = tmp_path / "plan.fga"
    path.write_text(json.dumps(data), encoding="utf-8")
    plan = load_fga_json_file(path)
    assert plan == import_fga_config(data)
    assert (plan.name, plan.notes, plan.party) == ("三回合", "说明", expected)
    assert len(plan.waves) == 3
    assert plan.waves[2].turns == ()
    assert plan.card_priority_for(1).to_fga_string() == ALTERNATE
    assert plan.card_priority_for(2).to_fga_string() == PRIORITY


def test_single_fga_priority_is_default() -> None:
    plan = import_fga_config({"autoskill_cmd": "4,#,5", "card_priority": ALTERNATE})
    assert plan.default_card_priority.to_fga_string() == ALTERNATE
    assert all(wave.card_priority is None for wave in plan.waves)
    assert plan.card_priority_for(1) == plan.default_card_priority
    assert import_fga_config({}).name == "unnamed"


@pytest.mark.parametrize("party", [-2, 15, "1", 1.5, 1.0, True, None])
def test_invalid_fga_party(party: object) -> None:
    with pytest.raises(PlanParseError):
        import_fga_config({"party": party})


@pytest.mark.parametrize(
    "data",
    [
        {"autoskill_name": []},
        {"autoskill_notes": None},
        {"card_priority": []},
        {"card_priority": ""},
        {"autoskill_cmd": None},
    ],
)
def test_invalid_fga_fields(data: dict[str, object]) -> None:
    with pytest.raises(PlanParseError):
        import_fga_config(data)


@pytest.mark.parametrize("source", ["{", "[]", "null", '"string"'])
def test_invalid_json(tmp_path: Path, source: str) -> None:
    path = tmp_path / "invalid.fga"
    path.write_text(source, encoding="utf-8")
    with pytest.raises(PlanParseError):
        load_fga_json_file(path)


def test_yaml_round_trip(tmp_path: Path) -> None:
    plan = BattlePlan(
        name="周回",
        notes="第一行\n第二行",
        party=15,
        waves=parse_fga_command("a(1[Ch2A])j2o3x21t2n1540,#,6"),
        default_card_priority=CardPriorityRule.from_fga_string(ALTERNATE),
        extensions={"茶壶": True, "support": {"ids": [1, None, "雪"], "ratio": 1.5}},
    )
    path = tmp_path / "plan.yaml"
    dumped = dump_plan_yaml(plan)
    assert "周回" in dumped
    save_plan_yaml(plan, path)
    assert path.read_text(encoding="utf-8") == dumped
    assert load_plan_yaml(path) == plan


def test_yaml_shortcuts_and_structured_waves(tmp_path: Path) -> None:
    path = tmp_path / "plan.yaml"
    path.write_text(
        f"fga_command: 'n154,#,6'\ndefault_card_priority: '{ALTERNATE}'\n", encoding="utf-8"
    )
    plan = load_plan_yaml(path)
    assert plan.waves == parse_fga_command("n154,#,6")
    assert plan.default_card_priority.to_fga_string() == ALTERNATE
    path.write_text(
        f"waves:\n  - card_priority: '{ALTERNATE}'\n"
        "    turns:\n      - actions:\n          - kind: attack\n            nps: [2, 1]\n",
        encoding="utf-8",
    )
    plan = load_plan_yaml(path)
    assert plan.actions_for(0, 0) == (AttackAction(nps=(2, 1)),)
    assert plan.card_priority_for(0).to_fga_string() == ALTERNATE
    save_plan_yaml(plan, path)
    assert load_plan_yaml(path) == plan


@pytest.mark.parametrize(
    "source",
    [
        "",
        "[]",
        "[",
        "null",
        "waves: []\nfga_command: ''",
        "fga_command: 42",
        "waves: invalid",
        "waves: [null]",
        "party: 0",
        "party: 16",
        "default_card_priority: B",
        "waves: [{card_priority: B}]",
        "waves: [{turns: [{actions: [{kind: bad}]}]}]",
    ],
)
def test_invalid_yaml(tmp_path: Path, source: str) -> None:
    path = tmp_path / "invalid.yaml"
    path.write_text(source, encoding="utf-8")
    with pytest.raises(PlanParseError):
        load_plan_yaml(path)


@pytest.mark.parametrize("loader", [load_plan_yaml, load_fga_json_file])
def test_missing_and_non_utf8_files(tmp_path: Path, loader: Callable[[Path], BattlePlan]) -> None:
    path = tmp_path / "missing"
    with pytest.raises(PlanParseError):
        loader(path)
    path.write_bytes(b"\xff")
    with pytest.raises(PlanParseError):
        loader(path)


def test_safe_lookups() -> None:
    priority = CardPriorityRule.from_fga_string(ALTERNATE)
    plan = BattlePlan(
        waves=(
            WavePlan(turns=(TurnPlan(actions=(NoOpAction(),)),)),
            WavePlan(card_priority=priority),
        )
    )
    assert plan.actions_for(0, 0) == (NoOpAction(),)
    for wave, turn in [(-1, 0), (0, -1), (2, 0), (0, 1), (1, 0)]:
        assert plan.actions_for(wave, turn) == ()
    for wave in [-1, 0, 2]:
        assert plan.card_priority_for(wave) == plan.default_card_priority
    assert plan.card_priority_for(1) == priority
    assert BattlePlan().actions_for(0, 0) == ()
