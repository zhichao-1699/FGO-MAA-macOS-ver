"""Offline refill decisions and guard integration, including captured game frames."""

from pathlib import Path

import cv2
import numpy as np
import pytest
from pydantic import ValidationError

from fgo_maa.domain.refill_policy import (
    AppleKind,
    RefillActionKind,
    RefillPolicy,
    RefillScreenObservation,
    RefillStateMachine,
    VisibleAppleOption,
)
from fgo_maa.engine.telemetry import DropItemRecord
from fgo_maa.hooks.events import HookEvent, HookEventType, LifecycleHook
from fgo_maa.hooks.guards import (
    BOND_SLOT_CENTERS_X_720P,
    BondGuardConfig,
    BondGuardHook,
    DropStopConfig,
    DropStopHook,
    DropStopTarget,
    StuckWatchdog,
    StuckWatchdogConfig,
    count_drop_matches,
    detect_max_bond_slots,
)

ROOT = Path(__file__).resolve().parents[2]


def option(kind, available=True):
    return VisibleAppleOption(kind=kind, click_point=(100, 200), available=available)


def test_refill_disabled_and_gold():
    obs = RefillScreenObservation(visible_options=(option(AppleKind.GOLD),))
    assert RefillStateMachine(RefillPolicy()).decide(obs).reason == "refill_disabled"
    machine = RefillStateMachine(RefillPolicy(enabled=True))
    result = machine.decide(obs)
    assert result.kind == RefillActionKind.SELECT_APPLE
    assert result.apple == obs.visible_options[0]
    assert machine.apples_used == 0  # Only confirmed refills consume quota.


@pytest.mark.parametrize("fallback", [True, False])
def test_refill_fallback(fallback):
    machine = RefillStateMachine(
        RefillPolicy(
            enabled=True,
            preferred_apples=(AppleKind.GOLD, AppleKind.SILVER),
            allow_fallback=fallback,
        )
    )
    obs = RefillScreenObservation(
        visible_options=(
            option(AppleKind.GOLD, False),
            option(AppleKind.SILVER),
        )
    )
    result = machine.decide(obs)
    if fallback:
        assert result.apple.kind == AppleKind.SILVER
    else:
        assert result.reason == "no_available_apples"


@pytest.mark.parametrize("kind", [AppleKind.BRONZE, AppleKind.COBALT])
def test_refill_scroll_priority_and_limit(kind):
    machine = RefillStateMachine(
        RefillPolicy(
            enabled=True,
            preferred_apples=(kind, AppleKind.GOLD),
            max_scrolls=2,
        )
    )
    obs = RefillScreenObservation(visible_options=(option(AppleKind.GOLD),))
    assert machine.decide(obs).reason == f"search_{kind.value}"
    assert machine.decide(obs).kind == RefillActionKind.SCROLL_DOWN
    assert machine.scrolls_in_dialog == 2
    assert machine.decide(obs).apple.kind == AppleKind.GOLD
    machine.reset_dialog()
    assert machine.scrolls_in_dialog == 0
    assert (
        machine.decide(
            RefillScreenObservation(
                visible_options=(option(kind),),
                scrolled_to_bottom=True,
            )
        ).apple.kind
        == kind
    )
    assert machine.decide(RefillScreenObservation(scrolled_to_bottom=True)).kind == "stop"


