"""A16.07 — Live provider and evidence integrity validation.

Exercises evidence URL validity, claim content, timestamps, package identity
mapping, and the distinction between "no known vulnerabilities returned" and
"OSV provider unavailable". All tests use mocked transports to remain
deterministic and network-free.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from reexist.afterlife.dependencies.inventory import build_dependency_inventory
from reexist.afterlife.dependencies.vulnerabilities import (
    VulnerabilityExposureStatus,
    assess_dependency_vulnerabilities,
)
from reexist.afterlife.investigation import AfterlifePipeline, open_investigation_pipeline
from reexist.intelligence.github import GitHubClient
from reexist.intelligence.osv import OSVClient, OSVConfig
from reexist.intelligence.pypi import PyPIClient
from reexist.models import (
    InvestigationMode,
    InvestigationRequest,
    InvestigationStatus,
    SourceType,
)

# ---------------------------------------------------------------------------
# Shared fixtures
# ---------------------------------------------------------------------------


def _pypi_response(
    name: str = "httpx",
    version: str = "0.29.0",
    source_url: str = "https://github.com/encode/httpx",
) -> dict:
    return {
        "info": {
            "name": name,
            "version": version,
            "summary": "The next generation HTTP client.",
            "requires_python": ">=3.8",
            "project_urls": {"Source": source_url, "Homepage": "https://www.python-httpx.org"},
        },
        "releases": {
            version: [
                {
                    "upload_time_iso_8601": "2024-11-01T00:00:00Z",
                    "yanked": False,
                    "requires_python": ">=3.8",
                }
            ]
        },
    }


def _osv_advisory_response(pkg: str = "httpx", advisory_id: str = "GHSA-test-0001") -> dict:
    return {
        "vulns": [
            {
                "id": advisory_id,
                "summary": f"Test vulnerability in {pkg}",
                "details": "A test advisory for integration verification.",
                "aliases": [f"CVE-2024-{advisory_id[-4:]}"],
                "published": "2024-01-01T00:00:00Z",
                "modified": "2024-06-01T00:00:00Z",
                "affected": [
                    {
                        "package": {"ecosystem": "PyPI", "name": pkg},
                        "ranges": [{"type": "ECOSYSTEM", "events": [{"fixed": "0.29.1"}]}],
                    }
                ],
            }
        ]
    }


def _make_github_handler(
    full_name: str = "encode/httpx",
    pushed_days_ago: int = 60,
    pyproject_name: str = "httpx",
    pyproject_version: str = "0.29.0",
) -> httpx.MockTransport:
    import base64

    now = datetime.now(UTC)
    pyproject_content = (
        f'[project]\nname = "{pyproject_name}"\n'
        f'version = "{pyproject_version}"\n'
        f'dependencies = ["{pyproject_name}=={pyproject_version}"]\n'
    )
    pyproject_b64 = base64.b64encode(pyproject_content.encode()).decode()
    readme_b64 = base64.b64encode(b"# httpx\n\nA next-gen HTTP client.\n").decode()
    lic_b64 = base64.b64encode(b"BSD License").decode()

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == f"/repos/{full_name}":
            return httpx.Response(
                200,
                json={
                    "id": 42,
                    "name": full_name.split("/")[1],
                    "full_name": full_name,
                    "owner": {"login": full_name.split("/")[0]},
                    "html_url": f"https://github.com/{full_name}",
                    "language": "Python",
                    "default_branch": "main",
                    "created_at": (now - timedelta(days=1800)).isoformat(),
                    "updated_at": (now - timedelta(days=pushed_days_ago + 5)).isoformat(),
                    "pushed_at": (now - timedelta(days=pushed_days_ago)).isoformat(),
                    "open_issues_count": 2,
                    "archived": False,
                    "license": {
                        "key": "bsd-3-clause",
                        "name": "BSD 3-Clause",
                        "spdx_id": "BSD-3-Clause",
                    },
                },
            )
        if path == f"/repos/{full_name}/commits":
            return httpx.Response(
                200,
                json=[
                    {
                        "sha": "abc1234567890",
                        "commit": {
                            "message": "release: 0.29.0",
                            "author": {
                                "name": "Tom",
                                "date": (now - timedelta(days=pushed_days_ago)).isoformat(),
                            },
                        },
                    }
                ],
            )
        if path == f"/repos/{full_name}/releases":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 1,
                        "tag_name": "v0.29.0",
                        "created_at": (now - timedelta(days=pushed_days_ago)).isoformat(),
                        "html_url": f"https://github.com/{full_name}/releases/tag/v0.29.0",
                    }
                ],
            )
        if path == f"/repos/{full_name}/issues":
            return httpx.Response(200, json=[])
        if path == f"/repos/{full_name}/pulls":
            return httpx.Response(200, json=[])
        if path == f"/repos/{full_name}/forks":
            return httpx.Response(200, json=[])
        if path == f"/repos/{full_name}/readme":
            return httpx.Response(
                200,
                json={
                    "name": "README.md",
                    "path": "README.md",
                    "sha": "aaa1111",
                    "size": 30,
                    "type": "file",
                    "encoding": "base64",
                    "content": readme_b64,
                },
            )
        if path == f"/repos/{full_name}/git/trees/abc1234567890":
            return httpx.Response(
                200,
                json={
                    "sha": "deadbeef1234",
                    "truncated": False,
                    "tree": [
                        {
                            "path": "pyproject.toml",
                            "mode": "100644",
                            "type": "blob",
                            "sha": "bbb2222",
                            "size": len(pyproject_content),
                        }
                    ],
                },
            )
        if path == f"/repos/{full_name}/contents/pyproject.toml":
            return httpx.Response(
                200,
                json={
                    "name": "pyproject.toml",
                    "path": "pyproject.toml",
                    "sha": "bbb2222",
                    "size": len(pyproject_content),
                    "type": "file",
                    "encoding": "base64",
                    "content": pyproject_b64,
                },
            )
        if path == f"/repos/{full_name}/license":
            return httpx.Response(
                200,
                json={
                    "name": "LICENSE",
                    "path": "LICENSE",
                    "sha": "ccc3333",
                    "size": 11,
                    "encoding": "base64",
                    "content": lic_b64,
                    "license": {
                        "key": "bsd-3-clause",
                        "name": "BSD 3-Clause",
                        "spdx_id": "BSD-3-Clause",
                    },
                },
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


# ---------------------------------------------------------------------------
# A16.07 — Evidence URL and claim integrity
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_evidence_records_carry_valid_https_source_urls() -> None:
    """Every evidence record in a completed investigation has a reachable HTTPS URL."""
    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Verify evidence URL integrity for encode/httpx",
        target_repository="encode/httpx",
    )
    async with GitHubClient(
        http_transport=_make_github_handler("encode/httpx", pushed_days_ago=60)
    ) as gh:
        result = await AfterlifePipeline(gh).investigate(req)

    assert result.evidence, "Investigation should produce at least one evidence record"
    for record in result.evidence:
        url = str(record.source_url)
        assert url.startswith("https://"), f"Evidence URL is not HTTPS: {url}"
        assert len(record.claim) > 0, "Every evidence record must have a non-empty claim"
        assert record.investigation_id == result.investigation_id, (
            f"Evidence investigation_id mismatch: {record.evidence_id}"
        )
        assert record.retrieved_at is not None, "Evidence must carry a retrieval timestamp"


@pytest.mark.integration
async def test_evidence_ids_are_unique_within_investigation() -> None:
    """No two evidence records within a single investigation share an evidence_id."""
    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Check evidence deduplication",
        target_repository="encode/httpx",
    )
    async with GitHubClient(
        http_transport=_make_github_handler("encode/httpx", pushed_days_ago=60)
    ) as gh:
        result = await AfterlifePipeline(gh).investigate(req)

    ids = [r.evidence_id for r in result.evidence]
    assert len(ids) == len(set(ids)), (
        f"Duplicate evidence IDs found: {[i for i in ids if ids.count(i) > 1]}"
    )


@pytest.mark.integration
async def test_evidence_source_types_match_provider_origins() -> None:
    """GitHub evidence records carry GITHUB_* source types; OSV records carry OSV_ADVISORY."""
    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Verify provider-to-source-type mapping",
        target_repository="encode/httpx",
    )
    osv_calls: list[str] = []

    def osv_handler(request: httpx.Request) -> httpx.Response:
        osv_calls.append(request.url.path)
        return httpx.Response(200, json=_osv_advisory_response("httpx"))

    async with (
        GitHubClient(http_transport=_make_github_handler("encode/httpx", pushed_days_ago=60)) as gh,
        OSVClient(http_transport=httpx.MockTransport(osv_handler)) as osv,
    ):
        pipeline = AfterlifePipeline(gh, osv_client=osv)
        result = await pipeline.investigate(req)

    github_records = [r for r in result.evidence if str(r.source_type).startswith("github")]
    osv_records = [r for r in result.evidence if r.source_type == SourceType.OSV_ADVISORY]

    assert github_records, "Should have at least one GitHub evidence record"
    # OSV advisory was returned — should appear in evidence
    if osv_calls:
        assert osv_records, "OSV advisory response should produce OSV_ADVISORY evidence records"
        for rec in osv_records:
            assert "osv.dev" in str(rec.source_url), (
                f"OSV evidence URL should reference osv.dev: {rec.source_url}"
            )


# ---------------------------------------------------------------------------
# A16.07 — Package identity mapping
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_pypi_package_name_derived_from_manifest() -> None:
    """The PyPI package name is extracted from pyproject.toml, not invented."""
    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Verify PyPI identity mapping",
        target_repository="encode/httpx",
    )
    pypi_queries: list[str] = []

    def pypi_handler(request: httpx.Request) -> httpx.Response:
        pypi_queries.append(request.url.path)
        name = request.url.path.rstrip("/json").rstrip("/").split("/")[-1]
        return httpx.Response(200, json=_pypi_response(name=name, version="0.29.0"))

    async with (
        GitHubClient(
            http_transport=_make_github_handler(
                "encode/httpx", pushed_days_ago=60, pyproject_name="httpx"
            )
        ) as gh,
        PyPIClient(http_transport=httpx.MockTransport(pypi_handler)) as pypi,
    ):
        pipeline = AfterlifePipeline(gh, pypi_client=pypi)
        result = await pipeline.investigate(req)

    # The package name from the manifest should be used for PyPI lookup.
    assert any("/pypi/httpx/json" in q or "/pypi/tool/json" in q for q in pypi_queries), (
        f"Expected a PyPI query for the manifest package name. Queries: {pypi_queries}"
    )
    pypi_records = [r for r in result.evidence if r.source_type == SourceType.PYPI_PACKAGE]
    assert pypi_records, "PyPI lookup should produce PYPI_PACKAGE evidence"
    for rec in pypi_records:
        assert "pypi.org" in str(rec.source_url), (
            f"PyPI evidence URL should reference pypi.org: {rec.source_url}"
        )


@pytest.mark.integration
async def test_pypi_package_link_verification_does_not_fabricate_identity() -> None:
    """When PyPI project_urls Source does not match the GitHub slug, no identity claim is made."""
    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Verify PyPI identity is not fabricated",
        target_repository="org/mypkg",
    )

    def pypi_handler(request: httpx.Request) -> httpx.Response:
        # Return a package whose Source URL points to a *different* GitHub repo.
        return httpx.Response(
            200,
            json=_pypi_response(
                name="mypkg",
                version="1.0.0",
                source_url="https://github.com/other/completelydifferent",
            ),
        )

    async with (
        GitHubClient(
            http_transport=_make_github_handler(
                "org/mypkg", pushed_days_ago=400, pyproject_name="mypkg"
            )
        ) as gh,
        PyPIClient(http_transport=httpx.MockTransport(pypi_handler)) as pypi,
    ):
        pipeline = AfterlifePipeline(gh, pypi_client=pypi)
        result = await pipeline.investigate(req)

    # Investigation completes; PyPI evidence is preserved.
    assert result.status in {InvestigationStatus.COMPLETED, InvestigationStatus.PARTIAL}
    # The mismatched source URL is an observable fact, not a blocker; the investigation
    # should not crash and should not fabricate a confirmed identity link.
    pypi_records = [r for r in result.evidence if r.source_type == SourceType.PYPI_PACKAGE]
    for rec in pypi_records:
        # Claims must not assert that the GitHub repo IS the PyPI package when
        # the Source URL contradicts it.
        assert "confirmed" not in rec.claim.lower() or "mismatch" in rec.claim.lower(), (
            f"Unexpected identity claim: {rec.claim}"
        )


# ---------------------------------------------------------------------------
# A16.07 — OSV: no vulnerabilities vs. provider unavailable
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_empty_osv_response_records_no_known_vulns_not_safe() -> None:
    """An empty OSV vulns list is recorded as NO_KNOWN_VULNERABILITIES_RETURNED, not 'safe'."""
    from reexist.afterlife.archaeology.manifests import ParsedManifest

    # Build a minimal inventory with one pinned dependency.
    inventory = build_dependency_inventory(
        [
            ParsedManifest(
                file_path="pyproject.toml",
                format="pyproject.toml",
                dependencies=["requests==2.31.0"],
            )
        ]
    )

    def osv_handler(_: httpx.Request) -> httpx.Response:
        # Explicitly empty — OSV found nothing for this query.
        return httpx.Response(200, json={})

    async with OSVClient(http_transport=httpx.MockTransport(osv_handler)) as osv:
        assessment = await assess_dependency_vulnerabilities(
            inventory, osv_client=osv, investigation_id="inv-no-vulns"
        )

    assert assessment.items
    item = assessment.items[0]
    assert item.status == VulnerabilityExposureStatus.NO_KNOWN_VULNERABILITIES_RETURNED, (
        "An empty OSV response must not be classified as CONFIRMED safe"
    )
    assert not item.advisories, "No advisories should be recorded from an empty response"
    assert any("not proof" in note.lower() for note in item.notes), (
        "The item note must disclaim that an empty result is not proof of absence"
    )


@pytest.mark.integration
async def test_missing_osv_client_records_unknown_not_safe() -> None:
    """When OSV is disabled, vulnerability exposure is UNKNOWN — not NO_KNOWN_VULNS."""
    from reexist.afterlife.archaeology.manifests import ParsedManifest

    inventory = build_dependency_inventory(
        [
            ParsedManifest(
                file_path="pyproject.toml",
                format="pyproject.toml",
                dependencies=["requests==2.31.0"],
            )
        ]
    )
    # osv_client=None simulates --disable-provider osv
    assessment = await assess_dependency_vulnerabilities(
        inventory, osv_client=None, investigation_id="inv-no-osv"
    )

    assert assessment.unknowns, "Disabled OSV should produce an unknown entry"
    assert all(item.status == VulnerabilityExposureStatus.UNKNOWN for item in assessment.items), (
        "All items should be UNKNOWN when OSV is disabled"
    )
    # No NO_KNOWN_VULNERABILITIES_RETURNED — that would imply the query was made.
    assert all(
        item.status != VulnerabilityExposureStatus.NO_KNOWN_VULNERABILITIES_RETURNED
        for item in assessment.items
    ), "UNKNOWN and NO_KNOWN_VULNERABILITIES_RETURNED are distinct states"


@pytest.mark.integration
async def test_osv_error_records_unknown_and_preserves_partial_assessment() -> None:
    """An OSV HTTP error records UNKNOWN for that package and an InvestigationError."""
    from reexist.afterlife.archaeology.manifests import ParsedManifest

    inventory = build_dependency_inventory(
        [
            ParsedManifest(
                file_path="pyproject.toml",
                format="pyproject.toml",
                dependencies=["requests==2.31.0", "urllib3==2.0.0"],
            )
        ]
    )
    call_count = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            # First dependency fails.
            return httpx.Response(500, json={"message": "internal error"})
        # Second dependency succeeds with an empty result.
        return httpx.Response(200, json={})

    async with OSVClient(
        config=OSVConfig(max_retries=0),
        http_transport=httpx.MockTransport(handler),
    ) as osv:
        assessment = await assess_dependency_vulnerabilities(
            inventory, osv_client=osv, investigation_id="inv-osv-err"
        )

    assert len(assessment.items) == 2
    assert assessment.errors, "HTTP error should be recorded as InvestigationError"
    assert assessment.items[0].status == VulnerabilityExposureStatus.UNKNOWN
    assert (
        assessment.items[1].status == VulnerabilityExposureStatus.NO_KNOWN_VULNERABILITIES_RETURNED
    )


# ---------------------------------------------------------------------------
# A16.07 — Evidence timestamps and reference integrity
# ---------------------------------------------------------------------------


@pytest.mark.integration
async def test_evidence_retrieval_timestamps_are_recent() -> None:
    """Evidence retrieval timestamps are within a generous window of the investigation start."""
    from reexist.models import utc_now

    before = utc_now()
    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Verify evidence timestamps",
        target_repository="encode/httpx",
    )
    async with GitHubClient(
        http_transport=_make_github_handler("encode/httpx", pushed_days_ago=60)
    ) as gh:
        result = await AfterlifePipeline(gh).investigate(req)
    after = utc_now()

    for record in result.evidence:
        assert record.retrieved_at >= before, (
            f"Evidence {record.evidence_id} timestamp predates investigation start"
        )
        assert record.retrieved_at <= after, (
            f"Evidence {record.evidence_id} timestamp is in the future"
        )


@pytest.mark.integration
async def test_feasibility_evidence_refs_resolve_to_evidence_records() -> None:
    """Every evidence_ref in feasibility resolves to an evidence record in the result."""
    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Verify feasibility reference integrity",
        target_repository="encode/httpx",
    )
    osv_calls: list[str] = []

    def osv_handler(request: httpx.Request) -> httpx.Response:
        osv_calls.append(request.url.path)
        return httpx.Response(200, json={})

    async with (
        GitHubClient(
            http_transport=_make_github_handler("encode/httpx", pushed_days_ago=400)
        ) as gh,
        OSVClient(http_transport=httpx.MockTransport(osv_handler)) as osv,
    ):
        result = await AfterlifePipeline(gh, osv_client=osv).investigate(req)

    if result.feasibility and result.feasibility.evidence_refs:
        evidence_ids = {r.evidence_id for r in result.evidence}
        for ref in result.feasibility.evidence_refs:
            assert ref.evidence_id in evidence_ids, (
                f"Feasibility evidence_ref {ref.evidence_id!r} has no matching evidence record"
            )


@pytest.mark.integration
async def test_investigation_result_serializes_to_valid_json() -> None:
    """The InvestigationResult round-trips through JSON without data loss."""
    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Verify JSON serialization",
        target_repository="encode/httpx",
    )
    async with GitHubClient(
        http_transport=_make_github_handler("encode/httpx", pushed_days_ago=60)
    ) as gh:
        result = await AfterlifePipeline(gh).investigate(req)

    raw = result.model_dump_json()
    parsed = json.loads(raw)
    assert parsed["investigation_id"] == result.investigation_id
    assert parsed["status"] == result.status.value
    assert len(parsed["evidence"]) == len(result.evidence)
    # No ANSI sequences in JSON output.
    assert "\x1b[" not in raw, "JSON output must not contain ANSI escape sequences"


@pytest.mark.integration
async def test_composed_pipeline_evidence_has_consistent_investigation_id() -> None:
    """All evidence records in a composed investigation share the same investigation_id."""
    req = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective="Verify evidence investigation_id consistency",
        target_repository="encode/httpx",
    )

    def osv_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_osv_advisory_response("httpx"))

    async with open_investigation_pipeline(
        req,
        osv=OSVConfig(),
        transport_factory=lambda provider: (
            _make_github_handler("encode/httpx", pushed_days_ago=60)
            if provider == "github"
            else httpx.MockTransport(osv_handler)
        ),
    ) as pipeline:
        result = await pipeline.investigate(req)

    assert result.evidence
    inv_ids = {r.investigation_id for r in result.evidence}
    assert len(inv_ids) == 1, f"All evidence must share one investigation_id; found: {inv_ids}"
    assert result.investigation_id in inv_ids
