"""Unit and integration tests for M4.6 Batch 2 (toggles, outer fixes, launcher, skill confirm)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from fgo_maa.agent.battle_actions import (
    BattleCoords720p,
    BattleSession,
    FgoM2BattleTurnAction,
    detect_skill_confirm_dialog,
    find_skill_confirm_setting_toggle,
)
from fgo_maa.cli import build_parser, main
from fgo_maa.controllers.launcher import (
    LaunchConfig,
    advance_boot_to_home,
    classify_boot_screen,
)
from fgo_maa.domain.plan import AttackAction, BattlePlan, ServantSkillAction, TurnPlan, WavePlan
from fgo_maa.engine.runner import (
    LAST_PLAYED_QUEST_CARD_720P,
    REPEAT_CLOSE_BUTTON_720P,
    RunStats,
    _M1RepeatQuotaAction,
    _M46FirstClearDoneAction,
    default_resource_dirs,
    load_resource_stack,
)
from fgo_maa.engine.telemetry import TelemetryStore
from fgo_maa.hooks import HookBus, HookEvent, HookEventType, TelemetryHook
from fgo_maa.hooks.teapot import TeapotHook, ToggleMode, detect_item_toggle
from fgo_maa.vision.ocr import OcrBox

PROJECT_ROOT = Path(__file__).resolve().parents[2]
OUTER_DIR = PROJECT_ROOT / "assets/resource/server/cn/image/outer"
FIXTURES_DIR = PROJECT_ROOT / "tests/fixtures"


class _FakeJob:
    def __init__(self, succeeded: bool = True) -> None:
        self.succeeded = succeeded

    def wait(self) -> _FakeJob:
        return self


class _FakeController:
    def __init__(self, frames: list[np.ndarray] | None = None) -> None:
        self.clicks: list[tuple[int, int]] = []
        self._frames = list(frames or [np.zeros((720, 1280, 3), dtype=np.uint8)])
        self._idx = 0
        self.cached_image: np.ndarray | None = self._frames[0]

    def post_click(self, x: int, y: int) -> _FakeJob:
        self.clicks.append((int(x), int(y)))
        return _FakeJob(True)

    def post_screencap(self) -> _FakeJob:
        if self._frames:
            self.cached_image = self._frames[min(self._idx, len(self._frames) - 1)]
            self._idx += 1
        return _FakeJob(True)


class _FakeContext:
    def __init__(self, ctrl: _FakeController) -> None:
        self.tasker = SimpleNamespace(controller=ctrl)
        self.overridden: list[tuple[str, list[str]]] = []

    def override_next(self, node_name: str, next_list: list[str]) -> bool:
        self.overridden.append((node_name, list(next_list)))
        return True

    def run_recognition(self, node_name: str, img: np.ndarray):
        return SimpleNamespace(hit=True)


class _MockOcr:
    def __init__(self, responses: list[tuple[OcrBox, ...]]) -> None:
        self._responses = list(responses)
        self._i = 0

    def recognize(self, image_bgr: np.ndarray) -> tuple[OcrBox, ...]:
        if not self._responses:
            return ()
        out = self._responses[min(self._i, len(self._responses) - 1)]
        self._i += 1
        return out


# ---------------------------------------------------------------------------
# 1. BUG-03 + BUG-08 + REQ-09: Teapot & Storm Pod carousel + Repeat dual toggles
# ---------------------------------------------------------------------------


@pytest.mark.skipif(
    not (FIXTURES_DIR / "repeat/repeat_quest_teapot_01.png").is_file()
    or not (FIXTURES_DIR / "party/party_01.png").is_file(),
    reason="Real repeat/party fixtures unavailable",
)
def test_real_party_and_repeat_dual_toggle_detection() -> None:
    party_tp = cv2.imread(str(FIXTURES_DIR / "party/party_01.png"))
    repeat_img = cv2.imread(str(FIXTURES_DIR / "repeat/repeat_quest_teapot_01.png"))
    assert party_tp is not None and repeat_img is not None

    hook = TeapotHook.from_outer_dir(
        OUTER_DIR,
        teapot_mode=ToggleMode.ON,
        storm_pod_mode=ToggleMode.OFF,
        max_teapots=1,
    )
    # On party_01.png, teapot icon is visible and OFF; storm pod is NOT visible.
    det_tp = detect_item_toggle(
        party_tp,
        search_roi=(640, 635, 320, 85),
        icon_template=hook.teapot_icon_template,
        on_template=hook.on_template,
        off_template=hook.off_template,
    )
    det_st = detect_item_toggle(
        party_tp,
        search_roi=(640, 635, 320, 85),
        icon_template=hook.storm_pod_icon_template,
        on_template=hook.on_template,
        off_template=hook.off_template,
    )
    assert det_tp.found and det_tp.is_on is False
    assert not det_st.found

    # On repeat_quest_teapot_01.png, BOTH storm pod (ON) and teapot (OFF) are detected!
    clicks: list[tuple[int, int]] = []
    res = hook.ensure_repeat_toggles(
        repeat_img, click_fn=lambda x, y: (clicks.append((x, y)) or True)
    )
    assert res == {"teapot": True, "storm_pod": False}
    # Clicked storm pod (to turn OFF) and teapot (to turn ON)
    assert len(clicks) == 2
    assert clicks[0][0] < 640  # left toggle = storm pod
    assert clicks[1][0] > 700  # right toggle = teapot


def test_party_carousel_waits_for_teapot_frame_and_avoids_bug08() -> None:
    """Party slot showing Storm Pod (ON) must wait for Teapot frame instead of false ON."""
    party_tp = FIXTURES_DIR / "party/party_01.png"
    if not party_tp.is_file():
        pytest.skip("Real party fixture unavailable")
    frame_tp = cv2.imread(str(party_tp))
    assert frame_tp is not None
    # Create a frame where bottom slot does NOT contain the teapot icon.
    frame_other = frame_tp.copy()
    frame_other[635:720, 640:960] = 0

    hook = TeapotHook.from_outer_dir(OUTER_DIR, teapot_mode=ToggleMode.ON, max_teapots=1)
    # Single-frame check on non-teapot frame must NOT report armed (fixes BUG-08)
    clicks: list[tuple[int, int]] = []
    assert hook.ensure_teapot_state(frame_other, click_fn=lambda x, y: True) is False
    assert hook.current_run_armed is False

    # Carousel polling: frame 1 shows non-teapot, frame 2 flips to teapot (OFF) -> clicks once!
    frames = iter([frame_other, frame_tp])
    now = [0.0]

    def _sleep(sec: float) -> None:
        now[0] += sec

    res = hook.ensure_party_toggles(
        screencap_fn=lambda: next(frames, frame_tp),
        click_fn=lambda x, y: (clicks.append((x, y)) or True),
        sleeper=_sleep,
        clock=lambda: now[0],
    )
    assert res["teapot"] is True
    assert len(clicks) == 1


@pytest.mark.skipif(
    not (FIXTURES_DIR / "party/party_item_dialog_01.png").is_file()
    or not (FIXTURES_DIR / "party/party_01.png").is_file(),
    reason="Real party item dialog fixture unavailable",
)
def test_party_multi_item_dialog_req10_sets_both_and_closes() -> None:
    """REQ-10: Clicking bottom slot opens '道具自动使用设定' popup; configure both and close."""
    party_frame = cv2.imread(str(FIXTURES_DIR / "party/party_01.png"))
    dialog_frame = cv2.imread(str(FIXTURES_DIR / "party/party_item_dialog_01.png"))
    assert party_frame is not None and dialog_frame is not None

    hook = TeapotHook.from_outer_dir(
        OUTER_DIR,
        teapot_mode=ToggleMode.ON,
        storm_pod_mode=ToggleMode.OFF,
        max_teapots=1,
    )
    frames = iter([party_frame, dialog_frame])
    clicks: list[tuple[int, int]] = []
    res = hook.ensure_party_toggles(
        screencap_fn=lambda: next(frames, dialog_frame),
        click_fn=lambda x, y: (clicks.append((x, y)) or True),
        sleeper=lambda _: None,
    )
    assert res == {"teapot": True, "storm_pod": False}
    # 1) click bottom slot to open dialog, 2) toggle storm pod OFF, 3) toggle teapot ON, 4) close
    assert len(clicks) == 4
    assert clicks[-1] == (636, 567)


# ---------------------------------------------------------------------------
# 2. BUG-01 + BUG-04 + BUG-05 + REQ-08: Repeat close, start-on-repeat, first-clear, waves
# ---------------------------------------------------------------------------


def test_repeat_action_start_on_repeat_does_not_overcount_and_closes_on_stop() -> None:
    stats = RunStats()
    ctrl = _FakeController()
    ctx = _FakeContext(ctrl)
    completed_calls: list[tuple[int, bool]] = []

    action = _M1RepeatQuotaAction(
        stats,
        max_runs=1,
        on_run_completed=lambda idx, cont: completed_calls.append((idx, cont)),
        close_repeat_on_stop=True,
        require_battle_turn_to_count=True,
    )
    argv = SimpleNamespace(node_name="Result_RepeatQuest", box=(715, 555, 250, 62))

    # 1) Starting directly on Repeat Quest dialog (turns_played == 0): must NOT count run 1!
    res1 = action.run(ctx, argv)
    assert res1.success is True
    assert stats.completed_runs == 0
    assert completed_calls == []
    assert ctrl.clicks == [(840, 586)]  # clicked Repeat Quest button
    assert ctx.overridden == []

    # 2) Simulate playing 3 battle turns, then hitting Repeat Quest again:
    stats.turns_played = 3
    res2 = action.run(ctx, argv)
    assert res2.success is True
    assert stats.completed_runs == 1
    assert completed_calls == [(1, False)]
    assert ctx.overridden == [("Result_RepeatQuest", ["OuterLoop_Stop"])]
    # REQ-08: clicked Close button to return to quest list!
    assert ctrl.clicks[-1] == REPEAT_CLOSE_BUTTON_720P


def test_first_clear_action_counts_run_and_continues_or_stops() -> None:
    stats = RunStats(turns_played=3)
    ctrl = _FakeController()
    ctx = _FakeContext(ctrl)
    action = _M46FirstClearDoneAction(
        stats,
        max_runs=2,
        auto_enter_last_quest=True,
    )
    argv = SimpleNamespace(node_name="Result_FirstClearBackToMenu", box=(622, 118, 102, 30))

    # Run 1 of 2: clicks top '上次执行' quest card and routes to OuterLoop_Start
    res1 = action.run(ctx, argv)
    assert res1.success is True
    assert stats.completed_runs == 1
    assert ctrl.clicks == [LAST_PLAYED_QUEST_CARD_720P]
    assert ctx.overridden == [("Result_FirstClearBackToMenu", ["OuterLoop_Start"])]

    # Run 2 of 2: stops cleanly at OuterLoop_Stop
    res2 = action.run(ctx, argv)
    assert res2.success is True
    assert stats.completed_runs == 2
    assert ctx.overridden[-1] == ("Result_FirstClearBackToMenu", ["OuterLoop_Stop"])


def test_telemetry_hook_uses_waves_from_run_completed_payload(tmp_path: Path) -> None:
    with TelemetryStore(tmp_path / "t.db") as store:
        bus = HookBus()
        hook = TelemetryHook(store)
        bus.register(hook)
        bus.emit(HookEvent(event_type=HookEventType.SESSION_START, payload={"plan_name": "p"}))
        sid = hook.active_session_id
        assert sid
        bus.emit(HookEvent(event_type=HookEventType.RUN_START, session_id=sid, run_index=1))
        bus.emit(
            HookEvent(
                event_type=HookEventType.RUN_COMPLETED,
                session_id=sid,
                run_index=1,
                payload={"turns": 3, "waves": 3, "teapot_used": False},
            )
        )
        runs = store.list_runs(sid)
        assert len(runs) == 1
        assert runs[0].waves == 3
        assert runs[0].turns == 3


def test_outer_loop_pipeline_contains_m46_nodes() -> None:
    res = load_resource_stack(default_resource_dirs(PROJECT_ROOT, server="cn"))
    nodes = set(res.node_list)
    assert "QuestList_ClickLastPlayed" in nodes
    assert "Result_FirstClearBackToMenu" in nodes


# ---------------------------------------------------------------------------
# 3. REQ-02: Auto-launcher boot classification & advance loop
# ---------------------------------------------------------------------------


def test_launcher_classify_and_advance_boot_to_home() -> None:
    # 1) Logo/title screen -> tap safe area
    act, pt, _ = classify_boot_screen((OcrBox("TOUCH SCREEN", 520, 610, 240, 30),))
    assert act == "tap" and pt == (640, 560)

    # 2) Resource update confirmation dialog -> click confirm button
    update_boxes = (
        OcrBox("需要下载更新数据 120MB", 420, 260, 440, 40),
        OcrBox("取消", 400, 500, 120, 45),
        OcrBox("确定", 760, 500, 120, 45),
    )
    act2, pt2, cue2 = classify_boot_screen(update_boxes)
    assert act2 == "confirm" and cue2 == "确定" and pt2 == (820, 522)

    # 3) Full-screen CN announcement overlay ('游戏公告') with graphical top-right '×'
    # Must click top-right '×' even if body text mentions home keywords or '更新' tab.
    announcement_boxes = (
        OcrBox("游戏公告", 548, 12, 180, 49),
        OcrBox("【活动】冠位戴冠战与白纸化地球更新", 320, 404, 520, 40),
        OcrBox("公告", 292, 532, 48, 24),
        OcrBox("更新", 760, 532, 48, 24),
    )
    act_ann, pt_ann, cue_ann = classify_boot_screen(announcement_boxes)
    assert act_ann == "confirm" and cue_ann == "游戏公告" and pt_ann == (1244, 34)

    # Sub-announcement dialog with explicit '关闭' text button still clicks that text button
    announcement_close_btn = (
        OcrBox("游戏公告", 548, 12, 180, 49),
        OcrBox("关闭", 590, 620, 100, 40),
    )
    act_ann2, pt_ann2, cue_ann2 = classify_boot_screen(announcement_close_btn)
    assert act_ann2 == "confirm" and cue_ann2 == "关闭" and pt_ann2 == (640, 640)

    # 4) Home/quest screen -> enter home!
    home_boxes = (OcrBox("每日任务", 950, 30, 180, 45), OcrBox("上次执行", 622, 118, 102, 30))
    act3, pt3, cue3 = classify_boot_screen(home_boxes)
    assert act3 == "home" and pt3 is None and cue3 == "每日任务"

    # End-to-end loop with mock OCR: title -> update confirm -> announcement -> home
    ocr = _MockOcr(
        [(OcrBox("FGO", 580, 120, 120, 40),), update_boxes, announcement_boxes, home_boxes]
    )
    clicks: list[tuple[int, int]] = []
    dummy = np.zeros((720, 1280, 3), dtype=np.uint8)
    result = advance_boot_to_home(
        screencap_fn=lambda: dummy,
        click_fn=lambda x, y: (clicks.append((x, y)) or True),
        ocr_engine=ocr,
        config=LaunchConfig(enter_home_timeout_sec=10.0, poll_interval_sec=0.0),
    )
    assert result.entered_home is True
    assert result.taps_sent == 3
    assert result.confirmations_clicked == 2
    assert clicks == [(640, 560), (820, 522), (1244, 34)]


def test_read_bond_screen_slots_and_stale_level_writeback(tmp_path: Path) -> None:
    import cv2

    from fgo_maa.domain.game_data import GameDataCatalog, ServantMetadata
    from fgo_maa.domain.roster import OwnedServantRecord
    from fgo_maa.hooks.guards import read_bond_screen_slots
    from fgo_maa.web.roster_store import RosterStore

    fixture = (
        Path(__file__).resolve().parents[1] / "fixtures" / "result_bond" / "result_bond_01.png"
    )
    if fixture.is_file():
        frame = cv2.imread(str(fixture))
        assert frame is not None
        mock_boxes = (
            OcrBox("一最大值", 144, 492, 86, 30),
            OcrBox("NEXT 387,561", 318, 527, 198, 40),
            OcrBox("NEXT 537", 558, 527, 166, 34),
            OcrBox("NEXT 182,132", 764, 528, 198, 38),
            OcrBox("NEXT 114,494", 986, 527, 198, 38),
        )
        readings = read_bond_screen_slots(frame, ocr_boxes=mock_boxes)
        by_slot = {r.slot: r for r in readings}
        assert by_slot[1].is_max is True and by_slot[1].lit_gem_count == 15
        assert by_slot[2].lit_gem_count == 14 and by_slot[2].next_exp == 387561
        assert by_slot[3].lit_gem_count == 3 and by_slot[3].next_exp == 537
        assert by_slot[4].lit_gem_count == 8 and by_slot[4].next_exp == 182132
        assert by_slot[5].lit_gem_count == 7 and by_slot[5].next_exp == 114494

    # Verify RosterStore.sync_servant_bond_reading overwrites stale bond level + exact bond points
    growth = [
        3000,
        9125,
        15250,
        21375,
        27500,
        310000,
        610000,
        930000,
        1270000,
        1640000,
        2730000,
        3960000,
        5320000,
        6820000,
        8460000,
    ]
    cat = GameDataCatalog(
        servants=(
            ServantMetadata(sn="100100", name="阿尔托莉雅", servant_class="Saber", rarity=5),
        )
    )
    store = RosterStore(tmp_path / "roster.db")
    try:
        store.set_master_metadata({"100100": {"name": "阿尔托莉雅", "bond_growth": growth}})
        # Stale warehouse record says Lv.5, while real battle result shows Lv.7 (gem 8 partial)
        store.upsert_servant(
            OwnedServantRecord(
                sn="100100",
                name="阿尔托莉雅",
                owned=True,
                bond_level=5,
                bond_points=30000,
            )
        )
        updated = store.sync_servant_bond_reading(
            "100100",
            lit_gem_count=8,
            last_gem_full=False,
            next_exp=182132,
            is_max=False,
            catalog=cat,
        )
        assert updated is not None
        assert updated.bond_level == 7
        assert updated.bond_points == growth[7] - 182132
        assert updated.bond_capped is False

        # High-fill gem 3 (91.2% full, NEXT 537 out of 6125) resolves to Lv.2 (not Lv.3!)
        updated_low = store.sync_servant_bond_reading(
            "100100",
            lit_gem_count=3,
            last_gem_full=True,
            next_exp=537,
            is_max=False,
            catalog=cat,
        )
        assert updated_low is not None
        assert updated_low.bond_level == 2
        assert updated_low.bond_points == growth[2] - 537

        # Bond 13->14 (lit_gem_count=14, NEXT 387,561) also updates dreamfire bond_limit >= 14
        updated_high = store.sync_servant_bond_reading(
            "100100",
            lit_gem_count=14,
            last_gem_full=False,
            next_exp=387561,
            is_max=False,
            catalog=cat,
        )
        assert updated_high is not None
        assert updated_high.bond_level == 13
        assert updated_high.bond_limit >= 14
        assert updated_high.bond_points == growth[13] - 387561

        # OCR glitch (next_exp exceeds step span) must NOT corrupt existing record
        glitched = store.sync_servant_bond_reading(
            "100100",
            lit_gem_count=8,
            last_gem_full=False,
            next_exp=99_999_999,
            is_max=False,
            catalog=cat,
        )
        assert glitched is None
        assert store.get_servant("100100", cat).bond_level == 13

        # Max Bond 15 overwrites bond_level=15, bond_capped=True, bond_points=growth[14]
        maxed = store.sync_servant_bond_reading(
            "100100",
            lit_gem_count=15,
            last_gem_full=True,
            next_exp=None,
            is_max=True,
            catalog=cat,
        )
        assert maxed is not None
        assert maxed.bond_level == 15
        assert maxed.bond_limit == 15
        assert maxed.bond_capped is True
        assert maxed.bond_points == growth[14]
    finally:
        store.close()


# ---------------------------------------------------------------------------
# 4. REQ-03: Auto-disable unexpected Skill Confirmation dialog
# ---------------------------------------------------------------------------


def test_auto_disable_skill_confirm_helpers_and_action_flow() -> None:
    confirm_boxes = (
        OcrBox("技能使用", 562, 164, 126, 34),
        OcrBox("取消", 388, 406, 74, 38),
        OcrBox("决定", 814, 406, 76, 38),
    )
    assert detect_skill_confirm_dialog(confirm_boxes) == (425, 425)
    assert detect_skill_confirm_dialog((OcrBox("战斗速度", 900, 50, 120, 30),)) is None

    # Calibrated real CN Battle Menu: single toggle immediately right of 技能使用确认,
    # distinct from neighboring 宝具动画匀速 toggle at x=1110.
    menu_on_boxes = (
        OcrBox("技能使用确认", 706, 364, 150, 34),
        OcrBox("开", 884, 368, 30, 30),
        OcrBox("宝具动画匀速", 934, 364, 150, 34),
        OcrBox("关", 1110, 366, 30, 30),
    )
    assert find_skill_confirm_setting_toggle(menu_on_boxes) == (899, 383)

    # When already OFF ('关'), must return None so we never accidentally re-enable it.
    menu_off_boxes = (
        OcrBox("技能使用确认", 706, 364, 150, 34),
        OcrBox("关", 884, 366, 30, 32),
        OcrBox("宝具动画匀速", 934, 364, 150, 34),
        OcrBox("开", 1110, 366, 30, 30),
    )
    assert find_skill_confirm_setting_toggle(menu_off_boxes) is None

    # Full action flow when auto_disable_skill_confirm=True
    plan = BattlePlan(
        name="t",
        waves=(
            WavePlan(
                turns=(
                    TurnPlan(
                        actions=(
                            ServantSkillAction(servant=1, skill=1),
                            AttackAction(nps=()),
                        )
                    ),
                )
            ),
        ),
    )
    ocr = _MockOcr(
        [
            confirm_boxes,
            menu_on_boxes,
        ]
    )
    session = BattleSession.from_battle_dir(
        plan,
        action_delay_sec=0.0,
        idle_poll_interval_sec=0.0,
        skill_confirmation=False,
        auto_disable_skill_confirm=True,
        ocr_engine=ocr,
        no_speedup_tap=True,
    )
    ctrl = _FakeController()
    ctx = _FakeContext(ctrl)
    turn_action = FgoM2BattleTurnAction(session)
    turn_action._execute_action(ctx, ServantSkillAction(servant=1, skill=1))

    # Expected: skill (1,1) -> cancel -> Battle Menu -> toggle OFF -> close X -> re-tap (1,1)
    assert ctrl.clicks[0] == BattleCoords720p.SERVANT_SKILLS[(1, 1)]
    assert (425, 425) in ctrl.clicks
    assert BattleCoords720p.BATTLE_MENU_BUTTON in ctrl.clicks
    assert (899, 383) in ctrl.clicks
    assert BattleCoords720p.BATTLE_MENU_CLOSE in ctrl.clicks
    assert ctrl.clicks[-1] == BattleCoords720p.SERVANT_SKILLS[(1, 1)]


# ---------------------------------------------------------------------------
# 5. CLI smoke tests for M4.6 flags & subcommands
# ---------------------------------------------------------------------------


def test_cli_m46_flags_and_dry_check(capsys) -> None:
    parser = build_parser()
    args = parser.parse_args(
        [
            "run",
            "--dry-check",
            "--project-root",
            str(PROJECT_ROOT),
            "--fga-cmd",
            "a,#,b,#,c",
            "--support-name",
            "Archetype: Earth",
            "--support-ascension",
            "arcueid_s2",
            "--support-mlb-mode",
            "non_mlb_only",
            "--support-min-level",
            "120",
            "--support-min-np",
            "5",
            "--support-min-class-score",
            "62",
            "--support-min-append",
            "0,10,0,0,10",
            "--stop-on-bond-9",
            "--storm-pod",
            "off",
            "--close-repeat-on-stop",
            "--auto-disable-skill-confirm",
        ]
    )
    assert args.support_name == ["Archetype: Earth"]
    assert args.support_mlb_mode == "non_mlb_only"
    assert args.stop_on_bond_9 is True
    assert args.storm_pod == "off"
    assert args.close_repeat_on_stop is True

    rc = main(
        [
            "run",
            "--dry-check",
            "--project-root",
            str(PROJECT_ROOT),
            "--fga-cmd",
            "a,#,b,#,c",
            "--support-name",
            "Archetype: Earth",
            "--support-mlb-mode",
            "non_mlb_only",
            "--stop-on-bond-9",
            "--storm-pod",
            "off",
        ]
    )
    assert rc == 0
    out = capsys.readouterr().out
    assert "Dry check OK" in out
    assert "bond9=True" in out
    assert "storm_pod=off" in out


def test_support_prefers_friend_when_friends_only_is_false_and_allows_non_friend() -> None:
    from fgo_maa.domain.support_policy import (
        ScrollbarState,
        SupportActionKind,
        SupportFallbackMode,
        SupportPolicy,
        SupportRowCandidate,
        SupportScreenSnapshot,
        SupportSelectionMode,
        SupportSelectionStateMachine,
    )

    policy = SupportPolicy(
        mode=SupportSelectionMode.PREFERRED,
        servant_names=("Archetype: Earth",),
        friends_only=False,
    )
    assert policy.swipes_per_update == 25
    assert policy.max_updates == 5
    assert policy.fallback is SupportFallbackMode.MANUAL
    sm = SupportSelectionStateMachine(policy)

    non_friend = SupportRowCandidate(
        row_index=0,
        click_point=(510, 270),
        row_box=(48, 180, 1145, 185),
        servant_name="Archetype: Earth",
        is_friend=False,
    )
    friend = SupportRowCandidate(
        row_index=1,
        click_point=(510, 470),
        row_box=(48, 380, 1145, 185),
        servant_name="Archetype: Earth",
        is_friend=True,
    )
    # Both match -> prefer friend row even though non-friend appeared first
    dec1 = sm.decide(
        SupportScreenSnapshot(rows=(non_friend, friend), scrollbar=ScrollbarState.TOP),
        now=0.0,
    )
    assert dec1.kind is SupportActionKind.SELECT_ROW
    assert dec1.row == friend

    # Only non-friend matches -> still select non-friend without blocking
    dec2 = sm.decide(
        SupportScreenSnapshot(rows=(non_friend,), scrollbar=ScrollbarState.TOP),
        now=0.0,
    )
    assert dec2.kind is SupportActionKind.SELECT_ROW
    assert dec2.row == non_friend


def test_row_ocr_fields_handles_merged_prefix_and_slash_level() -> None:
    from fgo_maa.vision.support_scanner import _row_ocr_fields

    anchor_y = 368
    boxes = (
        OcrBox("3期120/120", 74, 356, 133, 40),
        OcrBox("从者U-奥尔加玛丽", 250, 451, 274, 29),
        OcrBox("宝具 空想具现化 級5", 248, 488, 306, 26),
        OcrBox("+62", 1020, 505, 50, 26),
    )
    fields = _row_ocr_fields(boxes, anchor_y)
    assert fields["servant_level"] == 120
    assert fields["servant_name"] == "U-奥尔加玛丽"
    assert fields["np_level"] == 5
    assert fields["class_score"] == 62


def test_fga_importer_downgrades_legacy_fallback_first_to_manual() -> None:
    from fgo_maa.domain.support_policy import SupportFallbackMode
    from fgo_maa.importers import import_fga_config

    plan = import_fga_config(
        {
            "autoskill_cmd": "a,#,b",
            "support_selection_mode": "preferred",
            "support_fallback": "first",
        }
    )
    assert plan.support is not None
    assert plan.support.fallback is SupportFallbackMode.MANUAL
