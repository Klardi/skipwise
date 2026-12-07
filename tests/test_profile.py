"""Skill profile: validation and immutable updates."""

import pytest
from pydantic import ValidationError

from skipwise.domain.goals import Goal, GoalKind
from skipwise.domain.profile import KnownSkill, SkillProfile
from skipwise.domain.skills import SkillGraph, UnknownSkillError

PHP, LARAVEL, PYTHON = 1, 4, 75


@pytest.fixture
def profile() -> SkillProfile:
    return SkillProfile(
        years_experience=8,
        skills=(KnownSkill(skill_id=PHP, level=4), KnownSkill(skill_id=LARAVEL, level=4)),
        goal=Goal(kind=GoalKind.STACK, text="Move to Python"),
    )


def test_levels_maps_skill_ids_to_levels(profile: SkillProfile) -> None:
    assert dict(profile.levels) == {PHP: 4, LARAVEL: 4}
    assert profile.levels.get(PYTHON, 0) == 0


def test_with_skill_adds_or_replaces_without_mutating(profile: SkillProfile) -> None:
    updated = profile.with_skill(PYTHON, 2).with_skill(PHP, 5)
    assert dict(updated.levels) == {PHP: 5, LARAVEL: 4, PYTHON: 2}
    assert dict(profile.levels) == {PHP: 4, LARAVEL: 4}


def test_without_skill(profile: SkillProfile) -> None:
    assert dict(profile.without_skill(LARAVEL).levels) == {PHP: 4}


def test_profile_is_frozen(profile: SkillProfile) -> None:
    with pytest.raises(ValidationError):
        setattr(profile, "years_experience", 3)  # noqa: B010  (bypass mypy on purpose)


@pytest.mark.parametrize(
    "data",
    [
        {"years_experience": -1},
        {"years_experience": 61},
        {"skills": [{"skill_id": PHP, "level": 0}]},
        {"skills": [{"skill_id": PHP, "level": 6}]},
        {"skills": [{"skill_id": PHP, "level": 2}, {"skill_id": PHP, "level": 3}]},
    ],
)
def test_invalid_profiles_are_rejected(data: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SkillProfile.model_validate(data)


def test_check_against_graph(graph: SkillGraph, profile: SkillProfile) -> None:
    profile.check_against(graph)
    with pytest.raises(UnknownSkillError):
        profile.with_skill(999999, 3).check_against(graph)
