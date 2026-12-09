"""The skill graph: a forest of skills linked by parent_id, loaded from skills.json.

The organisers' skills.json gives id, name and parent. data/skills_extended.json (D24) adds
several hundred skills with a kind, aliases, real prerequisites (builds_on), related skills,
a size and a short history, and marks which of the organisers' skills are categories.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

type SkillId = int


class SkillKind(StrEnum):
    LANGUAGE = "language"
    FRAMEWORK = "framework"
    LIBRARY = "library"
    PLATFORM = "platform"
    TOOL = "tool"
    DATABASE = "database"
    CLOUD = "cloud"
    PRACTICE = "practice"
    CATEGORY = "category"  # a bucket of skills, never learned as one step


class SkillSize(StrEnum):
    """Effort to reach a working level, relative to a typical framework."""

    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"

    @property
    def factor(self) -> float:
        return {SkillSize.SMALL: 0.6, SkillSize.MEDIUM: 1.0, SkillSize.LARGE: 1.5}[self]


class Skill(BaseModel):
    """One node of the skill graph. skills.json gives the first three fields; the rest
    come from the extension file and default to "a plain skill" for the organisers' ones."""

    model_config = ConfigDict(frozen=True)

    id: SkillId
    name: str
    parent_id: SkillId | None
    kind: SkillKind | None = None
    size: SkillSize = SkillSize.MEDIUM
    aliases: tuple[str, ...] = ()
    builds_on: tuple[SkillId, ...] = ()  # real prerequisites, beyond the parent
    related: tuple[SkillId, ...] = ()  # knowledge transfers between these (both ways)
    history: str = ""
    ordinary_word: bool = False  # also an English word: match only case-exactly

    @property
    def is_category(self) -> bool:
        return self.kind is SkillKind.CATEGORY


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
        related: defaultdict[SkillId, set[SkillId]] = defaultdict(set)
        for skill in by_id.values():
            for other in (*skill.builds_on, *skill.related):
                if other not in by_id:
                    raise InvalidSkillGraphError(f"skill {skill.id} links to unknown {other}")
            for other in skill.related:
                related[skill.id].add(other)
                related[other].add(skill.id)
        self._related: Mapping[SkillId, frozenset[SkillId]] = MappingProxyType(
            {k: frozenset(v) for k, v in related.items()}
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

    def prerequisites(
        self, skill_id: SkillId, *, skip: frozenset[SkillId] = frozenset()
    ) -> list[Skill]:
        """What must be learned first, nearest first: the skill's builds_on and its parent
        (unless the parent is a category), and theirs in turn. A skill in `skip` is left
        out, and so is everything only reachable through it."""
        order: list[Skill] = []
        seen = {skill_id}
        frontier = [skill_id]
        while frontier:
            current = self.get(frontier.pop(0))
            parent = self.parent(current.id)
            direct = [*current.builds_on]
            if parent is not None and not parent.is_category:
                direct.insert(0, parent.id)
            for other in direct:
                if other in seen or other in skip:
                    continue
                seen.add(other)
                order.append(self._by_id[other])
                frontier.append(other)
        return order

    def related(self, skill_id: SkillId) -> frozenset[SkillId]:
        """Skills linked as related, in either direction."""
        self.get(skill_id)
        return self._related.get(skill_id, frozenset())

    def depth(self, skill_id: SkillId) -> int:
        """0 for a root skill, 1 for its children, and so on."""
        return len(self.ancestors(skill_id))

    def search(self, query: str, *, limit: int = 8) -> list[Skill]:
        """Case-insensitive search: names starting with the query first, then containing it."""
        needle = query.strip().casefold()
        if not needle:
            return []

        def rank(s: Skill) -> tuple[int, int, str] | None:
            name = s.name.casefold()
            if name.startswith(needle):
                return (0, len(s.name), s.name)
            if needle in name:
                return (1, len(s.name), s.name)
            if any(needle == a.casefold() or a.casefold().startswith(needle) for a in s.aliases):
                return (2, len(s.name), s.name)
            return None

        ranked = [(r, s) for s in self._by_id.values() if (r := rank(s)) is not None]
        ranked.sort(key=lambda pair: (pair[1].is_category, pair[0]))
        return [s for _, s in ranked[:limit]]

    def sorted_by_name(self) -> list[Skill]:
        return sorted(self._by_id.values(), key=lambda s: s.name.casefold())


_SKILL_LIST = TypeAdapter(list[Skill])


class _ExtendedSkill(BaseModel):
    """One skill of skills_extended.json; references are names, resolved on load."""

    id: SkillId
    name: str = Field(min_length=1)
    parent: str | None
    kind: SkillKind
    aliases: tuple[str, ...] = ()
    builds_on: tuple[str, ...] = ()
    related: tuple[str, ...] = ()
    size: SkillSize
    history: str = Field(max_length=240)
    ordinary_word: bool = False


class _Extension(BaseModel):
    categories: tuple[str, ...]
    skills: tuple[_ExtendedSkill, ...]


def extend(base: Sequence[Skill], raw_json: str | bytes) -> list[Skill]:
    """The organisers' skills plus the extension, every name resolved to an id."""
    extension = _Extension.model_validate_json(raw_json)
    ids = {s.name.casefold(): s.id for s in base} | {
        s.name.casefold(): s.id for s in extension.skills
    }

    def resolve(name: str, owner: str) -> SkillId:
        try:
            return ids[name.casefold()]
        except KeyError:
            raise InvalidSkillGraphError(f"{owner} names unknown skill {name!r}") from None

    categories = {resolve(n, "categories") for n in extension.categories}
    skills = [
        s.model_copy(update={"kind": SkillKind.CATEGORY}) if s.id in categories else s for s in base
    ]
    for e in extension.skills:
        skills.append(
            Skill(
                id=e.id,
                name=e.name,
                parent_id=resolve(e.parent, e.name) if e.parent else None,
                kind=e.kind,
                size=e.size,
                aliases=e.aliases,
                builds_on=tuple(resolve(n, e.name) for n in e.builds_on),
                related=tuple(resolve(n, e.name) for n in e.related),
                history=e.history,
                ordinary_word=e.ordinary_word,
            )
        )
    return skills


def parse_skill_graph(raw_json: str | bytes, extension: str | bytes | None = None) -> SkillGraph:
    """Validate raw skills.json content (and the extension, if given) and build the graph."""
    base = _SKILL_LIST.validate_json(raw_json)
    return SkillGraph(extend(base, extension) if extension is not None else base)


def load_skill_graph(path: Path, extension: Path | None = None) -> SkillGraph:
    return parse_skill_graph(
        path.read_bytes(), extension.read_bytes() if extension is not None else None
    )
