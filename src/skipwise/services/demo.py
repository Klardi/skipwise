"""Fictional demo profiles, so a fresh install has something to show in seconds."""

from sqlmodel import Session

from skipwise.db.repository import ProfileId
from skipwise.domain.goals import Goal, GoalKind
from skipwise.domain.profile import KnownSkill, SkillProfile
from skipwise.services import planner
from skipwise.services.knowledge import Knowledge

_DEMO_GOAL = Goal(
    kind=GoalKind.ROLE,
    text=(
        "Fictional job post: Python backend developer. Build REST API services with FastAPI "
        "and Django on PostgreSQL, shipped in Docker."
    ),
)


def _known(kb: Knowledge, levels: dict[str, int]) -> tuple[KnownSkill, ...]:
    """Skills by name; a typo fails loudly instead of seeding a half profile."""
    skills = []
    for name, level in levels.items():
        skill = kb.graph.find_by_name(name)
        if skill is None:
            raise LookupError(f"demo skill {name!r} is not in the skill graph")
        skills.append(KnownSkill(skill_id=skill.id, level=level))
    return tuple(skills)


def seed_demo_profiles(session: Session, kb: Knowledge) -> ProfileId:
    """Create a JS/PHP developer and a newcomer with the same goal; returns the first id."""
    php_dev = SkillProfile(
        display_name="Demo: JS/PHP developer",
        years_experience=8,
        hours_per_week=8,
        skills=_known(
            kb, {"PHP": 4, "Laravel": 4, "JavaScript": 4, "MySQL": 3, "Docker": 2, "Git": 4}
        ),
        goal=_DEMO_GOAL,
    )
    newcomer = SkillProfile(
        display_name="Demo: newcomer",
        years_experience=0,
        hours_per_week=8,
        skills=_known(kb, {"HTML": 2, "Git": 1}),
        goal=_DEMO_GOAL,
    )
    first = planner.create_profile(session, php_dev, kb)
    planner.create_profile(session, newcomer, kb)
    return first