def test_refill_cyclic_bidirectional_scroll_and_drop_recovery():
    """Supports scrolling back up when lower-list preferred apple is empty and cycling back
    when a higher-priority apple is later dropped by a quest or mission."""
    machine = RefillStateMachine(
        RefillPolicy(
            enabled=True,
            preferred_apples=(AppleKind.BRONZE, AppleKind.GOLD),
            max_scrolls=1,
        )
    )
    top_gold_only = RefillScreenObservation(visible_options=(option(AppleKind.GOLD, True),))
    bottom_bronze_empty = RefillScreenObservation(
        visible_options=(option(AppleKind.BRONZE, False),),
        scrolled_to_bottom=True,
    )
    # 1. Dialog opens at top (Gold visible, Bronze hidden) -> scroll down to check Bronze
    d1 = machine.decide(top_gold_only)
    assert d1.kind == RefillActionKind.SCROLL_DOWN
    # 2. At bottom: Bronze is 0-stock, Gold scrolled off top -> scroll back UP to Gold!
    d2 = machine.decide(bottom_bronze_empty)
    assert d2.kind == RefillActionKind.SCROLL_UP and d2.reason == "return_to_gold"
    # 3. Back at top: select Gold and record consumption
    d3 = machine.decide(top_gold_only)
    assert d3.kind == RefillActionKind.SELECT_APPLE and d3.apple.kind == AppleKind.GOLD
    machine.record_refill_used()

    # 4. Next refill after quest drops a Bronze apple: cycles back to Bronze first!
    assert machine.decide(top_gold_only).kind == RefillActionKind.SCROLL_DOWN
    bottom_bronze_dropped = RefillScreenObservation(
        visible_options=(option(AppleKind.BRONZE, True),),
        scrolled_to_bottom=True,
    )
    d4 = machine.decide(bottom_bronze_dropped)
    assert d4.kind == RefillActionKind.SELECT_APPLE and d4.apple.kind == AppleKind.BRONZE
    machine.record_refill_used()

    # 5. Next refill when BOTH Gold and Bronze are 0-stock -> stops cleanly
    top_gold_empty = RefillScreenObservation(visible_options=(option(AppleKind.GOLD, False),))
    assert machine.decide(top_gold_empty).kind == RefillActionKind.SCROLL_DOWN
    d5 = machine.decide(bottom_bronze_empty)
    assert d5.kind == RefillActionKind.STOP and d5.reason == "no_available_apples"


@pytest.mark.parametrize("authorized", [True, False])
def test_quartz_lock(authorized):
    machine = RefillStateMachine(
        RefillPolicy(
            enabled=True,
            preferred_apples=(AppleKind.SAINT_QUARTZ,),
            allow_saint_quartz=authorized,
        )
    )
    result = machine.decide(
        RefillScreenObservation(
            visible_options=(option(AppleKind.SAINT_QUARTZ),),
        )
    )
    assert result.kind == ("select_apple" if authorized else "stop")
    if not authorized:
        assert result.reason == "no_allowed_apples"


def test_refill_order_quota_and_reset():
    machine = RefillStateMachine(
        RefillPolicy(
            enabled=True,
            preferred_apples=(AppleKind.SAINT_QUARTZ, AppleKind.GOLD, AppleKind.GOLD),
            allow_fallback=False,
            max_apples=1,
        )
    )
    assert machine.allowed_apple_order() == (AppleKind.GOLD,)
    machine.decide(RefillScreenObservation())
    machine.record_refill_used()
    machine.reset_dialog()
    assert (machine.apples_used, machine.scrolls_in_dialog) == (1, 0)
    assert machine.decide(RefillScreenObservation()).reason == "max_apples_reached"
    unlimited = RefillStateMachine(RefillPolicy(enabled=True, max_scrolls=0))
    for _ in range(1001):
        unlimited.record_refill_used()
    assert (
        unlimited.decide(
            RefillScreenObservation(
                visible_options=(option(AppleKind.GOLD),),
            )
        ).kind
        == "select_apple"
    )
    assert unlimited.decide(RefillScreenObservation()).reason == "no_available_apples"


@pytest.fixture
def template():
    return np.random.default_rng(42).integers(0, 256, (24, 30, 3), dtype=np.uint8)


@pytest.fixture
def frame():
    return np.zeros((720, 1280, 3), dtype=np.uint8)


