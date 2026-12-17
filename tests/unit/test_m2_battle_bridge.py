"""Offline MaaFramework Tasker replay test for the M2 3T battle bridge and CLI validate-plan."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
from maa.controller import CustomController
from maa.define import MaaControllerFeatureEnum

from fgo_maa.agent.battle_actions import BattleCoords720p
from fgo_maa.cli import main as cli_main
from fgo_maa.domain.plan import BattlePlan
from fgo_maa.engine.runner import FgoRunner, RunnerConfig
from fgo_maa.importers import parse_fga_command
from fgo_maa.vision.card_parser import CARD_CENTERS_X_720P

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _make_pattern(width: int, height: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return rng.integers(30, 220, size=(height, width, 3), dtype=np.uint8)


def _make_idle_frame(attack_tpl: np.ndarray, wave_label: str) -> np.ndarray:
    img = np.full((720, 1280, 3), 25, dtype=np.uint8)
    img[550:640, 1080:1200] = attack_tpl
    cv2.putText(
        img,
        wave_label,
        (878, 34),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.9,
        (255, 255, 255),
        2,
        cv2.LINE_AA,
    )
    return img


def _make_cards_frame(back_tpl: np.ndarray, colors_bgr: list[tuple[int, int, int]]) -> np.ndarray:
    img = np.full((720, 1280, 3), 30, dtype=np.uint8)
    img[650:710, 1140:1240] = back_tpl
    for cx, bgr in zip(CARD_CENTERS_X_720P, colors_bgr, strict=True):
        img[520:600, cx - 70 : cx + 70] = bgr
    return img


class _StatefulBattleReplayController(CustomController):
    """Simulates a 2-wave battle transitioning cleanly on Attack and 3 card picks."""

    def __init__(
        self,
        wave1_idle: np.ndarray,
        wave1_cards: np.ndarray,
        wave2_idle: np.ndarray,
        wave2_cards: np.ndarray,
        repeat_frame: np.ndarray,
    ) -> None:
        super().__init__()
        self._frames = {
            "w1_idle": wave1_idle,
            "w1_cards": wave1_cards,
            "w2_idle": wave2_idle,
            "w2_cards": wave2_cards,
            "repeat": repeat_frame,
        }
        self._state = "w1_idle"
        self._cards_clicked = 0
        self.clicks: list[tuple[int, int]] = []

    def connect(self) -> bool:
        return True

    def request_uuid(self) -> str:
        return "m2-offline-replay"

    def get_features(self) -> int:
        return int(MaaControllerFeatureEnum.Null)

    def start_app(self, intent: str) -> bool:
        return False

    def stop_app(self, intent: str) -> bool:
        return False

    def screencap(self) -> np.ndarray:
        return self._frames[self._state].copy()

    def click(self, x: int, y: int) -> bool:
        self.clicks.append((x, y))
        if self._state == "w1_idle" and 1040 <= x <= 1230 and 530 <= y <= 680:
            self._state = "w1_cards"
            self._cards_clicked = 0
        elif self._state == "w1_cards":
            self._cards_clicked += 1
            if self._cards_clicked >= 3:
                self._state = "w2_idle"
        elif self._state == "w2_idle" and 1040 <= x <= 1230 and 530 <= y <= 680:
            self._state = "w2_cards"
            self._cards_clicked = 0
        elif self._state == "w2_cards":
            self._cards_clicked += 1
            if self._cards_clicked >= 3:
                self._state = "repeat"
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


def test_m2_battle_bridge_executes_2wave_plan_offline(tmp_path: Path) -> None:
    overlay = tmp_path / "overlay"
    outer_dir = overlay / "image" / "outer"
    outer_dir.mkdir(parents=True)

    attack_tpl = _make_pattern(120, 90, seed=201)
    back_tpl = _make_pattern(100, 60, seed=202)
    repeat_tpl = _make_pattern(160, 60, seed=203)
    cv2.imwrite(str(outer_dir / "battle_attack.png"), attack_tpl)
    cv2.imwrite(str(outer_dir / "battle_card_back.png"), back_tpl)
    cv2.imwrite(str(outer_dir / "repeat_quest.png"), repeat_tpl)

    # Pure BGR colors: Green (Quick), Blue (Arts), Red (Buster)
    green, blue, red = (0, 220, 0), (220, 0, 0), (0, 0, 220)
    w1_idle = _make_idle_frame(attack_tpl, "1")
    w1_cards = _make_cards_frame(back_tpl, [green, blue, red, green, red])
    w2_idle = _make_idle_frame(attack_tpl, "2")
    w2_cards = _make_cards_frame(back_tpl, [blue, green, blue, red, green])
    repeat_frame = np.full((720, 1280, 3), 50, dtype=np.uint8)
    repeat_frame[555:615, 760:920] = repeat_tpl

    ctrl = _StatefulBattleReplayController(w1_idle, w1_cards, w2_idle, w2_cards, repeat_frame)
    assert ctrl.post_connection().wait().succeeded

    # Wave 1: Servant 3 Skill 1 -> Target 1 + NP 3; Wave 2: NP 1
    plan = BattlePlan(name="offline-2t", waves=parse_fga_command("g16,#,4"))
    runner = FgoRunner(
        RunnerConfig(
            resource_dirs=(PROJECT_ROOT / "assets" / "resource" / "base", overlay),
            log_dir=tmp_path / "logs",
            save_draw=False,
            save_on_error=False,
            max_runs=1,
            plan=plan,
            battle_action_delay_sec=0.0,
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
    assert runner.stats.turns_played == 2
    assert runner.stats.completed_runs == 1

    # Verify Servant 3 Skill 1, Target 1, NP 3 (wave 1), and NP 1 (wave 2) were clicked!
    assert BattleCoords720p.SERVANT_SKILLS[(3, 1)] in ctrl.clicks
    first_target = plan.waves[0].turns[0].actions[0].targets[0]
    assert BattleCoords720p.SKILL_TARGETS[first_target] in ctrl.clicks
    assert BattleCoords720p.NP_CARDS[3] in ctrl.clicks
    assert BattleCoords720p.NP_CARDS[1] in ctrl.clicks
    # Wave 1 cards had Buster in slots 3 & 5 -> slot 3 (640, 515) must be picked after NP 3!
    assert BattleCoords720p.FACE_CARDS[3] in ctrl.clicks


def test_cli_validate_plan_on_example_yaml() -> None:
    rc = cli_main(
        ["validate-plan", "--plan", str(PROJECT_ROOT / "scripts" / "example_3t.yaml")]
    )
    assert rc == 0
    rc_inline = cli_main(["validate-plan", "--fga-cmd", "a1d14,#,x215,#,j16"])
    assert rc_inline == 0
