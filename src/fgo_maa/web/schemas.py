"""JSON contracts for the local console."""

from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from fgo_maa.domain.plan import BattlePlan
from fgo_maa.domain.refill_policy import AppleKind, RefillPolicy
from fgo_maa.domain.support_policy import SupportPolicy
from fgo_maa.hooks.teapot import ToggleMode


def _default_web_refill_policy() -> RefillPolicy:
    return RefillPolicy(
        enabled=True,
        preferred_apples=(
            AppleKind.GOLD,
            AppleKind.SILVER,
            AppleKind.COBALT,
            AppleKind.BRONZE,
        ),
        allow_fallback=True,
        max_apples=0,
        allow_saint_quartz=False,
    )


class TeamSlotConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    slot: int = Field(ge=1, le=6)
    sn: str = ""
    name: str = ""
    servant_class: str = ""
    rarity: int = Field(default=5, ge=0, le=5)
    np_color: str | None = None
    avatar_url: str = ""
    is_support: bool = False
    is_grand: bool = False
    ce_name: str = ""
    ce_candidates: list[str] = Field(default_factory=list)
    bond_ce_name: str = ""
    grand_bond_ce_effect: Literal["ignore", "np_50", "default"] = "ignore"
    reward_ce_name: str = ""
    reward_ce_candidates: list[str] = Field(default_factory=list)
    ce_cost: int = Field(default=0, ge=0, le=20)


# Pure formation/support/battle fields persisted inside presets.json.
# Transient farming/session knobs (runs, apples, teapots, bond guards) are stored in RunSettings.
PRESET_PERSIST_FIELDS: frozenset[str] = frozenset(
    {
        "id",
        "name",
        "description",
        "battle_mode",
        "grand_class",
        "master_equip_name",
        "team_slots",
        "plan_source_type",
        "plan_source",
        "plan",
        "support",
        "updated_at",
    }
)


class RunSettings(BaseModel):
    """Independent farming/session controls decoupled from formation presets."""

    model_config = ConfigDict(extra="ignore")

    refill: RefillPolicy = Field(default_factory=_default_web_refill_policy)
    max_runs: int = Field(default=1, ge=1, le=999)
    drain_remaining_ap: bool = False
    teapot_mode: ToggleMode = ToggleMode.IGNORE
    max_teapots: int = Field(default=0, ge=0)
    storm_pod_mode: ToggleMode = ToggleMode.IGNORE
    max_storm_pods: int = Field(default=0, ge=0)
    stop_on_max_bond: bool = False
    stop_on_bond_9: bool = False
    bond_9_min_next_exp: int = Field(default=200_000, ge=0)
    ignore_bond_slots: tuple[int, ...] = ()
    skill_confirmation: bool = False
    auto_disable_skill_confirm: bool = True
    close_repeat_on_stop: bool = True
    auto_enter_last_quest: bool = True
    anomaly_guard_enabled: bool = True
    stuck_timeout_sec: float = Field(default=60.0, ge=0.0)
    card_click_delay_sec: float = Field(default=0.45, ge=0.1, le=2.0)
    jitter_px: int = Field(default=0, ge=0, le=20)
    jitter_sec: float = Field(default=0.0, ge=0.0, le=2.0)
    no_speedup_tap: bool = False
    playtools_port: int | None = Field(default=None, ge=1, le=65535)


class PresetConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: uuid4().hex[:10])
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    battle_mode: Literal["normal", "grand_single", "grand_pillar"] = "normal"
    grand_class: str = ""
    master_equip_name: str = "决战用迦勒底制服"
    team_slots: list[TeamSlotConfig] = Field(default_factory=list)
    plan_source_type: Literal["chaldea_url", "fga_cmd", "yaml", "json", "visual"] = "fga_cmd"
    plan_source: str = ""
    plan: BattlePlan | None = None
    support: SupportPolicy = Field(default_factory=SupportPolicy)
    # Legacy/optional run-setting overrides accepted on input, never persisted into presets.json.
    refill: RefillPolicy = Field(default_factory=RefillPolicy)
    max_runs: int = Field(default=1, ge=1, le=999)
    drain_remaining_ap: bool = False
    teapot_mode: ToggleMode = ToggleMode.IGNORE
    max_teapots: int = Field(default=0, ge=0)
    storm_pod_mode: ToggleMode = ToggleMode.IGNORE
    max_storm_pods: int = Field(default=0, ge=0)
    stop_on_max_bond: bool = False
    stop_on_bond_9: bool = False
    bond_9_min_next_exp: int = Field(default=200_000, ge=0)
    ignore_bond_slots: tuple[int, ...] = ()
    skill_confirmation: bool = False
    auto_disable_skill_confirm: bool = True
    close_repeat_on_stop: bool = True
    auto_enter_last_quest: bool = True
    anomaly_guard_enabled: bool = True
    stuck_timeout_sec: float = Field(default=60.0, ge=0.0)
    card_click_delay_sec: float = Field(default=0.45, ge=0.1, le=2.0)
    jitter_px: int = Field(default=0, ge=0, le=20)
    jitter_sec: float = Field(default=0.0, ge=0.0, le=2.0)
    no_speedup_tap: bool = False
    playtools_port: int | None = Field(default=None, ge=1, le=65535)
    updated_at: str = ""

    def to_formation_dict(self) -> dict[str, Any]:
        """Serialize only formation/support/battle fields (excluding transient run settings)."""
        return self.model_dump(mode="json", include=PRESET_PERSIST_FIELDS)


class RunStartRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    preset_id: str | None = None
    config: PresetConfig | None = None
    run_settings: RunSettings | None = None
    entry: str = "OuterLoop_Start"


class RunStopRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    mode: Literal["soft", "hard"] = "soft"


class PlanImportRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    source_type: Literal["auto", "chaldea_url", "fga_cmd", "yaml", "json"] = "auto"
    content: str = Field(min_length=1)


class PlanImportResponse(BaseModel):
    detected_format: str
    plan: dict[str, Any]
    summary: dict[str, Any]
    team_servants: list[dict[str, Any]] = Field(default_factory=list)
    master_equip: dict[str, Any] | None = None


class MasterEquipCatalogItem(BaseModel):
    sn: str
    name: str
    icon_url: str = ""
    skill_names: list[str] = Field(default_factory=list)
    skill_icons: list[str] = Field(default_factory=list)
    skill_target_kinds: list[str] = Field(default_factory=list)
    has_order_change: bool = False


class CommandCodeCatalogItem(BaseModel):
    id: str
    name: str
    rarity: int = 3
    icon_url: str = ""


class ChaldeaRosterImportRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    data: Any
    mode: Literal["merge", "overwrite"] = "merge"


class BondCeCatalogItem(BaseModel):
    id: str
    name: str
    cost: int
    atlas_id: int = 0
    icon_url: str = ""
    bonus_percent: float = 0.0
    bonus_flat: int = 0
    non_mlb_percent: float = 0.0
    non_mlb_flat: int = 0
    required_traits: list[str] = Field(default_factory=list)
    required_all_traits: list[str] = Field(default_factory=list)
    required_classes: list[str] = Field(default_factory=list)
    self_only: bool = False
    note: str = ""
    owned: bool = False
    mlb: bool = True
    count: int = 1


class ExpandNamesRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    servant_names: list[str] = Field(default_factory=list)
    np_names: list[str] = Field(default_factory=list)
    exact: bool = False


class ServantFormInfo(BaseModel):
    form_label: str
    display_names: list[str]
    np_names: list[str]
    distinct_kit: bool
    distinguish_by: Literal["none", "name", "np"] = "none"
    kit_summary: str = ""


class ServantCatalogItem(BaseModel):
    sn: str
    collection_no: int = 0
    name: str
    servant_class: str
    rarity: int
    cost: int = 12
    np_color: str | None = None
    np_names: list[str] = Field(default_factory=list)
    avatar_url: str = ""
    aliases: list[str] = Field(default_factory=list)
    skill_names: list[str] = Field(default_factory=list)
    skill_icons: list[str] = Field(default_factory=list)
    skill_target_kinds: list[str] = Field(default_factory=list)
    forms: list[ServantFormInfo] = Field(default_factory=list)
    has_distinct_kits: bool = False
    form_category: str = "normal"
    owned: bool = False
    bond_level: int = 0
    bond_capped: bool = False
    bond_points: int = 0
    bond_limit: int = 10
    bond_to_next: int | None = None


class RunStateSnapshot(BaseModel):
    state: Literal["idle", "running", "stopping_soft", "stopping_hard", "error"] = "idle"
    run_id: str = ""
    preset_name: str = ""
    plan_name: str = ""
    completed_runs: int = 0
    max_runs: int = 0
    turns_played: int = 0
    stop_reason: str = ""
    started_at: str = ""
    last_error: str = ""
    last_anomaly: dict[str, Any] | None = None


class WebEventMessage(BaseModel):
    seq: int
    timestamp: float
    kind: Literal["state", "log", "hook", "anomaly", "error"]
    level: Literal["info", "warn", "error"] = "info"
    message: str = ""
    data: dict[str, Any] = Field(default_factory=dict)