def test_bond_synthetic_and_events(frame, template):
    for slot in (1, 3):
        x = BOND_SLOT_CENTERS_X_720P[slot - 1]
        frame[490:514, x : x + 30] = template
    assert detect_max_bond_slots(frame, template) == (1, 3)
    hook = BondGuardHook(BondGuardConfig(ignore_slots=(1,)), bond_max_template=template)
    assert isinstance(hook, LifecycleHook)
    hook.on_event(HookEvent(event_type=HookEventType.RUN_COMPLETED, payload={"bond_frame": frame}))
    assert hook.triggered_slots == (3,)
    assert hook.stop_requested and "3" in hook.stop_reason
    hook.inspect_bond_frame(np.zeros_like(frame))
    assert hook.stop_requested  # Stop remains latched until a new session.
    hook.on_event(HookEvent(event_type=HookEventType.SESSION_START))
    assert not hook.stop_requested and hook.triggered_slots == () and hook.stop_reason == ""
    disabled = BondGuardHook(BondGuardConfig(enabled=False), bond_max_template=template)
    assert disabled.inspect_bond_frame(frame) == ()
    assert not disabled.stop_requested
    assert detect_max_bond_slots(frame, None) == ()
    assert detect_max_bond_slots(frame, np.zeros_like(template)) == ()


@pytest.mark.parametrize(
    "bad", [np.zeros((10, 10, 3)), np.zeros((720, 1280)), np.zeros((0, 1280, 3))]
)
def test_bond_invalid_frame(bad):
    with pytest.raises(ValueError):
        detect_max_bond_slots(bad, None)


def read_fixture(relative):
    path = ROOT / "tests/fixtures" / relative
    if not path.exists():
        pytest.skip(f"Fixture unavailable: {relative}")
    result = cv2.imread(str(path))
    assert result is not None
    return result


def test_real_bond():
    frame = read_fixture("result_bond/result_bond_01.png")
    outer = ROOT / "assets/resource/server/cn/image/outer"
    hook = BondGuardHook.from_outer_dir(outer, BondGuardConfig())
    assert hook.bond_max_template is not None
    assert hook.inspect_bond_frame(frame) == (1,)
    assert hook.stop_requested
    ignored = BondGuardHook.from_outer_dir(outer, BondGuardConfig(ignore_slots=(1,)))
    assert ignored.inspect_bond_frame(frame) == ()
    assert not ignored.stop_requested
    assert BondGuardHook.from_outer_dir(None, BondGuardConfig()).inspect_bond_frame(frame) == ()


def test_drop_nms_and_frame_count(frame, template):
    for x, y in ((140, 100), (240, 100), (140, 210)):
        frame[y : y + 24, x : x + 30] = template
    frame[600:624, 140:170] = template  # Outside the drop search ROI.
    assert count_drop_matches(frame, template) == 3
    assert count_drop_matches(frame, template, min_distance=150) == 1
    assert count_drop_matches(frame, template, search_roi=(0, 0, 10, 10)) == 0
    hook = DropStopHook(
        DropStopConfig(targets=(DropStopTarget(name="bone", target_count=5),)),
        templates={"bone": template},
    )
    assert isinstance(hook, LifecycleHook)
    assert hook.inspect_drops_frame(frame) == (DropItemRecord(item_name="bone", count=3),)
    assert not hook.stop_requested
    hook.inspect_drops_frame(frame)
    assert hook.stop_requested and hook.counts == {"bone": 6}


@pytest.mark.parametrize("all_required", [False, True])
def test_drop_events_and_reset(all_required):
    hook = DropStopHook(
        DropStopConfig(
            targets=(DropStopTarget(name="bone", target_count=2), DropStopTarget(name="dust")),
            stop_when_all_reached=all_required,
        )
    )
    hook.on_event(
        HookEvent(
            event_type=HookEventType.DROPS_OBSERVED,
            payload={
                "drops": [
                    {"item_name": "bone", "count": 1},
                    ("bone", 1),
                    DropItemRecord(item_name="untracked", count=10),
                ]
            },
        )
    )
    assert hook.stop_requested is not all_required
    hook.on_event(
        HookEvent(
            event_type=HookEventType.DROPS_OBSERVED,
            payload={"drops": [DropItemRecord(item_name="dust")]},
        )
    )
    assert hook.stop_requested and hook.stop_reason
    hook.on_event(HookEvent(event_type=HookEventType.SESSION_START))
    assert hook.counts == {"bone": 0, "dust": 0}
    assert not hook.stop_requested and hook.stop_reason == ""


