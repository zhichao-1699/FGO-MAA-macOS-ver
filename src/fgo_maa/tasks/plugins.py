"""Built-in standalone task plugins and default registry factory."""

from __future__ import annotations

from collections.abc import Callable

from fgo_maa.tasks.base import TaskKind, TaskRegistry, TaskResult
from fgo_maa.tasks.planners import (
    DailyQueueConfig,
    DailyQueuePlanner,
    GiftBoxFilterConfig,
    GiftBoxPlanner,
    GiftItemObservation,
    LotteryConfig,
    LotteryStateMachine,
    SkillTargetSpec,
    SkillUpgradeActionKind,
    SkillUpgradeConfig,
    SkillUpgradeStateMachine,
)


class LotteryTaskPlugin:
    name = "lottery"
    kind = TaskKind.LOTTERY
    description = "无限池自动抽箱（支持大奖提前重置与礼物盒满自动联动清理）"

    def dry_run(self, config: LotteryConfig) -> TaskResult:
        machine = LotteryStateMachine(config)
        return TaskResult(
            task_name=self.name,
            kind=self.kind,
            succeeded=True,
            items_processed=0,
            stop_reason="dry_run_validated",
            metrics={
                "target_boxes": machine.config.target_boxes,
                "reset_on_grand_prize": machine.config.reset_when_grand_prize_obtained,
                "auto_open_gift_box": machine.config.auto_open_gift_box,
            },
        )


class GiftBoxTaskPlugin:
    name = "gift_box"
    kind = TaskKind.GIFT_BOX
    description = "礼物盒自动筛选领取（国服 OCR 狗粮堆叠数解析，防止误领高堆叠存仓）"

    def simulate(
        self,
        config: GiftBoxFilterConfig,
        items: tuple[GiftItemObservation, ...],
    ) -> TaskResult:
        planner = GiftBoxPlanner(config)
        claimed = 0
        skipped = 0
        for item in items:
            if planner.should_claim(item):
                planner.record_claim()
                claimed += 1
            else:
                skipped += 1
        return TaskResult(
            task_name=self.name,
            kind=self.kind,
            succeeded=True,
            items_processed=claimed,
            stop_reason="simulation_complete",
            metrics={"claimed": claimed, "skipped": skipped, "max_claims": config.max_claims},
        )


class SkillUpgradeTaskPlugin:
    name = "skill_upgrade"
    kind = TaskKind.SKILL_UPGRADE
    description = "从者普通技能（1~3）与附加技能（1~5）自动升级规划与执行"

    def dry_run(self, config: SkillUpgradeConfig) -> TaskResult:
        machine = SkillUpgradeStateMachine(config.targets)
        planned_steps: list[dict[str, object]] = []
        guard = 0
        while guard < 200:
            guard += 1
            decision = machine.next_decision(can_enhance_current=True)
            if decision.kind is SkillUpgradeActionKind.DONE:
                break
            planned_steps.append(decision.model_dump(mode="json"))
            if decision.kind is SkillUpgradeActionKind.SWITCH_TAB and decision.category:
                machine.record_tab_switched(decision.category)
            elif (
                decision.kind is SkillUpgradeActionKind.SELECT_SKILL
                and decision.category
                and decision.slot
            ):
                machine.record_skill_selected(decision.category, decision.slot)
            elif decision.kind is SkillUpgradeActionKind.CLICK_ENHANCE:
                machine.record_enhanced()
        return TaskResult(
            task_name=self.name,
            kind=self.kind,
            succeeded=True,
            items_processed=machine.enhancements_done,
            stop_reason="dry_run_planned",
            metrics={
                "planned_enhancements": machine.enhancements_done,
                "planned_actions": len(planned_steps),
                "targets": len(config.targets),
            },
        )


class DailyQueueTaskPlugin:
    name = "daily_queue"
    kind = TaskKind.DAILY_QUEUE
    description = "每日清体 / 多关卡多任务顺序队列编排（支持总 AP 预算与失败策略）"

    def execute_queue(
        self,
        config: DailyQueueConfig,
        executor: Callable[[str, int], TaskResult],
    ) -> TaskResult:
        steps = DailyQueuePlanner.plan_steps(config)
        completed_steps = 0
        total_ap = 0
        failed_steps: list[str] = []
        for step in steps:
            res = executor(step.item.name, step.planned_runs)
            if res.succeeded:
                completed_steps += 1
                total_ap += step.estimated_ap
            else:
                failed_steps.append(step.item.name)
                if not DailyQueuePlanner.should_continue_after_result(config, res):
                    return TaskResult(
                        task_name=config.name,
                        kind=self.kind,
                        succeeded=False,
                        items_processed=completed_steps,
                        stop_reason=f"stopped_on_failure:{step.item.name}",
                        metrics={
                            "planned_steps": len(steps),
                            "completed_steps": completed_steps,
                            "estimated_ap": total_ap,
                            "failed_steps": failed_steps,
                        },
                    )
        return TaskResult(
            task_name=config.name,
            kind=self.kind,
            succeeded=not failed_steps,
            items_processed=completed_steps,
            stop_reason="queue_completed",
            metrics={
                "planned_steps": len(steps),
                "completed_steps": completed_steps,
                "estimated_ap": total_ap,
                "failed_steps": failed_steps,
            },
        )


def parse_skill_target_spec_string(raw: str) -> SkillTargetSpec:
    """Parse concise CLI spec like `normal:1:1->10` or `append:2:1->9`."""
    parts = [p.strip() for p in raw.split(":")]
    if len(parts) != 3 or "->" not in parts[2]:
        raise ValueError(
            f"Invalid skill spec {raw!r}; expected '<normal|append>:<slot>:<cur>-><target>'"
        )
    cat_str, slot_str, range_str = parts
    cur_str, tgt_str = [x.strip() for x in range_str.split("->", 1)]
    return SkillTargetSpec(
        category=cat_str.lower(),  # type: ignore[arg-type]
        slot=int(slot_str),
        current_level=int(cur_str),
        target_level=int(tgt_str),
    )


def create_default_task_registry() -> TaskRegistry:
    registry = TaskRegistry()
    registry.register(LotteryTaskPlugin())
    registry.register(GiftBoxTaskPlugin())
    registry.register(SkillUpgradeTaskPlugin())
    registry.register(DailyQueueTaskPlugin())
    return registry
