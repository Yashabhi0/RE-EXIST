"""Offline continuity checks at the real GitHub transport and saved dossier boundaries."""

from datetime import UTC, datetime

import httpx
import pytest

from reexist.dossiers import OpportunityDossier, render_json, render_markdown
from reexist.dossiers.saved import load_dossier
from reexist.memory import InvestigationRepository, SQLiteDatabase
from reexist.models import InvestigationRequest, InvestigationResult
from reexist.runtime import InvestigationRuntime


@pytest.mark.parametrize("mode", ["beforelife", "explore"])
@pytest.mark.parametrize(
    ("objective", "headline", "detail"),
    [
        ("Docker build cache invalidation", "Broken CI", "BuildKit"),
        ("Docker build cache invalidation", "Another failure", "BuildKit"),
        ("Python lockfile drift", "Dependency installation failures", "Poetry"),
        ("API rate limit handling", "Generic API failures", "Redis"),
    ],
)
async def test_context_through_repository_search(tmp_path, mode, objective, headline, detail):
    statement = f"{objective} fails with {detail}."
    queries = {}
    calls = []
    now = datetime.now(UTC).isoformat()

    def transport(component):
        def respond(request):
            calls.append(request.url.path)
            items = []
            if request.url.path == "/search/issues":
                items.append(
                    dict(
                        id=42,
                        number=42,
                        title=headline,
                        body=f"Environment notes. {statement} " + "unrelated " * 200,
                        state="open",
                        created_at=now,
                        updated_at=now,
                        repository_url="https://api.github.com/repos/org/tool",
                        html_url="https://github.com/org/tool/issues/42",
                    )
                )
            if request.url.path == "/search/repositories":
                queries.setdefault(component, []).append(request.url.params["q"])
            return httpx.Response(
                200,
                json=dict(items=items, hits=[], total_count=len(items), incomplete_results=False),
            )

        return httpx.MockTransport(respond)

    path = tmp_path / "context.sqlite3"
    db = SQLiteDatabase(path)
    db.initialize()
    request = InvestigationRequest(mode=mode, objective=objective, budget={"max_requests": 50})
    try:
        result = await InvestigationRuntime(
            database=db, web_search=False, transports=transport
        ).investigate(request)
    finally:
        db.close()
    assert request.objective == objective
    assert not result.errors
    assert len(calls) <= request.budget.max_requests
    assert result.beforelife_assessment.primary_cluster.canonical_title == headline
    if mode == "explore":
        assert result.cross_lifecycle.problems
        assert 1 <= len(queries["relationship_github"]) <= 6
        for query in queries["relationship_github"]:
            words = query.lower().replace("-", " ").replace("topic:", "").split()
            assert set(objective.lower().split()) <= set(words)
            assert detail.lower() in words
            assert len(query) <= 256
        assert statement in result.cross_lifecycle.problems[0].cluster.summary
    assert queries["beforelife"] == [f"{objective} {detail.lower()}"]

    db = SQLiteDatabase(path)
    db.initialize()
    try:
        repository = InvestigationRepository(db)
        original, restored, _ = repository.get_saved(result.investigation_id)
        assert (
            InvestigationRequest.model_validate_json(original.model_dump_json()).objective
            == objective
        )
        # Persistence reassigns child evidence to the parent investigation.
        decoded = InvestigationResult.model_validate_json(restored.model_dump_json())
        fields = {"beforelife_assessment", "cross_lifecycle"}
        assert decoded.model_dump(mode="json", include=fields) == result.model_dump(
            mode="json", include=fields
        )
        dossier = load_dossier(repository, result.investigation_id)
        exported = OpportunityDossier.model_validate_json(render_json(dossier))
        assert exported.objective == objective
        assert statement in exported.creation.problem.summary
        assert exported.creation.problem.canonical_title == headline
        markdown = render_markdown(dossier)
        assert all(value in markdown for value in (objective, headline, statement))
    finally:
        db.close()


def test_legacy_record_without_details(tmp_path):
    db = SQLiteDatabase(tmp_path / "legacy.sqlite3")
    db.initialize()
    try:
        request = InvestigationRequest(mode="beforelife", objective="Python lockfile drift")
        result = InvestigationResult(
            request_id=request.request_id,
            mode="beforelife",
            status="completed",
            verdict="investigate",
            started_at=request.created_at,
            completed_at=datetime.now(UTC),
            summary="No observations found.",
        )
        repository = InvestigationRepository(db)
        repository.save_result(request, result)
        dossier = load_dossier(repository, result.investigation_id)
        assert dossier.objective == request.objective
        assert dossier.creation is None or dossier.creation.problem is None
    finally:
        db.close()
