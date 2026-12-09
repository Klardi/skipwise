"""Learning path: the gaps put in an order you can learn them in, with hour estimates."""

from collections.abc import Sequence
from graphlib import TopologicalSorter

from pydantic import BaseModel, ConfigDict

from skipwise.domain.gaps import GapOrigin, SkillGap, join_names
from skipwise.domain.levels import HOURS_TO_REACH, KnownLevel, SkillLevel
from skipwise.domain.skills import SkillGraph, SkillId, SkillSize
from skipwise.domain.transfer import TransferSource

TRANSFER_DISCOUNT = 0.6
"""A head start from a related skill cuts the estimate to 60%."""

EXPERIENCE_DISCOUNTS: tuple[tuple[int, float], ...] = ((10, 0.75), (5, 0.85))
"""Years of experience and the multiplier they earn, highest threshold first."""


class PathStep(BaseModel):
    model_config = ConfigDict(frozen=True)

    skill_id: SkillId
    name: str
    from_level: SkillLevel
    target_level: KnownLevel
    est_hours: int
    base_hours: int
    requires: tuple[SkillId, ...] = ()
    transfer: tuple[TransferSource, ...] = ()
    reason: str = ""
    origin: GapOrigin = GapOrigin.GOAL
    needed_for: tuple[str, ...] = ()

    @property
    def hours_saved(self) -> int:
        return self.base_hours - self.est_hours

    @property
    def why(self) -> str:
        """Why this step is in the path, in one sentence."""
        if self.origin is GapOrigin.PREREQUISITE or not self.needed_for:
            return self.reason
        return f"{self.reason} Also the foundation for {join_names(self.needed_for)}."


def experience_factor(years: int) -> float:
    """Seasoned developers pick up a new tool faster: x0.85 from 5 years, x0.75 from 10."""
    return next((factor for threshold, factor in EXPERIENCE_DISCOUNTS if years >= threshold), 1.0)


def base_hours(from_level: int, target_level: int) -> int:
    """Hours to climb from one level to another with no head start."""
    return sum(HOURS_TO_REACH[SkillLevel(lvl)] for lvl in range(from_level + 1, target_level + 1))


def estimate_hours(
    from_level: int,
    target_level: int,
    *,
    has_transfer: bool,
    years_experience: int,
    size: SkillSize = SkillSize.MEDIUM,
) -> int:
    """Base hours scaled by the skill's size, cut for transfer and experience, at least 1."""
    factor = (
        size.factor
        * experience_factor(years_experience)
        * (TRANSFER_DISCOUNT if has_transfer else 1.0)
    )
    return max(1, round(base_hours(from_level, target_level) * factor))


def build_path(
    gaps: Sequence[SkillGap], graph: SkillGraph, *, years_experience: int = 0
) -> tuple[PathStep, ...]:
    """Order gaps so every skill comes after its prerequisites that are also in the path.

    Among steps unlocked at the same time, the shortest comes first: early wins keep
    learners going, and head starts from known skills make steps shorter.
    """
    in_path = {gap.skill_id for gap in gaps}
    steps = {
        gap.skill_id: PathStep(
            skill_id=gap.skill_id,
            name=gap.name,
            from_level=gap.current_level,
            target_level=gap.target_level,
            est_hours=estimate_hours(
                gap.current_level,
                gap.target_level,
                has_transfer=bool(gap.transfer),
                years_experience=years_experience,
                size=graph.get(gap.skill_id).size,
            ),
            base_hours=max(
                1,
                round(
                    base_hours(gap.current_level, gap.target_level)
                    * graph.get(gap.skill_id).size.factor
                ),
            ),
            requires=tuple(a.id for a in graph.prerequisites(gap.skill_id) if a.id in in_path),
            transfer=gap.transfer,
            reason=gap.reason,
            origin=gap.origin,
            needed_for=gap.needed_for,
        )
        for gap in gaps
    }

    sorter = TopologicalSorter({skill_id: step.requires for skill_id, step in steps.items()})
    sorter.prepare()
    ordered: list[PathStep] = []
    while sorter.is_active():
        ready = sorted((steps[s] for s in sorter.get_ready()), key=lambda s: (s.est_hours, s.name))
        for step in ready:
            ordered.append(step)
            sorter.done(step.skill_id)
    return tuple(ordered)
