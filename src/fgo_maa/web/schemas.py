"""JSON contracts for the local console."""

from typing import Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from fgo_maa.domain.plan import BattlePlan
from fgo_maa.domain.refill_policy import RefillPolicy
from fgo_maa.domain.support_policy import SupportPolicy
from fgo_maa.hooks.teapot import ToggleMode


class PresetConfig(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(default_factory=lambda: uuid4().hex[:10])
    name: str = Field(min_length=1, max_length=120)
    description: str = ""
    plan_source_type: Literal["chaldea_url", "fga_cmd", "yaml", "json"] = "fga_cmd"
    plan_source: str = ""
    plan: BattlePlan | None = None
    support: SupportPolicy = Field(default_factory=SupportPolicy)
    refill: RefillPolicy = Field(default_factory=RefillPolicy)
    max_runs: int = Field(default=1, ge=0, le=999)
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
    jitter_px: int = Field(default=0, ge=0, le=20)
    jitter_sec: float = Field(default=0.0, ge=0.0, le=2.0)
    no_speedup_tap: bool = False
    updated_at: str = ""


class RunStartRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    preset_id: str | None = None
    config: PresetConfig | None = None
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


class ServantCatalogItem(BaseModel):
    sn: str
    name: str
    servant_class: str
    rarity: int
    np_color: str | None = None
    aliases: list[str] = Field(default_factory=list)
    skill_names: list[str] = Field(default_factory=list)
    skill_target_kinds: list[str] = Field(default_factory=list)
    forms: list[ServantFormInfo] = Field(default_factory=list)
    has_distinct_kits: bool = False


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
