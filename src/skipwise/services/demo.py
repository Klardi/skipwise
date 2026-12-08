"""Fictional demo profiles, so a fresh install has something to show in seconds."""

from sqlmodel import Session

from skipwise.db import repository as repo
from skipwise.db.repository import ProfileId
from skipwise.domain.goals import Goal, GoalKind
from skipwise.domain.profile import KnownSkill, SkillProfile
from skipwise.services import planner
from skipwise.services.knowledge import Knowledge

PHP_DEV_NAME = "Demo: JS/PHP developer"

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
    """Create a JS/PHP developer and a newcomer with the same goal; returns the first id.

    Seeding twice creates nothing new: the existing demo profile is returned. The goal is
    analysed by the rules, so loading the demo never waits on the network.
    """
    existing = {p.display_name: p.id for p in repo.list_profiles(session)}
    if PHP_DEV_NAME in existing:
        return existing[PHP_DEV_NAME]
    php_dev = SkillProfile(
        display_name=PHP_DEV_NAME,
        years_experience=8,
        hours_per_week=8,
        skills=_known(
            kb, {"PHP": 4, "Laravel": 4, "JavaScript": 4, "MySQL": 3, "Docker": 2, "Git": 4}
        ),
    )
    newcomer = SkillProfile(
        display_name="Demo: newcomer",
        years_experience=0,
        hours_per_week=8,
        skills=_known(kb, {"HTML": 2, "Git": 1}),
    )
    ids = [planner.create_profile(session, profile, kb) for profile in (php_dev, newcomer)]
    for profile_id in ids:
        planner.set_goal(session, kb, profile_id, _DEMO_GOAL)
    return ids[0]
