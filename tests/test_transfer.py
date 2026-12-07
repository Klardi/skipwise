"""Transfer: siblings in the graph and curated cross-stack pairs."""

import pytest

from skipwise.domain.goals import UnknownCatalogSkillError
from skipwise.domain.skills import SkillGraph
from skipwise.domain.transfer import (
    TransferPairs,
    TransferVia,
    load_transfer_pairs,
    parse_transfer_pairs,
    transfer_sources,
)

PHP, LARAVEL, PYTHON, FASTAPI, DJANGO, MYSQL, POSTGRES = 1, 4, 75, 430, 57, 5, 14


@pytest.fixture(scope="module")
def pairs(graph: SkillGraph) -> TransferPairs:
    return load_transfer_pairs(graph)


def test_pairs_work_in_both_directions(pairs: TransferPairs) -> None:
    assert PYTHON in pairs[PHP]
    assert PHP in pairs[PYTHON]


def test_cross_stack_pair_transfers(graph: SkillGraph, pairs: TransferPairs) -> None:
    (source,) = transfer_sources(FASTAPI, {LARAVEL: 4}, graph, pairs)
    assert (source.name, source.via, source.level) == ("Laravel", TransferVia.CROSS_STACK, 4)


def test_sibling_transfers(graph: SkillGraph, pairs: TransferPairs) -> None:
    (source,) = transfer_sources(POSTGRES, {MYSQL: 3}, graph, pairs)
    assert (source.name, source.via) == ("MySQL", TransferVia.SIBLING)


def test_too_weak_a_skill_does_not_transfer(graph: SkillGraph, pairs: TransferPairs) -> None:
    assert transfer_sources(FASTAPI, {LARAVEL: 1}, graph, pairs) == ()


def test_strongest_first_and_cross_stack_wins_ties(graph: SkillGraph, pairs: TransferPairs) -> None:
    sources = transfer_sources(FASTAPI, {LARAVEL: 3, DJANGO: 3, PHP: 5}, graph, pairs)
    assert [s.name for s in sources] == ["Laravel", "Django"]


def test_unknown_names_in_pairs_are_rejected(graph: SkillGraph) -> None:
    with pytest.raises(UnknownCatalogSkillError, match="COBOL"):
        parse_transfer_pairs('{"pairs": [["PHP", "COBOL"]]}', graph)
