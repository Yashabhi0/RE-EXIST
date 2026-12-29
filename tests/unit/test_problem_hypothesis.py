from reexist.afterlife.investigation.models import AfterlifeCandidateReport
from reexist.agent.problem_hypothesis import repository_problem_hypothesis
from reexist.models.cross_lifecycle import RelationshipStatus


def historic_report() -> AfterlifeCandidateReport:
    return AfterlifeCandidateReport.model_validate(
        {
            "repository": "org/tool",
            "history": {
                "repository": "org/tool",
                "timeline": {"repository": "org/tool"},
                "successors": {"repository": "org/tool"},
                "lifecycle": {
                    "repository": "org/tool",
                    "stated_purpose": "Detect lockfile drift before CI builds.",
                    "purpose_extracts": [
                        {
                            "kind": "purpose",
                            "source_url": "https://github.com/org/tool",
                            "source_label": "repository_description",
                            "extract": "Detect lockfile drift before CI builds.",
                        }
                    ],
                },
            },
        }
    )


def test_purpose_research_preserves_current_and_historical_timeframes() -> None:
    from datetime import UTC, datetime

    from test_repository_search import problem_result

    from reexist.beforelife.surviving_problem import (
        assess_surviving_demand,
        surviving_demand_request,
    )
    from reexist.models import InvestigationRequest
    from reexist.models.cross_lifecycle import SurvivingProblemStatus

    hypothesis = repository_problem_hypothesis(historic_report(), investigation_id="parent")
    assert hypothesis
    relationship, _ = hypothesis
    request = InvestigationRequest(mode="compare", objective="Compare recovery and creation")
    child = surviving_demand_request(request, relationship)
    assert child.objective == relationship.problem_description
    seeded = InvestigationRequest(
        mode="explore",
        objective="Python lockfile drift",
        target_repository=relationship.implementation.repository,
    )
    assert surviving_demand_request(seeded, relationship).objective == seeded.objective

    findings = problem_result()
    reference_time = datetime(2026, 1, 1, tzinfo=UTC)
    assert assess_surviving_demand(
        relationship, findings, as_of=reference_time
    ).surviving_problem is (SurvivingProblemStatus.UNKNOWN)
    for publication, expected in (
        (datetime(2025, 12, 1, tzinfo=UTC), SurvivingProblemStatus.CURRENT),
        (datetime(2023, 12, 1, tzinfo=UTC), SurvivingProblemStatus.HISTORICAL_ONLY),
    ):
        dated = findings.model_copy(
            update={
                "evidence": [findings.evidence[0].model_copy(update={"published_at": publication})]
            }
        )
        assessed = assess_surviving_demand(relationship, dated, as_of=reference_time)
        assert assessed.surviving_problem is expected
        assert assessed.evidence_refs[-1] == dated.evidence[0].to_reference()


def test_historic_purpose_creates_sourced_hypothesis_without_claiming_current_demand() -> None:
    report = historic_report()
    hypothesis = repository_problem_hypothesis(report, investigation_id="parent")
    assert hypothesis is not None
    relationship, records = hypothesis
    assert relationship.status is RelationshipStatus.PLAUSIBLE
    assert relationship.problem_description == "Detect lockfile drift before CI builds."
    assert relationship.evidence_refs == [records[0].to_reference()]
    assert records[0].investigation_id == "parent"
    assert (
        repository_problem_hypothesis(
            report.model_copy(update={"history": None}), investigation_id="parent"
        )
        is None
    )
