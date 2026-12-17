"""Vision fixture test verifying CommandCardParser on real CN 720p battle_cards_01.png."""

from __future__ import annotations

from pathlib import Path

import cv2
import pytest

from fgo_maa.domain import (
    AttackAction,
    CardAffinity,
    CardPriorityRule,
    CardType,
    PlannedPick,
    plan_command_cards,
)
from fgo_maa.vision import CommandCardParser

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CARDS_FIXTURE = PROJECT_ROOT / "tests" / "fixtures" / "battle_cards" / "battle_cards_01.png"
WEAK_TEMPLATE = (
    PROJECT_ROOT / "assets" / "resource" / "server" / "cn" / "image" / "battle" / "weak.png"
)


@pytest.mark.skipif(not CARDS_FIXTURE.exists(), reason="Local battle_cards_01.png fixture missing")
def test_command_card_parser_on_real_cn_fixture() -> None:
    frame = cv2.imread(str(CARDS_FIXTURE), cv2.IMREAD_COLOR)
    assert frame is not None

    parser = CommandCardParser(weak_template=WEAK_TEMPLATE)
    slots = parser.parse(frame)
    assert len(slots) == 5

    # Ground truth from real capture battle_cards_01.png:
    # Card 1: 迅击 (Quick), Card 2: 力击 (Buster), Card 3: 力击 (Buster),
    # Card 4: 迅击 + 克制 (Quick Weak), Card 5: 力击 (Buster)
    assert [(s.slot, s.card_type, s.affinity, s.stunned) for s in slots] == [
        (1, CardType.QUICK, CardAffinity.NORMAL, False),
        (2, CardType.BUSTER, CardAffinity.NORMAL, False),
        (3, CardType.BUSTER, CardAffinity.NORMAL, False),
        (4, CardType.QUICK, CardAffinity.WEAK, False),
        (5, CardType.BUSTER, CardAffinity.NORMAL, False),
    ]

    # Default priority: WB, WA, WQ, B, A, Q, RB, RA, RQ -> Weak Quick (slot 4) beats normal Buster!
    sel = plan_command_cards(slots, CardPriorityRule(), AttackAction(nps=(3,), cards_before_np=0))
    assert sel.picks == (
        PlannedPick(kind="np", slot=3),
        PlannedPick(kind="card", slot=4),
        PlannedPick(kind="card", slot=2),
    )
    assert sel.backup_cards == (3, 5, 1)
