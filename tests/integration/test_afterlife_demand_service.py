"""Integration tests for SurvivingDemandService."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from reexist.afterlife.demand import DemandStatus, SurvivingDemandService
from reexist.intelligence.github import GitHubClient
from reexist.intelligence.pypi import PyPIClient


@pytest.mark.integration
async def test_surviving_demand_service_combines_github_and_verified_pypi() -> None:
    """Combines independent GitHub community signals with verified PyPI metadata."""
    recent = (datetime.now(UTC) - timedelta(days=5)).isoformat()

    def gh_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/repos/org/tool/issues":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 1,
                        "number": 10,
                        "title": "Python 3.12 compatibility fails",
                        "state": "open",
                        "html_url": "https://github.com/org/tool/issues/10",
                        "user": {"id": 10, "login": "alice"},
                        "created_at": "2025-01-01T00:00:00Z",
                        "updated_at": recent,
                    },
                    {
                        "id": 2,
                        "number": 11,
                        "title": "Still using in production, need Python 3.13 support",
                        "state": "open",
                        "html_url": "https://github.com/org/tool/issues/11",
                        "user": {"id": 11, "login": "bob"},
                        "created_at": "2025-02-01T00:00:00Z",
                        "updated_at": recent,
                    },
                ],
            )
        if request.url.path == "/repos/org/tool/pulls":
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    def pypi_handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "info": {
                    "name": "tool",
                    "version": "0.9.0",
                    "project_urls": {"Source": "https://github.com/org/tool"},
                    "package_url": "https://pypi.org/project/tool/",
                },
                "releases": {"0.9.0": [{"upload_time_iso_8601": "2023-01-01T00:00:00Z"}]},
            },
        )

    async with (
        GitHubClient(http_transport=httpx.MockTransport(gh_handler)) as gh,
        PyPIClient(http_transport=httpx.MockTransport(pypi_handler)) as pypi,
    ):
        service = SurvivingDemandService(gh, pypi_client=pypi)
        assessment = await service.assess(
            "org/tool",
            investigation_id="inv-dem-svc",
            pypi_package="tool",
        )

    assert assessment.status == DemandStatus.DEMONSTRATED
    assert assessment.independent_signal_count == 2
    assert len(assessment.evidence) == 3
    assert any("download counts" in u.lower() for u in assessment.unknowns)
