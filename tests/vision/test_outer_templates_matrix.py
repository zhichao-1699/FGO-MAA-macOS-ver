"""Cross-screen MaaFramework recognition matrix against real captured CN 720p fixtures."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest
from maa.controller import CustomController
from maa.define import MaaControllerFeatureEnum
from maa.pipeline import JRecognitionType, JTemplateMatch
from maa.tasker import Tasker

from fgo_maa.engine.runner import default_resource_dirs, load_resource_stack

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"

# Map each enabled outer-loop node -> fixture scene folder(s) that MUST match it.
EXPECTED_MATCHES: dict[str, set[str]] = {
    "Support_SelectFirst": {"support", "grand_support"},
    "Party_StartQuest": {"party", "grand_party"},
    "Battle_ClickAttack": {"battle_idle"},
    "Battle_SelectTempCards": {"battle_cards"},
    "Result_Bond": {"result_bond"},
    "Result_MasterExp": {"result_exp"},
    "Result_DropsNext": {"drops"},
    "Result_RepeatQuest": {"repeat"},
    "Popup_FriendRequest": {"friend_request"},
    "Refill_DetectedStop": {"ap_refill"},
}


class _NoopOfflineController(CustomController):
    def connect(self) -> bool:
        return True

    def request_uuid(self) -> str:
        return "noop-offline"

    def get_features(self) -> int:
        return int(MaaControllerFeatureEnum.Null)

    def start_app(self, intent: str) -> bool:
        return False

    def stop_app(self, intent: str) -> bool:
        return False

    def screencap(self) -> np.ndarray:
        return np.zeros((720, 1280, 3), dtype=np.uint8)

    def click(self, x: int, y: int) -> bool:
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


@pytest.mark.skipif(not FIXTURES_DIR.exists(), reason="Local 720p fixtures not present")
def test_outer_loop_templates_cross_screen_matrix() -> None:
    fixtures = sorted(FIXTURES_DIR.glob("*/*.png"))
    if not fixtures:
        pytest.skip("No PNG fixtures captured yet")

    res = load_resource_stack(default_resource_dirs(PROJECT_ROOT, server="cn"))
    ctrl = _NoopOfflineController()
    tasker = Tasker()
    assert tasker.bind(res, ctrl)

    loaded_images = [
        (p.parent.name, p.name, cv2.imread(str(p), cv2.IMREAD_COLOR)) for p in fixtures
    ]

    failures: list[str] = []
    checked = 0
    for node_name, expected_scenes in EXPECTED_MATCHES.items():
        node = res.get_node_object(node_name)
        assert node is not None, f"Missing node {node_name}"
        param = node.recognition.param
        assert isinstance(param, JTemplateMatch)

        for scene, filename, image in loaded_images:
            assert image is not None, f"Failed to read {scene}/{filename}"
            job = tasker.post_recognition(JRecognitionType.TemplateMatch, param, image).wait()
            task_detail = job.get()
            reco = (
                task_detail.nodes[0].recognition
                if task_detail and task_detail.nodes
                else None
            )
            hit = bool(reco and reco.hit)
            score = (
                float(reco.best_result.score)
                if reco and reco.best_result is not None
                else 0.0
            )
            should_hit = scene in expected_scenes
            checked += 1
            if hit != should_hit:
                failures.append(
                    f"{node_name} on {scene}/{filename}: expected hit={should_hit}, "
                    f"got hit={hit} (score={score:.3f})"
                )

    assert checked >= 100
    assert not failures, "Cross-screen recognition mismatches:\n" + "\n".join(failures)
