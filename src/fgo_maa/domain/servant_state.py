"""Party identity and NP colors independent of the battle UI."""

from enum import StrEnum

from .plan import CardType, SkillTarget


class TeamSlot(StrEnum):
    A = "A"
    B = "B"
    C = "C"
    D = "D"
    E = "E"
    F = "F"
    UNKNOWN = "unknown"


class ServantFieldState:
    def __init__(self) -> None:
        self.reset_for_new_run(clear_cached_types=True)

    def reset_for_new_run(self, *, clear_cached_types: bool = False) -> None:
        self.deployed: dict[int, TeamSlot] = {1: TeamSlot.A, 2: TeamSlot.B, 3: TeamSlot.C}
        self.sub_queue: list[TeamSlot] = [TeamSlot.D, TeamSlot.E, TeamSlot.F]
        self.transformed: set[TeamSlot] = set()
        self.temp_np_types: dict[TeamSlot, tuple[CardType, int | None]] = {}
        if clear_cached_types:
            self.form_np_types: dict[TeamSlot, CardType] = {}
            self.transformed_np_types: dict[TeamSlot, CardType] = {}
            self.support_team_slot: TeamSlot | None = None

    def present_field_slots(self) -> tuple[int, ...]:
        return tuple(sorted(self.deployed))

    def field_slot_of(self, team_slot: TeamSlot) -> int | None:
        return next((s for s, team in self.deployed.items() if team == team_slot), None)

    def support_field_slot(self) -> int | None:
        if self.support_team_slot is None:
            return None
        return self.field_slot_of(self.support_team_slot)

    def set_support_field_slot(self, field_slot: int) -> None:
        self.support_team_slot = self.deployed[field_slot]

    def apply_order_change(
        self, starting: int, sub: int
    ) -> tuple[TeamSlot | None, TeamSlot | None]:
        if starting not in (1, 2, 3) or sub not in (1, 2, 3):
            raise ValueError("order change slots must be between 1 and 3")
        if starting not in self.deployed or sub > len(self.sub_queue):
            return None, None
        outgoing, incoming = self.deployed[starting], self.sub_queue[sub - 1]
        self.deployed[starting], self.sub_queue[sub - 1] = incoming, outgoing
        return outgoing, incoming

    def mark_absent(self, field_slot: int) -> None:
        self.deployed.pop(field_slot, None)
        self.sub_queue.clear()

    def promote_next_sub(self, field_slot: int) -> TeamSlot:
        team = self.sub_queue.pop(0) if self.sub_queue else TeamSlot.UNKNOWN
        self.deployed[field_slot] = team
        return team

    def set_np_card_type(
        self, team_slot: TeamSlot, card_type: CardType, *, transformed_form: bool = False
    ) -> None:
        cache = self.transformed_np_types if transformed_form else self.form_np_types
        cache[team_slot] = card_type

    def mark_transformed(self, field_slot: int, is_transformed: bool = True) -> None:
        team = self.deployed[field_slot]
        if is_transformed:
            self.transformed.add(team)
        else:
            self.transformed.discard(team)

    def set_temp_np_card_type(
        self, field_slot: int, card_type: CardType, *, duration_turns: int | None = 1
    ) -> None:
        self.temp_np_types[self.deployed[field_slot]] = (card_type, duration_turns)

    def advance_turn(self) -> None:
        self.temp_np_types = {
            team: (color, duration - 1)
            for team, (color, duration) in self.temp_np_types.items()
            if duration is not None and duration > 1
        }

    def effective_np_card_type(self, field_slot: int) -> CardType | None:
        team = self.deployed.get(field_slot)
        if team is None or team is TeamSlot.UNKNOWN:
            return None
        if team in self.temp_np_types:
            return self.temp_np_types[team][0]
        cache = self.transformed_np_types if team in self.transformed else self.form_np_types
        return cache.get(team)

    def effective_np_card_types(self) -> dict[int, CardType]:
        return {
            slot: color
            for slot in self.deployed
            if (color := self.effective_np_card_type(slot)) is not None
        }

    def resolve_skill_target(self, target: SkillTarget) -> SkillTarget:
        targets = (SkillTarget.SERVANT_1, SkillTarget.SERVANT_2, SkillTarget.SERVANT_3)
        present = self.present_field_slots()
        if target not in targets or len(present) in (0, 3):
            return target
        desired = targets.index(target) + 1
        if desired not in present:
            return target
        if len(present) == 1:
            return SkillTarget.SERVANT_2
        return SkillTarget.LEFT if desired == present[0] else SkillTarget.RIGHT
