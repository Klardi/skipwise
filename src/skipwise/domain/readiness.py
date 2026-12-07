"""Readiness: how close a profile is to a goal, what the bridge saved, and when it lands."""

import math
from collections.abc import Sequence
from datetime import date, timedelta

from pydantic import BaseModel, ConfigDict

from skipwise.domain.gaps import GapAnalysis
from skipwise.domain.path import base_hours, experience_factor
from skipwise.domain.progress import TrackedStep


class Readiness(BaseModel):
    model_config = ConfigDict(frozen=True)

    percent: int
    hours_left: int
    hours_from_zero: int
    saved_by_transfer: int
    saved_by_experience: int
    weeks_left: int
    ready_by: date

    @property
    def hours_saved(self) -> int:
        return self.saved_by_transfer + self.saved_by_experience


def hours_from_zero(analysis: GapAnalysis) -> int:
    """What a complete beginner would need for every required skill, with no discounts."""
    return sum(base_hours(0, g.target_level) for g in analysis.gaps) + sum(
        base_hours(0, m.target_level) for m in analysis.met
    )


def assess(
    analysis: GapAnalysis,
    steps: Sequence[TrackedStep],
    *,
    years_experience: int,
    hours_per_week: int,
    today: date,
) -> Readiness:
    """Readiness = 1 - hours left / hours from zero, so known levels, transfer, experience and
    finished steps all count. Savings are split between transfer and experience."""
    from_zero = hours_from_zero(analysis)
    left = sum(t.step.est_hours for t in steps if not t.done)
    percent = 100 if from_zero == 0 else max(0, min(100, round(100 * (1 - left / from_zero))))

    factor = experience_factor(years_experience)
    by_transfer = by_experience = 0
    for tracked in steps:
        step = tracked.step
        without_transfer = round(step.base_hours * factor)
        by_experience += step.base_hours - without_transfer
        if step.transfer:
            by_transfer += max(0, without_transfer - step.est_hours)

    weeks = math.ceil(left / hours_per_week) if left else 0
    return Readiness(
        percent=percent,
        hours_left=left,
        hours_from_zero=from_zero,
        saved_by_transfer=by_transfer,
        saved_by_experience=by_experience,
        weeks_left=weeks,
        ready_by=today + timedelta(days=math.ceil(7 * left / hours_per_week)),
    )