def test_drop_disabled_missing_and_empty(frame):
    for config in (
        DropStopConfig(),
        DropStopConfig(stop_when_all_reached=True),
        DropStopConfig(enabled=False, targets=(DropStopTarget(name="bone"),)),
        DropStopConfig(targets=(DropStopTarget(name="bone"),)),
    ):
        hook = DropStopHook(config)
        assert hook.inspect_drops_frame(frame) == ()
        assert not hook.stop_requested
    hook = DropStopHook(DropStopConfig(enabled=False, targets=(DropStopTarget(name="bone"),)))
    hook.on_event(
        HookEvent(event_type=HookEventType.DROPS_OBSERVED, payload={"drops": [("bone", 5)]})
    )
    assert hook.counts == {"bone": 0} and not hook.stop_requested


def test_real_bone_count():
    frame = read_fixture("drops/drops_01.png")
    # Fixed crop of the bone icon; excludes its card border and quantity area.
    template = frame[106:190, 315:389].copy()
    assert count_drop_matches(frame, template) == 1
    hook = DropStopHook(
        DropStopConfig(targets=(DropStopTarget(name="凶骨"),)), templates={"凶骨": template}
    )
    assert hook.inspect_drops_frame(frame) == (DropItemRecord(item_name="凶骨"),)
    assert hook.stop_requested


def test_watchdog_timing_and_evidence(tmp_path, frame):
    watchdog = StuckWatchdog(StuckWatchdogConfig(stuck_dir=tmp_path, stuck_timeout_sec=10))
    assert not watchdog.check(frame, now=0).is_stuck
    result = watchdog.check(frame, now=9)
    assert not result.is_stuck and result.stagnant_seconds == 9
    result = watchdog.check(frame, now=10, label="battle")
    assert result.is_stuck and result.saved_path == tmp_path / "battle_10.png"
    assert np.array_equal(cv2.imread(str(result.saved_path)), frame)
    assert not watchdog.check(frame, now=11).is_stuck
    assert len(list(tmp_path.iterdir())) == 1
    assert watchdog.check(frame, now=20).is_stuck
    watchdog.reset()
    assert not watchdog.check(frame, now=100).is_stuck


def test_watchdog_changes_disabled_and_clock(tmp_path, frame):
    watchdog = StuckWatchdog(StuckWatchdogConfig(stuck_dir=tmp_path, stuck_timeout_sec=10))
    for now, intensity in ((0, 0), (9, 10), (18, 20), (27, 30)):
        result = watchdog.check(np.full_like(frame, intensity), now=now)
        assert not result.is_stuck and result.stagnant_seconds == 0
    assert watchdog.check(np.full_like(frame, 30), now=20).stagnant_seconds == 0
    assert not watchdog.check(np.full_like(frame, 30), now=36).is_stuck
    assert watchdog.check(np.full_like(frame, 30), now=37).is_stuck
    disabled = StuckWatchdog(StuckWatchdogConfig(enabled=False, stuck_dir=tmp_path / "disabled"))
    disabled.check(frame, now=0)
    assert not disabled.check(frame, now=1000).is_stuck
    assert not (tmp_path / "disabled").exists()
    zero = StuckWatchdog(StuckWatchdogConfig(diff_threshold=0, stuck_dir=tmp_path))
    zero.check(frame, now=0)
    assert not zero.check(frame, now=1000).is_stuck


@pytest.mark.parametrize(
    "model,kwargs",
    [
        (RefillPolicy, {"max_apples": -1}),
        (RefillPolicy, {"max_scrolls": 7}),
        (BondGuardConfig, {"ignore_slots": (0,)}),
        (BondGuardConfig, {"ignore_slots": (6,)}),
        (DropStopTarget, {"name": "  "}),
        (DropStopTarget, {"name": "bone", "target_count": 0}),
        (StuckWatchdogConfig, {"stuck_timeout_sec": 0}),
    ],
)
def test_config_validation(model, kwargs):
    with pytest.raises(ValidationError):
        model(**kwargs)


def test_frozen_policy():
    with pytest.raises(ValidationError):
        RefillPolicy().enabled = True
