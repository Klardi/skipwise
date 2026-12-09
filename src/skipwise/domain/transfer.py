"""Transfer: skills you already know that give you a head start on a new one.

Two sources: siblings in the skill graph (same parent, e.g. MySQL and PostgreSQL), and
curated cross-stack pairs the graph cannot know about (PHP and Python, Laravel and FastAPI).
"""

from collections import defaultdict
from collections.abc import Mapping
from enum import StrEnum
from importlib.resources import files
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict

from skipwise.domain.goals import UnknownCatalogSkillError
from skipwise.domain.levels import SkillLevel
from skipwise.domain.skills import SkillGraph, SkillId

type TransferPairs = Mapping[SkillId, frozenset[SkillId]]

TRANSFER_MIN_LEVEL = SkillLevel.BEGINNER
"""A known skill must be at least this level to count as a head start."""


class TransferVia(StrEnum):
    CROSS_STACK = "cross-stack"  # a curated pair, like Laravel and FastAPI
    SIBLING = "sibling"  # same parent in the skill graph, like MySQL and PostgreSQL


class TransferSource(BaseModel):
    """A known skill that makes a gap easier, and why."""

    model_config = ConfigDict(frozen=True)

    skill_id: SkillId
    name: str
    level: SkillLevel
    via: TransferVia


class _RawPairs(BaseModel):
    pairs: list[tuple[str, str]]


def parse_transfer_pairs(raw_json: str | bytes, graph: SkillGraph) -> TransferPairs:
    """A symmetric lookup of pairs; every name must exist in the graph."""
    related: defaultdict[SkillId, set[SkillId]] = defaultdict(set)
    for left_name, right_name in _RawPairs.model_validate_json(raw_json).pairs:
        left, right = graph.find_by_name(left_name), graph.find_by_name(right_name)
        if left is None or right is None:
            missing = left_name if left is None else right_name
            raise UnknownCatalogSkillError(f"transfer pair: unknown skill {missing!r}")
        related[left.id].add(right.id)
        related[right.id].add(left.id)
    return MappingProxyType({k: frozenset(v) for k, v in related.items()})


def load_transfer_pairs(graph: SkillGraph) -> TransferPairs:
    """The pairs shipped inside the package, in skipwise/data/."""
    return parse_transfer_pairs(
        (files("skipwise") / "data" / "transfer_pairs.json").read_bytes(), graph
    )


def transfer_sources(
    skill_id: SkillId,
    known: Mapping[SkillId, int],
    graph: SkillGraph,
    pairs: TransferPairs,
) -> tuple[TransferSource, ...]:
    """Known skills (Beginner or better) that give a head start, strongest first.

    A curated pair beats a sibling when a skill is both.
    """
    candidates: dict[SkillId, TransferVia] = {}
    parent = graph.parent(skill_id)
    if parent is not None and not parent.is_category:  # a category is a bucket, not a kinship
        for sibling in graph.children(parent.id):
            if sibling.id != skill_id:
                candidates[sibling.id] = TransferVia.SIBLING
    for other in pairs.get(skill_id, frozenset()) | graph.related(skill_id):
        candidates[other] = TransferVia.CROSS_STACK

    sources = [
        TransferSource(
            skill_id=other,
            name=graph.get(other).name,
            level=SkillLevel(known[other]),
            via=via,
        )
        for other, via in candidates.items()
        if known.get(other, 0) >= TRANSFER_MIN_LEVEL
    ]
    return tuple(
        sorted(sources, key=lambda s: (-s.level, s.via != TransferVia.CROSS_STACK, s.name))
    )
