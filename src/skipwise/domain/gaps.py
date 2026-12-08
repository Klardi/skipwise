"""Gap analysis: which skills a goal needs that the profile does not have yet."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field

from skipwise.domain.goals import SkillRequirement, merge_requirements
from skipwise.domain.levels import KnownLevel, SkillLevel
from skipwise.domain.skills import SkillGraph, SkillId
from skipwise.domain.transfer import TransferPairs, TransferSource, transfer_sources


class GapOrigin(StrEnum):
    GOAL = "goal"  # the goal asks for it
    PREREQUISITE = "prerequisite"  # a graph ancestor of something the goal asks for
    ADDED = "added"  # the user added it by hand


class GapStatus(StrEnum):
    MISSING = "missing"  # current level 0
    PARTIAL = "partial"  # some level, below target


class GapGroup(StrEnum):
    """How a gap is shown: a head start beats a partial level, which beats nothing."""

    HEAD_START = "head-start"  # a known skill transfers to it
    PARTIAL = "partial"  # some level already, no transfer
    MISSING = "missing"  # starting from zero, no transfer


class GapAdjustments(BaseModel):
    """The user's edits on top of the goal: skills added and skills removed."""

    model_config = ConfigDict(frozen=True)

    added: tuple[SkillRequirement, ...] = ()
    removed: frozenset[SkillId] = Field(default_factory=frozenset)

    def add(self, requirement: SkillRequirement) -> Self:
        others = tuple(r for r in self.added if r.skill_id != requirement.skill_id)
        return self.model_copy(
            update={
                "added": (*others, requirement),
                "removed": self.removed - {requirement.skill_id},
            }
        )

    def remove(self, skill_id: SkillId) -> Self:
        return self.model_copy(
            update={
                "added": tuple(r for r in self.added if r.skill_id != skill_id),
                "removed": self.removed | {skill_id},
            }
        )


class SkillGap(BaseModel):
    model_config = ConfigDict(frozen=True)

    skill_id: SkillId
    name: str
    current_level: SkillLevel
    target_level: KnownLevel
    origin: GapOrigin
    reason: str
    needed_for: tuple[str, ...] = ()
    transfer: tuple[TransferSource, ...] = ()

    @property
    def status(self) -> GapStatus:
        return GapStatus.MISSING if self.current_level == SkillLevel.NONE else GapStatus.PARTIAL

    @property
    def group(self) -> GapGroup:
        if self.transfer:
            return GapGroup.HEAD_START
        return GapGroup.PARTIAL if self.status is GapStatus.PARTIAL else GapGroup.MISSING


class MetRequirement(BaseModel):
    """A skill the goal needs that the profile already has at the target level."""

    model_config = ConfigDict(frozen=True)

    skill_id: SkillId
    name: str
    current_level: SkillLevel
    target_level: KnownLevel


class GapAnalysis(BaseModel):
    model_config = ConfigDict(frozen=True)

    gaps: tuple[SkillGap, ...]
    met: tuple[MetRequirement, ...]

    def grouped(self) -> dict[GapGroup, tuple[SkillGap, ...]]:
        """Gaps by group, in display order: missing, partly there, head start."""
        order = (GapGroup.MISSING, GapGroup.PARTIAL, GapGroup.HEAD_START)
        return {group: tuple(g for g in self.gaps if g.group is group) for group in order}


class EffectiveRequirement(BaseModel):
    """A requirement after prerequisites and user edits, with where it came from."""

    model_config = ConfigDict(frozen=True)

    requirement: SkillRequirement
    origin: GapOrigin
    needed_for: tuple[str, ...] = ()


def join_names(names: Sequence[str]) -> str:
    """'', 'A', 'A and B', 'A, B and C'."""
    if not names:
        return ""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def prerequisite_level(child_target: int) -> int:
    """A parent skill is needed one level below the child, but at least Beginner."""
    return max(SkillLevel.BEGINNER, child_target - 1)


def effective_requirements(
    goal_requirements: Sequence[SkillRequirement],
    adjustments: GapAdjustments,
    graph: SkillGraph,
) -> tuple[EffectiveRequirement, ...]:
    """Goal and added skills, plus their graph ancestors as prerequisites, minus removed ones.

    Removing a skill also stops the walk up to its own ancestors from that branch. A skill
    the goal (or the user) asks for directly keeps that origin and reason, even when it is
    also a prerequisite of another skill. `needed_for` names every asked-for skill that
    depends on it.
    """
    direct = [
        (r, origin)
        for r, origin in [(r, GapOrigin.GOAL) for r in goal_requirements]
        + [(r, GapOrigin.ADDED) for r in adjustments.added]
        if r.skill_id not in adjustments.removed
    ]
    origins: dict[SkillId, GapOrigin] = {}
    asked_why: dict[SkillId, str] = {}
    for req, origin in direct:
        origins.setdefault(req.skill_id, origin)
        asked_why.setdefault(req.skill_id, req.reason)

    dependents: defaultdict[SkillId, list[str]] = defaultdict(list)
    prerequisites: list[SkillRequirement] = []
    for req, _ in direct:
        name = graph.get(req.skill_id).name
        for ancestor in graph.ancestors(req.skill_id):
            if ancestor.id in adjustments.removed:
                break
            if name not in dependents[ancestor.id]:
                dependents[ancestor.id].append(name)
            prerequisites.append(
                SkillRequirement(
                    skill_id=ancestor.id, target_level=prerequisite_level(req.target_level)
                )
            )
            origins.setdefault(ancestor.id, GapOrigin.PREREQUISITE)

    effective: list[EffectiveRequirement] = []
    for merged in merge_requirements([req for req, _ in direct] + prerequisites):
        needed_for = tuple(sorted(dependents.get(merged.skill_id, ())))
        origin = origins[merged.skill_id]
        if origin is GapOrigin.PREREQUISITE:
            reason = f"Foundation for {join_names(needed_for)}."
        else:  # a higher prerequisite target may have won the merge, without a reason
            reason = merged.reason or asked_why[merged.skill_id]
        req = merged.model_copy(update={"reason": reason})
        effective.append(
            EffectiveRequirement(requirement=req, origin=origin, needed_for=needed_for)
        )
    return tuple(effective)


def analyze_gaps(
    known: Mapping[SkillId, int],
    goal_requirements: Sequence[SkillRequirement],
    adjustments: GapAdjustments,
    graph: SkillGraph,
    pairs: TransferPairs,
) -> GapAnalysis:
    """Every required skill the profile is below target on (foundations first), and the rest."""
    gaps: list[SkillGap] = []
    met: list[MetRequirement] = []
    for eff in effective_requirements(goal_requirements, adjustments, graph):
        req = eff.requirement
        current = SkillLevel(known.get(req.skill_id, 0))
        name = graph.get(req.skill_id).name
        if current >= req.target_level:
            met.append(
                MetRequirement(
                    skill_id=req.skill_id,
                    name=name,
                    current_level=current,
                    target_level=req.target_level,
                )
            )
            continue
        gaps.append(
            SkillGap(
                skill_id=req.skill_id,
                name=name,
                current_level=current,
                target_level=req.target_level,
                origin=eff.origin,
                reason=req.reason,
                needed_for=eff.needed_for,
                transfer=transfer_sources(req.skill_id, known, graph, pairs),
            )
        )
    return GapAnalysis(
        gaps=tuple(sorted(gaps, key=lambda g: (graph.depth(g.skill_id), g.name))),
        met=tuple(sorted(met, key=lambda m: m.name)),
    )
