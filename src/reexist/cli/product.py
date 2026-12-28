"""Shared inputs, runtime configuration, and output for product commands."""

from __future__ import annotations

import argparse
import json
from typing import Any

from reexist.agent.config import ModelProviderConfig, ModelProviderKind
from reexist.cli.presentation import make_console, status_text, summary_text, text
from reexist.intelligence.github import GitHubConfig
from reexist.memory import SQLiteDatabase
from reexist.models import (
    InvestigationBudget,
    InvestigationMode,
    InvestigationRequest,
    InvestigationResult,
    InvestigationStatus,
)
from reexist.runtime import InvestigationRuntime


def register_preferences(parser: argparse.ArgumentParser) -> None:
    for name in ("domain", "interest"):
        parser.add_argument(
            "--" + name,
            action="append",
            help="Replace this profile field for one run (repeatable).",
        )
    parser.add_argument(
        "--exclude-domain",
        action="append",
        help="Add to saved domain exclusions for this run (repeatable).",
    )
    parser.add_argument(
        "--no-saved-exclusions",
        action="store_true",
        help="Ignore saved domain and opportunity exclusions for this run.",
    )
    parser.set_defaults(guided=True)


def register_research_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--max-requests", type=int, default=50, help="Outbound request limit.")
    parser.add_argument("--max-duration", type=int, default=180, help="Deadline in seconds.")
    parser.add_argument("--max-candidates", type=int, default=5, help="Maximum candidate findings.")
    parser.add_argument("--language", action="append", default=[], help="Filter by language.")
    parser.add_argument("--no-web-search", action="store_true", help="Disable optional web search.")
    parser.add_argument("--no-save", action="store_true", help="Keep this investigation in memory.")
    parser.add_argument("--no-cache", action="store_true", help="Bypass the research cache.")
    add_inference_options(parser)
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        default=argparse.SUPPRESS,
        help="Emit machine-readable JSON output.",
    )


def add_inference_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--inference", action="store_true", help="Use the explicitly configured model provider."
    )
    parser.add_argument(
        "--allow-paid", action="store_true", help="Permit configured credentialed model calls."
    )
    parser.add_argument("--max-tokens", type=int, default=100_000, help="Model token limit.")


def research_request(
    namespace: argparse.Namespace,
    mode: InvestigationMode,
    objective: str,
    *,
    repository: str | None = None,
) -> InvestigationRequest:
    return InvestigationRequest(
        mode=mode,
        objective=objective,
        target_repository=repository,
        preferences=getattr(namespace, "preferences", None),
        languages=getattr(namespace, "language", []),
        budget=InvestigationBudget(
            max_requests=namespace.max_requests,
            max_duration_seconds=namespace.max_duration,
            max_candidates=getattr(namespace, "max_candidates", 1),
            max_tokens=namespace.max_tokens,
            allow_paid_providers=namespace.allow_paid,
        ),
    )


def make_runtime(
    args: argparse.Namespace, github: GitHubConfig | None, database: SQLiteDatabase | None
) -> InvestigationRuntime:
    model = ModelProviderConfig.from_env() if args.inference else None
    if model is not None and model.provider is ModelProviderKind.TEST:
        raise ValueError("Select a model provider before enabling inference.")
    if model is not None and not model.is_local_only and not args.allow_paid:
        raise ValueError("Remote inference requires explicit opt-in.")
    if model is not None and model.requires_api_key and model.api_key is None:
        raise ValueError("The configured provider requires a credential.")
    return InvestigationRuntime(
        database=database,
        github=github,
        web_search=not getattr(args, "no_web_search", False),
        model=model,
        disabled_providers=frozenset(getattr(args, "disable_provider", ())),
        use_cache=not args.no_cache,
    )


def print_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, allow_nan=False))


