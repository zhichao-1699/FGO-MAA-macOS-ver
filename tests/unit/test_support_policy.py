"""Contract tests for support filtering and selection transitions."""

import pytest
from pydantic import ValidationError

from fgo_maa.domain.support_policy import (
    ScrollbarState,
    SupportActionKind,
    SupportClass,
    SupportDecision,
    SupportFallbackMode,
    SupportPolicy,
    SupportRowCandidate,
    SupportScreenSnapshot,
    SupportSelectionMode,
    SupportSelectionStateMachine,
    matches_support_policy,
)


def row(**kwargs):
    return SupportRowCandidate(
        row_index=0, click_point=(510, 250), row_box=(48, 160, 1145, 185), **kwargs
    )


def machine(**kwargs):
    return SupportSelectionStateMachine(SupportPolicy(mode="preferred", **kwargs))


@pytest.mark.parametrize(
    ("policy", "candidate", "expected"),
    [
        ({}, {}, True),
        ({"friends_only": True}, {}, False),
        ({"friends_only": True}, {"is_friend": True}, True),
        ({"servants": ("wanted",)}, {}, False),
        ({"servants": ("wanted",)}, {"matched_servant": "other"}, False),
        ({"servants": ("wanted",)}, {"matched_servant": "wanted"}, True),
        (
            {"craft_essences": ("ce",), "mlb_only": True},
            {"matched_ce": "other", "is_mlb": True},
            False,
        ),
        ({"craft_essences": ("ce",), "mlb_only": True}, {"matched_ce": "ce"}, False),
        ({"craft_essences": ("ce",), "mlb_only": True}, {"is_mlb": True}, False),
        ({"craft_essences": ("ce",), "mlb_only": True}, {"matched_ce": "ce", "is_mlb": True}, True),
        ({"mlb_only": True}, {"is_mlb": True}, True),
        ({"mlb_only": True}, {}, False),
        ({"skill_max": (True, False, True)}, {"skills_maxed": (True, False, True)}, True),
        ({"skill_max": (True, False, True)}, {"skills_maxed": (True, True, False)}, False),
        ({"skill_max": (True, True, True)}, {"skills_maxed": (True, False, True)}, False),
        ({"skill_max": (True, True, True)}, {"skills_maxed": (True, True, True)}, True),
    ],
)
def test_matches(policy, candidate, expected):
    assert matches_support_policy(row(**candidate), SupportPolicy(**policy)) is expected


def test_first_and_manual():
    candidate = row()
    snap = SupportScreenSnapshot(rows=(candidate,))
    first = SupportSelectionStateMachine(SupportPolicy(friends_only=True))
    assert first.decide(snap, now=0).row == candidate
    assert first.decide(SupportScreenSnapshot(), now=0).kind == SupportActionKind.FALLBACK_FIRST
    manual = SupportSelectionStateMachine(SupportPolicy(mode=SupportSelectionMode.MANUAL))
    assert manual.decide(snap, now=0) == SupportDecision(
        kind=SupportActionKind.WAIT_MANUAL, reason="manual_mode"
    )


def test_first_matching_row_wins_even_at_bottom():
    state = machine(friends_only=True)
    candidates = (row(), row(is_friend=True), row(is_friend=True, is_mlb=True))
    decision = state.decide(
        SupportScreenSnapshot(rows=candidates, scrollbar=ScrollbarState.BOTTOM), now=0
    )
    assert decision.kind == SupportActionKind.SELECT_ROW
    assert decision.row == candidates[1]
    assert state.swipes_in_current_pass == 0


@pytest.mark.parametrize("scrollbar", [ScrollbarState.TOP, ScrollbarState.MOVED])
def test_swipe_budget(scrollbar):
    state = machine(servants=("wanted",), swipes_per_update=2)
    snap = SupportScreenSnapshot(rows=(row(),), scrollbar=scrollbar)
    for count in (1, 2):
        assert state.decide(snap, now=0).kind == SupportActionKind.SCROLL_DOWN
        assert state.swipes_in_current_pass == count
    decision = state.decide(snap, now=0)
    assert decision.kind == SupportActionKind.REFRESH
    assert decision.reason == "refresh_list"
    assert state.updates_performed == 0


@pytest.mark.parametrize("scrollbar", [ScrollbarState.BOTTOM, ScrollbarState.ABSENT])
def test_early_refresh(scrollbar):
    state = machine()
    decision = state.decide(SupportScreenSnapshot(scrollbar=scrollbar), now=0)
    assert decision.kind == SupportActionKind.REFRESH
    assert decision.reason == "early_refresh"
    assert state.swipes_in_current_pass == 0


