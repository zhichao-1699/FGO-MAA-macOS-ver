"""Chaldea conversion contract and malformed-input regression tests."""

import json

import pytest

from fgo_maa.domain.plan import AttackAction, PlanParseError, SkillTarget
from fgo_maa.importers import import_chaldea_config, is_chaldea_format, load_chaldea_json_file


@pytest.mark.parametrize(
    "data",
    [
        {"format": "Chaldea v1"},
        {"source": "LAPLACE"},
        {"laplace": {}},
        {"battle_actions": []},
        {"turns": []},
        {"waves": []},
    ],
)
def test_sniff(data):
    assert is_chaldea_format(data)
    assert not is_chaldea_format({**data, "autoskill_cmd": ""})


@pytest.mark.parametrize("data", [{}, [], None, {"waves": {}}, {"name": "plan"}])
def test_not_chaldea(data):
    assert not is_chaldea_format(data)


def test_structures_and_metadata():
    action = {"type": "noop"}
    plan = import_chaldea_config(
        {
            "title": "daily",
            "description": "note",
            "party": 15,
            "waves": [{"turns": [{"actions": [action]}]}, [[action]]],
        }
    )
    assert (plan.name, plan.notes, plan.party) == ("daily", "note", 15)
    assert plan.waves[0].turns == plan.waves[1].turns
    flat = import_chaldea_config(
        {
            "battle_actions": [
                {"wave": 3, "actions": [action]},
                {"actions": []},
                {"wave": 3, "actions": []},
            ]
        }
    )
    assert [len(w.turns) for w in flat.waves] == [1, 0, 2]
    assert import_chaldea_config({}).name == "unnamed"


