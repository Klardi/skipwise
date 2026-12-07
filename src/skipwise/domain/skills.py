"""The skill graph: a forest of skills linked by parent_id, loaded from skills.json."""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from pathlib import Path
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, TypeAdapter

type SkillId = int


class Skill(BaseModel):
    """One node of the skill graph, exactly as it appears in skills.json."""

    model_config = ConfigDict(frozen=True)

    id: SkillId
    name: str
    parent_id: SkillId | None


class UnknownSkillError(KeyError):
    """Raised when a skill id is not in the graph."""

    def __init__(self, skill_id: SkillId) -> None:
        super().__init__(skill_id)
        self.skill_id = skill_id

    def __str__(self) -> str:
        return f"unknown skill id: {self.skill_id}"


class InvalidSkillGraphError(ValueError):
    """Raised when skills.json does not describe a forest."""


class SkillGraph:
    """Read-only lookups over the skill forest. Validated once, at construction."""

    def __init__(self, skills: Iterable[Skill]) -> None:
        by_id: dict[SkillId, Skill] = {}
        for skill in skills:
            if skill.id in by_id:
                raise InvalidSkillGraphError(f"duplicate skill id: {skill.id}")
            by_id[skill.id] = skill

        children: defaultdict[SkillId, list[Skill]] = defaultdict(list)
        for skill in by_id.values():
            if skill.parent_id is None:
                continue
            if skill.parent_id not in by_id:
                raise InvalidSkillGraphError(
                    f"skill {skill.id} has unknown parent {skill.parent_id}"
                )
            children[skill.parent_id].append(skill)

        self._by_id: Mapping[SkillId, Skill] = MappingProxyType(by_id)
        self._children: Mapping[SkillId, tuple[Skill, ...]] = MappingProxyType(
            {pid: tuple(sorted(kids, key=lambda s: s.name)) for pid, kids in children.items()}
        )
        self._by_name: Mapping[str, Skill] = MappingProxyType(
            {skill.name.casefold(): skill for skill in by_id.values()}
        )
        for skill_id in by_id:
            self.ancestors(skill_id)  # raises on cycles

    def __len__(self) -> int:
        return len(self._by_id)

    def __contains__(self, skill_id: object) -> bool:
        return skill_id in self._by_id

    def __iter__(self) -> Iterator[Skill]:
        return iter(self._by_id.values())

    def get(self, skill_id: SkillId) -> Skill:
        try:
            return self._by_id[skill_id]
        except KeyError:
            raise UnknownSkillError(skill_id) from None

    def find_by_name(self, name: str) -> Skill | None:
        """Case-insensitive exact match on the skill name."""
        return self._by_name.get(name.strip().casefold())

    def parent(self, skill_id: SkillId) -> Skill | None:
        skill = self.get(skill_id)
        return None if skill.parent_id is None else self._by_id[skill.parent_id]

    def children(self, skill_id: SkillId) -> Sequence[Skill]:
        self.get(skill_id)
        return self._children.get(skill_id, ())

    def ancestors(self, skill_id: SkillId) -> list[Skill]:
        """Parent first, root last."""
        chain: list[Skill] = []
        seen = {skill_id}
        current = self.parent(skill_id)
        while current is not None:
            if current.id in seen:
                raise InvalidSkillGraphError(f"cycle through skill {current.id}")
            seen.add(current.id)
            chain.append(current)
            current = self.parent(current.id)
        return chain

    def depth(self, skill_id: SkillId) -> int:
        """0 for a root skill, 1 for its children, and so on."""
        return len(self.ancestors(skill_id))

    def search(self, query: str, *, limit: int = 8) -> list[Skill]:
        """Case-insensitive search: names starting with the query first, then containing it."""
        needle = query.strip().casefold()
        if not needle:
            return []
        hits = [s for s in self._by_id.values() if needle in s.name.casefold()]
        hits.sort(key=lambda s: (not s.name.casefold().startswith(needle), len(s.name), s.name))
        return hits[:limit]

    def sorted_by_name(self) -> list[Skill]:
        return sorted(self._by_id.values(), key=lambda s: s.name.casefold())


_SKILL_LIST = TypeAdapter(list[Skill])


def parse_skill_graph(raw_json: str | bytes) -> SkillGraph:
    """Validate raw skills.json content and build the graph."""
    return SkillGraph(_SKILL_LIST.validate_json(raw_json))


def load_skill_graph(path: Path) -> SkillGraph:
    return parse_skill_graph(path.read_bytes())
