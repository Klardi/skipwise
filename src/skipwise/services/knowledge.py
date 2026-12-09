"""The read-only reference data every use case needs, loaded once at startup."""

from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from skipwise.agent.fallback import KitTemplates, load_kit_templates
from skipwise.domain.goals import GoalCatalog, load_goal_catalog
from skipwise.domain.skills import SkillGraph, load_skill_graph
from skipwise.domain.transfer import TransferPairs, load_transfer_pairs


@dataclass(frozen=True, slots=True)
class Knowledge:
    graph: SkillGraph
    catalog: GoalCatalog
    pairs: TransferPairs
    templates: KitTemplates


EXTENSION = Path(str(files("skipwise") / "data" / "skills_extended.json"))


def load_knowledge(skills_path: Path, extension: Path | None = EXTENSION) -> Knowledge:
    """The organisers' skills.json plus the extension (D24) unless told otherwise."""
    graph = load_skill_graph(skills_path, extension)
    return Knowledge(
        graph=graph,
        catalog=load_goal_catalog(graph),
        pairs=load_transfer_pairs(graph),
        templates=load_kit_templates(graph),
    )
