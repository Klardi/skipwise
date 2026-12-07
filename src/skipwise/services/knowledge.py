"""The read-only reference data every use case needs, loaded once at startup."""

from dataclasses import dataclass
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


def load_knowledge(skills_path: Path) -> Knowledge:
    graph = load_skill_graph(skills_path)
    return Knowledge(
        graph=graph,
        catalog=load_goal_catalog(graph),
        pairs=load_transfer_pairs(graph),
        templates=load_kit_templates(graph),
    )