@pytest.mark.parametrize("index", range(1, 10))
def test_flat_skill_indices(index):
    plan = import_chaldea_config({"turns": [{"actions": [{"kind": "S", "index": index}]}]})
    action = plan.actions_for(0, 0)[0]
    assert (action.servant, action.skill) == ((index - 1) // 3 + 1, (index - 1) % 3 + 1)


@pytest.mark.parametrize("target", [1, 2, 3, "1", "2", "3", *list(SkillTarget)])
def test_skill_targets(target):
    plan = import_chaldea_config(
        {
            "turns": [
                {
                    "actions": [
                        {"type": "skill", "servant": 1, "skill": 3, "target": target},
                    ]
                }
            ]
        }
    )
    expected = f"servant_{target}" if str(target) in ("1", "2", "3") else target
    assert plan.actions_for(0, 0)[0].targets == (SkillTarget(expected),)


@pytest.mark.parametrize(
    ("aliases", "fields", "expected"),
    [
        (
            ("servant_skill", "skill", "S"),
            {"servant": 2, "skill": 3, "targets": ["transform", "choice_2_a"]},
            {
                "kind": "servant_skill",
                "servant": 2,
                "skill": 3,
                "targets": ["transform", "choice_2_a"],
            },
        ),
        (
            ("master_skill", "master", "M"),
            {"skill": 2, "target": "left"},
            {"kind": "master_skill", "skill": 2, "target": "left"},
        ),
        (
            ("order_change", "swap", "X"),
            {"front": 1, "back": 3},
            {"kind": "order_change", "starting": 1, "sub": 3},
        ),
        (
            ("target_enemy", "enemy", "T"),
            {"target": 2},
            {"kind": "target_enemy", "enemy": 2, "six_enemy_layout": False},
        ),
        (
            ("command_spell", "CS"),
            {"target": "right"},
            {"kind": "command_spell", "spell": 1, "target": "right", "effect": "np_charge"},
        ),
        (
            ("np", "attack", "NP", "A"),
            {"servant": 3, "cards_before_np": 2},
            {"kind": "attack", "nps": [3], "cards_before_np": 2},
        ),
        (("noop", "pass"), {}, {"kind": "noop"}),
    ],
)
def test_action_aliases(aliases, fields, expected):
    for alias in aliases:
        plan = import_chaldea_config({"turns": [{"actions": [{"type": alias, **fields}]}]})
        assert plan.actions_for(0, 0)[0].model_dump(mode="json") == expected


def test_merge_only_adjacent_attacks_and_swap_aliases():
    plan = import_chaldea_config(
        {
            "turns": [
                {
                    "actions": [
                        {"type": "np", "servant": 1, "cards_before_np": 1},
                        {"type": "attack", "nps": [2, 3], "cards_before_np": 2},
                        {"type": "pass"},
                        {"type": "attack"},
                        {"type": "swap", "from": 2, "to": 1},
                        {"type": "swap", "starting": 3, "sub": 2},
                    ]
                }
            ]
        }
    )
    actions = plan.actions_for(0, 0)
    assert len(actions) == 5
    assert actions[0] == AttackAction(nps=(1, 2, 3), cards_before_np=2)
    assert actions[2] == AttackAction()
    assert (actions[3].starting, actions[4].sub) == (2, 2)


@pytest.mark.parametrize("prefix", ["", "default_"])
def test_options(prefix):
    priority = "WQ, WA, WB, Q, A, B, RQ, RA, RB"
    data = {
        f"{prefix}card_priority": priority,
        f"{prefix}card_options": {"rearrange_cards": True},
        "support": {"friends_only": True},
        "extensions": {"custom": [1]},
        "waves": [
            {"turns": [], "card_priority": priority, "card_options": {"brave_chain": "with_np"}}
        ],
    }
    plan = import_chaldea_config(data)
    assert plan.default_card_priority.to_fga_string() == priority
    assert plan.default_card_options.rearrange_cards
    assert plan.support.friends_only
    assert plan.waves[0].card_options.brave_chain == "with_np"
    assert plan.waves[0].card_priority == plan.default_card_priority
    assert plan.extensions == {"custom": [1], "source": "chaldea"}
    assert data["extensions"] == {"custom": [1]}
    assert import_chaldea_config({"extensions": {"source": "custom"}}).extensions == {
        "source": "custom"
    }


@pytest.mark.parametrize(
    "action",
    [
        {"type": "invalid"},
        {"type": "skill", "index": 0},
        {"type": "skill", "index": 10},
        {"type": "skill", "servant": 4, "skill": 1},
        {"type": "skill", "servant": 1, "skill": 0},
        {"type": "M", "skill": 4},
        {"type": "M", "skill": 1, "target": "invalid"},
        {"type": "X", "front": 1, "back": 4},
        {"type": "T", "enemy": 0},
        {"type": "CS", "spell": 0},
        {"type": "np", "nps": [4]},
        {"type": "attack", "cards_before_np": 3},
        {"type": "np", "servant": True},
        {"type": "np", "nps": "1"},
        {"type": "skill", "index": 1, "targets": "left"},
        {"type": "skill", "index": 1, "targets": [None]},
        [],
        None,
    ],
)
def test_invalid_actions(action):
    with pytest.raises(PlanParseError):
        import_chaldea_config({"turns": [{"actions": [action]}]})


@pytest.mark.parametrize(
    "data",
    [
        [],
        None,
        {"party": 0},
        {"party": 16},
        {"party": "1"},
        {"party": True},
        {"turns": [{"wave": 0}]},
        {"turns": [{"wave": 1.5}]},
        {"waves": {}},
        {"turns": [1]},
        {"turns": [{"actions": {}}]},
        {"extensions": []},
        {"card_priority": "B"},
        {"card_options": {"servant_priority": [4]}},
        {"support": {"mode": "invalid"}},
    ],
)
def test_invalid_config(data):
    with pytest.raises(PlanParseError):
        import_chaldea_config(data)


def test_file_loading(tmp_path):
    path = tmp_path / "plan.json"
    path.write_text(json.dumps({"name": "国服", "turns": []}), encoding="utf-8")
    assert load_chaldea_json_file(path).name == "国服"
    for raw in ("{", "[]"):
        path.write_text(raw)
        with pytest.raises(PlanParseError):
            load_chaldea_json_file(path)
    path.write_bytes(b"\xff")
    with pytest.raises(PlanParseError):
        load_chaldea_json_file(path)
    with pytest.raises(PlanParseError):
        load_chaldea_json_file(tmp_path / "missing.json")
