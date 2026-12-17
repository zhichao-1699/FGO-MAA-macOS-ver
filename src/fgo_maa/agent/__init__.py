"""MaaFramework CustomAction / CustomRecognition bridges for FGO automation."""

from fgo_maa.agent.battle_actions import (
    BattleCoords720p,
    BattleSession,
    FgoM2BattleTurnAction,
    FgoM2PickCardsAction,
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
    "SupportCoords720p",
    "SupportSession",
    "load_named_templates",
]
