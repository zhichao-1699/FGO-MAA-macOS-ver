"""MaaFramework CustomAction / CustomRecognition bridges for FGO automation."""

from fgo_maa.agent.battle_actions import (
    BattleCoords720p,
    BattleSession,
    FgoM2BattleTurnAction,
    FgoM2PickCardsAction,
)
from fgo_maa.agent.refill_actions import (
    FgoM45RefillAction,
    RefillCoords720p,
    RefillSession,
    load_refill_templates,
    scan_visible_apples,
)
from fgo_maa.agent.support_actions import (
    FgoM3SupportSelectAction,
    SupportCoords720p,
    SupportSession,
    load_named_templates,
)

__all__ = [
    "BattleCoords720p",
    "BattleSession",
    "FgoM2BattleTurnAction",
    "FgoM2PickCardsAction",
    "FgoM3SupportSelectAction",
    "FgoM45RefillAction",
    "RefillCoords720p",
    "RefillSession",
    "SupportCoords720p",
    "SupportSession",
    "load_named_templates",
    "load_refill_templates",
    "scan_visible_apples",
]
