"""Run the analysis panel for a goal (D20).

Round 1: the requirements analyst reads the goal; the rules read it too, and the two
readings are reconciled. The gaps and the path are built from that reading. Round 2: the
transfer analyst and the path strategist run in parallel on that path. No database session
enters a thread; the analysts get frozen values only. Nothing here writes.
"""

from concurrent.futures import ThreadPoolExecutor

from skipwise.agent.analysts import judge_transfer, plan_path, read_requirements
from skipwise.agent.findings import AgentSource
from skipwise.agent.llm import JsonLlm
from skipwise.agent.panel import (
    Check,
    PanelReport,
    Review,
    Verdict,
    confidence,
    profile_key,
    reconcile,
    review_strategy,
    review_transfer,
    review_understanding,
)
from skipwise.agent.rules import understand_by_rules
from skipwise.domain.gaps import GapAdjustments, analyze_gaps
from skipwise.domain.goals import Goal
from skipwise.domain.path import build_path
from skipwise.domain.profile import SkillProfile
from skipwise.services.knowledge import Knowledge

LONG_ROAD_HOURS = 300


def analyze(
    goal: Goal, profile: SkillProfile, edits: GapAdjustments, kb: Knowledge, llm: JsonLlm | None
) -> PanelReport:
    """Run the whole panel. Every analyst answers, from the AI or from the rules."""
    first = read_requirements(goal, kb.graph, kb.catalog, llm)
    checks: list[Check] = []
    if first.source is AgentSource.LLM:
        rules = understand_by_rules(goal, kb.graph, kb.catalog)
        understanding, checks = reconcile(first.finding, rules)
        first = first.model_copy(update={"finding": understanding})
    understanding = first.finding

    analysis = analyze_gaps(profile.levels, understanding.requirements, edits, kb.graph, kb.pairs)
    path = build_path(analysis.gaps, kb.graph, years_experience=profile.years_experience)
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="analyst") as pool:
        transfer_job = pool.submit(
            judge_transfer,
            goal=goal,
            profile=profile,
            analysis=analysis,
            graph=kb.graph,
            pairs=kb.pairs,
            llm=llm,
        )
        strategy_job = pool.submit(plan_path, goal=goal, profile=profile, path=path, llm=llm)
        transfer, strategy = transfer_job.result(), strategy_job.result()

    checks += review_understanding(understanding, goal)
    checks += review_transfer(transfer, path)
    checks += review_strategy(strategy, path)
    total = sum(s.est_hours for s in path)
    if total > LONG_ROAD_HOURS:
        checks.append(
            Check(
                verdict=Verdict.WARN,
                agent="panel",
                text=f"The path is {total} h. Consider focusing on the must-haves first.",
            )
        )
    rules_only = sum(r.source is AgentSource.RULES for r in (first, transfer, strategy))
    return PanelReport(
        understanding=first,
        transfer=transfer,
        strategy=strategy,
        review=Review(checks=tuple(checks), confidence=confidence(checks, rules_only)),
        profile_key=profile_key(profile),
    )