@pytest.mark.parametrize("also_all", [True, False])
def test_no_friends_skip_swiping(also_all):
    state = machine(friends_only=True, support_class="caster", also_check_all=also_all)
    decision = state.decide(SupportScreenSnapshot(rows=(row(),)), now=0)
    assert decision.kind == (
        SupportActionKind.SWITCH_CLASS if also_all else SupportActionKind.REFRESH
    )
    assert state.swipes_in_current_pass == 0


def test_no_supports_skips_even_matching_rows():
    state = machine()
    decision = state.decide(SupportScreenSnapshot(rows=(row(),), no_supports_found=True), now=0)
    assert decision.kind == SupportActionKind.REFRESH
    assert state.swipes_in_current_pass == 0


def test_all_pass_and_refresh_confirmation():
    state = machine(also_check_all=True, support_class="caster", swipes_per_update=1)
    snap = SupportScreenSnapshot()
    assert state.decide(snap, now=0).kind == SupportActionKind.SCROLL_DOWN
    decision = state.decide(snap, now=0)
    assert decision.kind == SupportActionKind.SWITCH_CLASS
    assert decision.target_class == SupportClass.ALL
    assert state.on_all_tab and state.swipes_in_current_pass == 0
    assert state.decide(snap, now=0).kind == SupportActionKind.SCROLL_DOWN
    for _ in range(2):
        assert state.decide(snap, now=0).kind == SupportActionKind.REFRESH
        assert state.updates_performed == 0
    state.record_refresh(100)
    assert state.updates_performed == 1
    assert state.swipes_in_current_pass == 0
    assert not state.on_all_tab


@pytest.mark.parametrize("support_class", [SupportClass.ALL, SupportClass.NONE])
def test_no_redundant_all_switch(support_class):
    state = machine(also_check_all=True, support_class=support_class, swipes_per_update=0)
    assert state.decide(SupportScreenSnapshot(), now=0).kind == SupportActionKind.REFRESH


def test_cooldown_and_reset():
    state = machine(swipes_per_update=0)
    snap = SupportScreenSnapshot()
    assert state.refresh_wait_seconds(0) == 0
    state.record_refresh(100)
    assert state.decide(snap, now=103.5).wait_seconds == pytest.approx(6.5)
    assert state.decide(snap, now=112).wait_seconds == 0
    assert state.refresh_wait_seconds(90) == 10
    state.on_all_tab = True
    state.swipes_in_current_pass = 5
    state.reset()
    assert (state.swipes_in_current_pass, state.updates_performed, state.on_all_tab) == (
        0,
        0,
        False,
    )
    assert state.last_refresh_time == 100
    assert state.refresh_wait_seconds(103.5) == pytest.approx(6.5)
    state.reset(reset_cooldown=True)
    assert state.last_refresh_time is None
    assert state.refresh_wait_seconds(103.5) == 0


@pytest.mark.parametrize(
    ("fallback", "kind"),
    [
        (SupportFallbackMode.MANUAL, SupportActionKind.WAIT_MANUAL),
        (SupportFallbackMode.ABORT, SupportActionKind.ABORT),
    ],
)
@pytest.mark.parametrize("max_updates", [0, 1])
def test_exhausted_updates(fallback, kind, max_updates):
    state = machine(swipes_per_update=0, max_updates=max_updates, fallback=fallback)
    for _ in range(max_updates):
        state.record_refresh(100)
    assert state.decide(SupportScreenSnapshot(), now=110).kind == kind


def test_fallback_first_is_disallowed():
    assert "first" not in {m.value for m in SupportFallbackMode}
    with pytest.raises(ValueError):
        SupportFallbackMode("first")


@pytest.mark.parametrize(
    "model",
    [
        SupportPolicy(),
        row(),
        SupportScreenSnapshot(),
        SupportDecision(kind="abort"),
    ],
)
def test_models_frozen(model):
    field = next(iter(type(model).model_fields))
    with pytest.raises(ValidationError):
        setattr(model, field, getattr(model, field))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("swipes_per_update", -1),
        ("swipes_per_update", 31),
        ("max_updates", -1),
        ("max_updates", 31),
        ("refresh_cooldown_sec", -0.1),
        ("refresh_cooldown_sec", 60.1),
        ("skill_max", (True, False)),
    ],
)
def test_policy_constraints(field, value):
    with pytest.raises(ValidationError):
        SupportPolicy(**{field: value})
