"""Shared profile, first discovery, and provider boundaries."""

import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from reexist.afterlife.discovery.models import DiscoveryResult
from reexist.beforelife.discovery.strategies import BeforelifeDiscoveryService
from reexist.cli.app import run_cli
from reexist.discovery.preferences import DiscoveryPreferences, resolve
from reexist.memory.profile import DeveloperProfile
from reexist.models import InvestigationRequest


def test_legacy_profile_and_replacement():
    assert not DeveloperProfile().setup_completed
    profile = DeveloperProfile.model_validate_json('{"languages":["Go"],"domains":[" CLI ","cli"]}')
    prefs = resolve(profile, languages=["Rust", "RUST"])
    assert prefs.languages == ["Rust"]
    assert prefs.domains == ["CLI"]
    assert profile.languages == ["Go"]
    assert "setup_completed" not in prefs.model_dump()


@pytest.fixture
def cli(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: pytest.fail("unexpected prompt"))
    return ["--db-path", str(tmp_path / "profile.db")]


def test_first_discovery_and_return(cli, monkeypatch, capsys):
    answers = iter([",", "Tools, tools", "Python", "CLI", "gaming", "MIT", "beginner"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    requests = []

    def capture(args, *, github, request):
        requests.append(request)
        return 0

    monkeypatch.setattr("reexist.cli.app._handle_research", capture)
    assert (
        run_cli([*cli, "beforelife", "discover", "Build tools", "--domain", "CI", "--no-save"]) == 0
    )
    assert requests[0].preferences.domains == ["CI"]
    assert not requests[0].languages
    assert run_cli([*cli, "explore", "Build tools"]) == 0
    saved = InvestigationRequest.model_validate_json(requests[1].model_dump_json())
    assert saved.preferences.domains == ["Tools"]
    assert saved.preferences.languages == ["Python"]
    assert saved.preferences.excluded_domains == ["gaming"]
    capsys.readouterr()
    assert run_cli([*cli, "profile", "set", "--interest", "shell", "--json"]) == 0
    profile = json.loads(capsys.readouterr().out)
    assert profile["setup_completed"] and profile["licenses"] == ["MIT"]
    assert profile["interests"] == ["shell"]


def test_cancel_and_empty_setup(cli, monkeypatch, capsys):
    def interrupt(_):
        raise KeyboardInterrupt

    monkeypatch.setattr("builtins.input", interrupt)
    assert run_cli([*cli, "explore", "Build tools"]) == 130
    assert run_cli([*cli, "profile", "show", "--json"]) == 0
    assert not json.loads(capsys.readouterr().out)["setup_completed"]
    answers = iter([""] * 6)
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    assert run_cli([*cli, "profile", "setup"]) == 0
    monkeypatch.setattr("reexist.cli.app._handle_research", lambda *args, **kwargs: 0)
    assert run_cli([*cli, "explore", "Build tools"]) == 0


def test_corrupt_storage(cli, capsys):
    assert run_cli([*cli, "profile", "show", "--json"]) == 0
    capsys.readouterr()
    with sqlite3.connect(cli[1]) as db:
        db.execute("INSERT INTO developer_profile VALUES (1,'broken')")
    assert run_cli([*cli, "profile", "set", "--language", "Go", "--json"]) == 1
    assert "Restore" in json.loads(capsys.readouterr().out)["error"]
    assert db.execute("SELECT profile_json FROM developer_profile").fetchone() == ("broken",)
    db.close()


def test_standalone_modes(cli, monkeypatch, capsys):
    captured = []

    async def discover(request):
        captured.append(request)
        return DiscoveryResult(investigation_id="run", preferences=request.preferences)

    def run(*options):
        return run_cli(
            [*cli, "afterlife", "discover", "tooling", *options],
            discovery_factory=lambda _: SimpleNamespace(discover=discover),
        )

    assert run("--json") == 0
    assert json.loads(capsys.readouterr().out)["preferences"]["languages"] == []
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    assert run() == 0
    assert run_cli([*cli, "profile", "set", "--language", "Python"]) == 0
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    assert run() == 0
    assert captured[-1].preferences.languages == ["Python"]
    assert not captured[-1].filters.languages
    assert run("--language", "Rust") == 0
    assert captured[-1].filters.languages == captured[-1].preferences.languages == ["Rust"]


@pytest.mark.asyncio
async def test_bounded_beforelife():
    search = AsyncMock(return_value=SimpleNamespace(items=[], errors=[]))
    stack = AsyncMock(return_value=([], []))
    service = BeforelifeDiscoveryService(
        intelligence=SimpleNamespace(github=True, search_issues=search),
        stackexchange=SimpleNamespace(search=stack),
    )
    request = InvestigationRequest(
        mode="explore",
        objective="Build tools",
        languages=["Rust"],
        preferences=DiscoveryPreferences(
            domains=["CI"], interests=["CLI", "cli", "shell"], languages=["Go"]
        ),
    )
    await service.discover(request)
    assert [call.args[0] for call in search.await_args_list] == [
        "Build tools",
        "Build tools CI",
        "Build tools CLI",
    ]
    assert stack.await_args.kwargs["tagged"] == "Rust"


@pytest.mark.asyncio
async def test_problem_preferences_rank_without_changing_evidence():
    from reexist.beforelife.discovery.models import DiscoveryCandidate

    def candidate(title, labels):
        return DiscoveryCandidate(
            candidate_id=title,
            title=title,
            labels=labels,
            raw_text="A report about gaming",
            source_url="https://example.org/item",
            source_type="forum",
            strategy="technical_forum",
        )

    items = [
        candidate("Alternative", []),
        candidate("CLI", ["python"]),
        candidate("Game", ["gaming"]),
    ]
    forum = SimpleNamespace(search=AsyncMock(return_value=(items, [])))
    service = BeforelifeDiscoveryService(hackernews=forum)
    result = await service.discover(
        InvestigationRequest(
            mode="beforelife",
            objective="Tooling",
            preferences={
                "languages": ["Python"],
                "interests": ["CLI"],
                "excluded_domains": ["gaming"],
            },
        )
    )
    assert result.candidates == [items[1], items[0]]
    assert any("Uncertain" in note for note in result.preference_reasons["Alternative"])
    assert result.preference_reasons["Game"][0].startswith("Excluded")
    forum.search.assert_awaited_once()