def show_result(result: InvestigationResult, *, json_output: bool) -> None:
    if json_output:
        print_json(result.model_dump(mode="json"))
        return
    console = make_console()
    console.print(text(result.mode.value.upper(), style="brand"), status_text(result.status.value))
    console.print(summary_text(result.summary))
    console.print(text(f"Investigation {result.investigation_id}", style="muted"))
    if (assessment := result.beforelife_assessment) is not None:
        console.print(text(assessment.primary_cluster.canonical_title, style="beforelife"))
        console.print(text(assessment.primary_cluster.summary))
        console.print(text(assessment.demand.demand_rationale))
        for alternative in assessment.competitors.solutions_evaluated:
            console.print(text(f"Existing solution · {alternative.name}"))
        for item in assessment.competitors.defensible_gaps:
            console.print(text(f"Gap · {item}"))
        for item in assessment.competitors.adversarial_counter_arguments:
            console.print(text(f"Counterargument · {item}"))
        if assessment.feasibility:
            console.print(text(assessment.feasibility.technical_summary))
        if assessment.mvp_plan:
            console.print(text(f"MVP · {assessment.mvp_plan.problem_statement}"))
    if result.opportunity_verdict:
        console.print(text(f"Shared agent · {result.opportunity_verdict.verdict.value.upper()}"))
        console.print(text(result.opportunity_verdict.rationale))
    if discovery := result.cross_lifecycle:
        for relationship in discovery.relationships:
            console.print(
                text(relationship.implementation.repository),
                text(relationship.status.value, style="brand"),
                text(relationship.problem_description),
            )
        for implementation in discovery.maintained_alternatives:
            console.print(text(f"Maintained alternative · {implementation.repository}"))
    for strategy in result.strategy_assessments:
        console.print(
            text(strategy.strategy.value.upper(), style="brand"),
            text(strategy.applicability.value.replace("_", " ")),
            text(strategy.rationale),
        )
        if strategy.feasibility:
            console.print(text(strategy.feasibility.technical_summary))
        if strategy.estimated_effort:
            console.print(text(f"Effort · {strategy.estimated_effort}", style="muted"))
        for blocker in strategy.blockers:
            console.print(text(blocker, style="error"))
        for risk in strategy.risks:
            console.print(text(f"Risk · {risk.title}", style="muted"))
    if result.opportunity_verdict:
        console.print(text(f"Confidence · {result.confidence.value}", style="muted"))
        for source in result.opportunity_verdict.key_evidence_refs:
            console.print(text(source.evidence_id, style="muted"), text(source.source_url))
    for candidate, reasons in list(result.preference_reasons.items())[:5]:
        console.print(text(candidate), text(" | ".join(reasons)))
    for item in result.unknowns:
        console.print(text(item, style="muted"))


def register_beforelife[P: argparse.ArgumentParser](
    subparsers: argparse._SubParsersAction[P],
) -> None:
    group = subparsers.add_parser("beforelife", help="Discover and assess software problems.")
    commands = group.add_subparsers(dest="beforelife_command", required=True)
    for name, description in (
        ("discover", "Discover and validate developer problems in a domain."),
        ("inspect", "Investigate a specific developer problem."),
    ):
        command = commands.add_parser(name, help=description)
        command.add_argument("objective", help="A domain or proposed problem.")
        register_research_options(command)
        if name == "discover":
            register_preferences(command)


def register_comparison[P: argparse.ArgumentParser](
    subparsers: argparse._SubParsersAction[P],
) -> None:
    explore = subparsers.add_parser(
        "explore", help="Research related creation and recovery opportunities."
    )
    explore.add_argument("objective", help="Domain, workflow, or software problem.")
    explore.add_argument(
        "--repository", help="Optional owner/repo seed for repository-led research."
    )
    register_research_options(explore)
    register_preferences(explore)
    compare = subparsers.add_parser(
        "compare", help="Reinvestigate the opportunity from a saved record."
    )
    compare.add_argument("investigation_id", help="Saved investigation ID.")
    register_research_options(compare)


async def run_research(
    args: argparse.Namespace,
    github: GitHubConfig | None,
    request: InvestigationRequest,
    *,
    database: SQLiteDatabase | None,
) -> int:
    runtime = make_runtime(args, github, database)
    result = await runtime.investigate(request, persist=not args.no_save)
    show_result(result, json_output=args.json_output)
    if result.status is InvestigationStatus.CANCELLED:
        return 130
    return 1 if result.status is InvestigationStatus.FAILED else 0
