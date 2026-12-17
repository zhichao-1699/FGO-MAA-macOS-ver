"""Offline unit and MaaFramework Tasker replay tests for M1 runner and outer-loop pipeline."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from maa.controller import CustomController
from maa.define import MaaControllerFeatureEnum

from fgo_maa.engine.runner import (
    FgoRunner,
    RunnerConfig,
    crop_template_image,
    default_resource_dirs,
    load_resource_stack,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _make_distinct_pattern(width: int, height: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(20, 235, size=(height, width, 3), dtype=np.uint8)


class _ScriptedReplayController(CustomController):
    """Offline controller that feeds scripted 1280x720 frames to a real MaaFramework Tasker."""

    def __init__(self, frames: list[np.ndarray]) -> None:
        super().__init__()
        self._frames = frames
        self._cursor = 0
        self.clicks: list[tuple[int, int]] = []

    def connect(self) -> bool:
        return True

    def request_uuid(self) -> str:
        return "offline-replay-controller"

    def get_features(self) -> int:
        return int(MaaControllerFeatureEnum.Null)

    def start_app(self, intent: str) -> bool:
        return False

    def stop_app(self, intent: str) -> bool:
        return False

    def screencap(self) -> np.ndarray:
        return self._frames[min(self._cursor, len(self._frames) - 1)].copy()

    def click(self, x: int, y: int) -> bool:
        self.clicks.append((x, y))
        if self._cursor < len(self._frames) - 1:
            self._cursor += 1
        return True

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration: int) -> bool:
        return True

    def touch_down(self, contact: int, x: int, y: int, pressure: int) -> bool:
        return True

    def touch_move(self, contact: int, x: int, y: int, pressure: int) -> bool:
        return True

    def touch_up(self, contact: int) -> bool:
        return True

    def click_key(self, keycode: int) -> bool:
        return False

    def input_text(self, text: str) -> bool:
        return False

    def key_down(self, keycode: int) -> bool:
        return False

    def key_up(self, keycode: int) -> bool:
        return False


def test_real_resource_stack_loads_outer_loop_nodes() -> None:
    dirs = default_resource_dirs(PROJECT_ROOT, server="cn")
    res = load_resource_stack(dirs)
    nodes = set(res.node_list)
    for required in (
        "OuterLoop_Start",
        "Support_SelectFirst",
        "Party_StartQuest",
        "Battle_ClickAttack",
        "Battle_SelectTempCards",
        "Result_DropsNext",
        "Result_RepeatQuest",
        "Refill_DetectedStop",
        "OuterLoop_Stop",
    ):
        assert required in nodes


def test_crop_template_image_roundtrip_and_bounds(tmp_path: Path) -> None:
    src = tmp_path / "scene.png"
    dst = tmp_path / "tpl.png"
    img = _make_distinct_pattern(1280, 720, seed=7)
    cv2.imwrite(str(src), img)

    w, h = crop_template_image(src, 100, 200, 80, 50, dst)
    assert (w, h) == (80, 50)
    cropped = cv2.imread(str(dst), cv2.IMREAD_COLOR)
    assert cropped is not None
    assert cropped.shape == (50, 80, 3)
    assert np.array_equal(cropped, img[200:250, 100:180])

    with pytest.raises(ValueError, match="out of bounds"):
        crop_template_image(src, 1250, 700, 80, 50, dst)


def test_offline_tasker_replays_battle_and_stops_at_max_runs(tmp_path: Path) -> None:
    """End-to-end MaaFramework Tasker test using synthetic templates overlay."""
    overlay_dir = tmp_path / "overlay"
    outer_img_dir = overlay_dir / "image" / "outer"
    outer_img_dir.mkdir(parents=True)

    attack_tpl = _make_distinct_pattern(120, 90, seed=101)
    back_tpl = _make_distinct_pattern(100, 70, seed=102)
    repeat_tpl = _make_distinct_pattern(160, 60, seed=103)

    cv2.imwrite(str(outer_img_dir / "battle_attack.png"), attack_tpl)
    cv2.imwrite(str(outer_img_dir / "battle_card_back.png"), back_tpl)
    cv2.imwrite(str(outer_img_dir / "repeat_quest.png"), repeat_tpl)

    # Frame 0: Battle Idle (Attack button inside ROI [1020, 510, 250, 200])
    f_idle = np.full((720, 1280, 3), 25, dtype=np.uint8)
    f_idle[550:640, 1080:1200] = attack_tpl

    # Frame 1..3: Card Screen (Back button inside ROI [1080, 580, 200, 140])
    f_cards = np.full((720, 1280, 3), 40, dtype=np.uint8)
    f_cards[610:680, 1130:1230] = back_tpl

    # Frame 4: Repeat Quest dialog (Repeat button inside ROI [640, 480, 420, 160])
    f_repeat = np.full((720, 1280, 3), 55, dtype=np.uint8)
    f_repeat[520:580, 760:920] = repeat_tpl

    # 1 click on Attack advances 0->1; 3 card clicks advance 1->2->3->4 (Repeat screen).
    ctrl = _ScriptedReplayController([f_idle, f_cards, f_cards, f_cards, f_repeat])
    assert ctrl.post_connection().wait().succeeded

    base_dir = PROJECT_ROOT / "assets" / "resource" / "base"
    runner = FgoRunner(
        RunnerConfig(
            resource_dirs=(base_dir, overlay_dir),
            log_dir=tmp_path / "logs",
            save_draw=False,
            save_on_error=False,
            max_runs=1,
            extra_override={
                "Battle_ClickAttack": {"post_delay": 10},
                "Battle_SelectTempCards": {"post_delay": 10},
                "Result_RepeatQuest": {"post_delay": 10},
            },
        ),
        controller=ctrl,
    )
    ok = runner.run_task(entry="OuterLoop_Start")
    assert ok is True
    assert runner.stats.turns_played == 1
    assert runner.stats.completed_runs == 1
    assert "max_runs" in runner.stats.stop_reason
    # 1 click on Attack + 3 clicks on cards; Repeat is NOT clicked when max_runs=1 is reached.
    assert len(ctrl.clicks) == 4
