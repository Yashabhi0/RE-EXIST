"""Terminal view of repository discovery and search coverage."""

from __future__ import annotations

from rich.console import Console
from rich.text import Text

from reexist.afterlife.discovery import DiscoveryResult
from reexist.cli.presentation import fields, panel, table, text
from reexist.cli.presentation.errors import issue_text


def render_discovery(console: Console, result: DiscoveryResult, *, request_limit: int) -> None:
    """Show ranking inputs and the search's observed coverage."""
    console.print(
        panel(
            console,
            fields(
                ("Intent", text(result.intent.value)),
                ("Candidates", text(len(result.candidates))),
                ("Ranking", text("Discovery priority for unverified candidates")),
            ),
            "AFTERLIFE discovery",
            accent="afterlife",
        )
    )
    if result.preferences:
        for name, value in result.preferences.model_dump(exclude_defaults=True).items():
            console.print(
                text(name.replace("_", " ")),
                text(", ".join(value) if isinstance(value, list) else value),
            )
    for rejected in result.rejected_candidates:
        for rule in rejected.filter_evaluations:
            if rule.filter_name == "explicit_exclusion" and rule.reason.startswith("Excluded"):
                console.print(text(rejected.repository.full_name), text(rule.reason))
    wide = console.width >= 104
    if wide:
        candidates = table(
            console,
            "Repository",
            "Language",
            "Stars",
            "Last push",
            "Archive",
            "Priority",
            "Reasons",
        )
    else:
        candidates = table(console, "Repository", "Discovery priority and signals")

    for candidate in result.candidates:
        repo = candidate.repository
        last_push = repo.pushed_at.date().isoformat() if repo.pushed_at else "Unknown"
        archive = "Unknown"
        if "archived" in repo.model_fields_set:
            archive = "Yes" if repo.archived else "No"
        stars = (
            f"{repo.stargazers_count:,}"
            if "stargazers_count" in repo.model_fields_set
            else "Unknown"
        )
        language = repo.language or "Unknown"
        identity = text(repo.full_name, style="bold")
        identity.append("\n")
        identity.append_text(text(repo.html_url, style="muted"))
        why = Text("\n").join(
            text(reason)
            for reason in candidate.priority_reasons or ["No ranking reasons recorded."]
        )
        priority = f"{candidate.priority_score:g}"
        if wide:
            candidates.add_row(
                identity,
                text(language),
                text(stars),
                text(last_push),
                text(archive),
                text(priority),
                why,
            )
        else:
            metadata = text(f"{priority} | {language} | Stars: {stars} | Archive: {archive}")
            metadata.append("\n")
            metadata.append_text(text(f"Last push: {last_push}"))
            metadata.append("\n")
            metadata.append_text(why)
            candidates.add_row(identity, metadata)
    if result.candidates:
        console.print(candidates)

    diagnostics = result.diagnostics
    requests = f"GitHub requests: {diagnostics.requests_used} / {request_limit}"
    if diagnostics.budget_exhausted:
        requests += " | Budget exhausted"
    console.print(text(requests, style="partial" if diagnostics.budget_exhausted else "muted"))
    if result.partial_info.is_partial:
        reason = result.partial_info.reason or "Search coverage is incomplete."
        console.print(text(f"Partial discovery: {reason}", style="partial"))
    if diagnostics.search_cap_hit:
        console.print(
            text(
                f"Search cap encountered in {len(diagnostics.partitioned_searches)} strategies. "
                f"Bounded date partitions sampled: {diagnostics.partitions_executed}.",
                style="partial",
            )
        )
    for search in diagnostics.incomplete_searches:
        console.print(text(f"Incomplete search: {search}", style="partial"))
    for warning in diagnostics.warnings:
        console.print(text(warning, style="muted"))
    for error in result.errors:
        console.print(issue_text(error))
