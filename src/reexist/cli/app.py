"""RE:EXIST command-line interface foundation."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sqlite3
import sys
from collections.abc import Callable, Sequence
from contextlib import ExitStack
from pathlib import Path
from typing import Never

from pydantic import ValidationError

from reexist import __version__
from reexist.afterlife.discovery import DiscoveryIntent, RepositoryDiscoveryService
from reexist.afterlife.investigation import AfterlifePipeline
from reexist.cli.config_command import register_config, run_config
from reexist.cli.dossier_commands import register_dossier, run_dossier
from reexist.cli.feedback_commands import register_feedback, run_feedback
from reexist.cli.presentation import make_console, terminal_text, text
from reexist.cli.product import (
    register_beforelife,
    register_comparison,
    register_preferences,
    research_request,
    run_research,
)
from reexist.cli.profile_commands import register_profile, resolve_cli, run_profile
from reexist.config.settings import resolve_db_path
from reexist.intelligence.github import GitHubClient, GitHubConfig
from reexist.intelligence.github.models import parse_repo_slug
from reexist.memory import InvestigationRepository, SQLiteDatabase
from reexist.memory.database import migrate_legacy_database
from reexist.memory.profile import ProfileError
from reexist.models import InvestigationMode, InvestigationRequest

PipelineFactory = Callable[[GitHubClient], AfterlifePipeline]
DiscoveryFactory = Callable[[GitHubClient], RepositoryDiscoveryService]


class ReexistParser(argparse.ArgumentParser):
    """Keep Argparse exit behavior and include the relevant help command."""

    def error(self, message: str) -> Never:
        super().error(f"{terminal_text(message)}\nRun '{self.prog} --help' for usage.")


def _add_json_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        default=argparse.SUPPRESS,
        help="Emit machine-readable JSON output.",
    )


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level `reexist` CLI argument parser."""
    parser = ReexistParser(
        prog="reexist",
        description="RE:EXIST | Before the first commit. Beyond the last.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  reexist afterlife discover 'python cli' --language Python\n"
            "  reexist afterlife inspect pallets/click --max-requests 25\n"
            "  reexist history list --json"
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"reexist {__version__}",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Path to local SQLite database (default: REEXIST_DB_PATH or user data directory).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON output.",
    )

    subparsers = parser.add_subparsers(dest="command", title="Commands", metavar="COMMAND")
    register_beforelife(subparsers)
    register_comparison(subparsers)
    register_dossier(subparsers)
    register_profile(subparsers)
    register_feedback(subparsers)
    register_config(subparsers)

    # afterlife group
    afterlife_parser = subparsers.add_parser(
        "afterlife",
        help="AFTERLIFE dormant software discovery and recovery intelligence.",
        description="Discover repository candidates or inspect a specific repository.",
        epilog="Example: reexist afterlife inspect pallets/click --no-save",
    )
    afterlife_sub = afterlife_parser.add_subparsers(dest="afterlife_command")

    inv_parser = afterlife_sub.add_parser(
        "inspect",
        aliases=["investigate"],
        help="Investigate a specific GitHub repository (owner/repo).",
        description="Check maintenance, demand, technical condition and recovery feasibility.",
    )
    inv_parser.add_argument("repository", metavar="OWNER/REPO", help="GitHub repository slug.")
    inv_parser.add_argument("--objective", default=None, help="Optional investigation objective.")
    inv_parser.add_argument(
        "--agent", action="store_true", help="Apply the shared agent assessment."
    )
    inv_parser.set_defaults(max_tokens=100_000, allow_paid=False, inference=False)
    inv_parser.add_argument("--max-requests", type=int, default=40, help="Outbound request budget.")
    inv_parser.add_argument("--max-duration", type=int, default=180, help="Duration budget (sec).")
    inv_parser.add_argument(
        "--disable-provider",
        action="append",
        choices=("pypi", "osv", "depsdev"),
        default=[],
        help="Disable an optional ecosystem provider. Can be repeated.",
    )
    inv_parser.add_argument(
        "--no-save",
        action="store_true",
        help="Do not persist investigation results to local SQLite.",
    )
    inv_parser.add_argument("--no-cache", action="store_true", help="Bypass the research cache.")
    _add_json_option(inv_parser)

    disc_parser = afterlife_sub.add_parser(
        "discover",
        help="Discover candidate repositories for a domain or query.",
        description="Search GitHub and rank candidates by discovery signals.",
        epilog="Example: reexist afterlife discover 'python cli' --intent revival",
    )
    disc_parser.add_argument("query", help="Domain or topic query.")
    register_preferences(disc_parser)
    disc_parser.add_argument("--language", action="append", default=[], help="Filter by language.")
    disc_parser.add_argument("--limit", type=int, default=10, help="Maximum candidates to return.")
    disc_parser.add_argument(
        "--intent",
        choices=[
            DiscoveryIntent.REVIVAL.value,
            DiscoveryIntent.ACTIVE.value,
            DiscoveryIntent.BROAD.value,
        ],
        default=DiscoveryIntent.REVIVAL.value,
        help=(
            "Discovery intent. 'revival' prioritizes dormancy signals; "
            "'active' finds maintained references; 'broad' combines both."
        ),
    )
    disc_parser.add_argument(
        "--dormant-after-days",
        type=int,
        default=365,
        help="Inactivity window used to orient revival discovery (90-1825 days).",
    )
    disc_parser.add_argument(
        "--max-requests", type=int, default=20, help="Outbound request budget."
    )
    _add_json_option(disc_parser)

    # history group
    hist_parser = subparsers.add_parser(
        "history",
        help="Inspect, export, or delete locally persisted investigations.",
        description="Browse saved results and evidence in the local SQLite database.",
        epilog="Example: reexist history evidence INVESTIGATION_ID",
    )
    hist_sub = hist_parser.add_subparsers(dest="history_command")

    list_p = hist_sub.add_parser("list", help="List persisted investigations.")
    list_p.add_argument("--limit", type=int, default=25, help="Maximum rows to display.")
    _add_json_option(list_p)

    show_p = hist_sub.add_parser("show", help="Show a persisted investigation result.")
    show_p.add_argument("investigation_id", help="Investigation ID.")
    _add_json_option(show_p)

    ev_p = hist_sub.add_parser("evidence", help="List evidence references for an investigation.")
    ev_p.add_argument("investigation_id", help="Investigation ID.")
    _add_json_option(ev_p)

    exp_p = hist_sub.add_parser("export", help="Export a persisted investigation as JSON.")
    exp_p.add_argument("investigation_id", help="Investigation ID.")
    exp_p.add_argument("--output", "-o", type=Path, default=None, help="Optional output file.")
    _add_json_option(exp_p)

    del_p = hist_sub.add_parser("delete", help="Delete a persisted investigation.")
    del_p.add_argument("investigation_id", help="Investigation ID.")
    del_p.add_argument(
        "--yes", "-y", action="store_true", help="Confirm deletion without an interactive prompt."
    )
    _add_json_option(del_p)

    return parser


def _print_error(message: str, *, json_output: bool, stdout: bool = False) -> None:
    if json_output:
        print(json.dumps({"error": message}), file=sys.stdout if stdout else sys.stderr)
    else:
        make_console(stderr=True).print(text(f"Error: {message}", style="error"))


def _prepare_storage(args: argparse.Namespace) -> None:
    default_location = args.db_path is None and not os.getenv("REEXIST_DB_PATH", "").strip()
    args.db_path = resolve_db_path(args.db_path)
    if default_location and migrate_legacy_database(args.db_path):
        print(
            f"Migrated database to {terminal_text(str(args.db_path))}. Original kept.",
            file=sys.stderr,
        )


def run_cli(
    argv: Sequence[str] | None = None,
    *,
    github_config: GitHubConfig | None = None,
    pipeline_factory: PipelineFactory | None = None,
    discovery_factory: DiscoveryFactory | None = None,
) -> int:
    """Execute the `reexist` CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    json_output = bool(getattr(args, "json_output", False))

    guided_output = getattr(args, "guided", False) or args.command == "profile"
    if args.command is None:
        parser.print_help()
        return 0

    try:
        if args.command != "afterlife" or getattr(args, "agent", False) or guided_output:
            _prepare_storage(args)
        if getattr(args, "guided", False):
            args.preferences = resolve_cli(args)
        if args.command == "config":
            return run_config(args, github_config)
        if args.command == "feedback":
            return run_feedback(args)
        if args.command == "profile":
            return run_profile(args)
        if args.command == "dossier":
            return run_dossier(args)
        if args.command == "compare":
            return _handle_compare(args, github=github_config)
        if args.command == "explore":
            repository = "/".join(parse_repo_slug(args.repository)) if args.repository else None
            request = research_request(
                args, InvestigationMode.EXPLORE, args.objective, repository=repository
            )
            return _handle_research(args, github=github_config, request=request)
        if args.command == "beforelife":
            request = research_request(args, InvestigationMode.BEFORELIFE, args.objective)
            return _handle_research(args, github=github_config, request=request)
        if args.command == "afterlife":
            if getattr(args, "agent", False):
                owner, repository = parse_repo_slug(args.repository)
                slug = f"{owner}/{repository}"
                request = research_request(
                    args,
                    InvestigationMode.AFTERLIFE,
                    args.objective or f"Assess recovery of {slug}.",
                    repository=slug,
                )
                return _handle_research(args, github=github_config, request=request)
            return asyncio.run(
                _handle_afterlife(
                    args,
                    parser=parser,
                    github_config=github_config,
                    pipeline_factory=pipeline_factory,
                    discovery_factory=discovery_factory,
                )
            )
        if args.command == "history":
            return _handle_history(args, parser=parser)
    except (KeyboardInterrupt, asyncio.CancelledError):
        _print_error("Operation cancelled by user.", json_output=json_output, stdout=guided_output)
        return 130
    except ProfileError as error:
        _print_error(str(error), json_output=json_output, stdout=True)
        return 130 if isinstance(error.__cause__, (KeyboardInterrupt, EOFError)) else 1
    except ValidationError as exc:
        fields = {
            ".".join(str(part) for part in error["loc"])
            for error in exc.errors(include_input=False, include_context=False, include_url=False)
            if error["loc"]
        }
        locations = ", ".join(sorted(fields)) or "investigation options"
        _print_error(
            f"Invalid {locations}. See command --help.",
            json_output=json_output,
            stdout=guided_output,
        )
        return 2
    except ValueError:
        _print_error(
            "Invalid input. See command --help.", json_output=json_output, stdout=guided_output
        )
        return 2
    except (OSError, sqlite3.Error):
        _print_error(
            "Local file or storage operation failed. Check the path and permissions.",
            json_output=json_output,
            stdout=guided_output,
        )
        return 1
    except Exception as exc:
        _print_error(
            f"Unexpected error: {type(exc).__name__}", json_output=json_output, stdout=guided_output
        )
        return 1

    parser.print_help()
    return 0


def _handle_compare(args: argparse.Namespace, *, github: GitHubConfig | None) -> int:
    with ExitStack() as resources:
        db = SQLiteDatabase(args.db_path)
        resources.callback(db.close)
        db.initialize()
        saved = InvestigationRepository(db).get_saved(args.investigation_id)
        if saved is None:
            _print_error("Investigation not found. See history list.", json_output=args.json_output)
            return 1
        original, _, _ = saved
        args.language = args.language or original.languages
        args.preferences = original.preferences
        if args.preferences and args.language:
            args.preferences = args.preferences.model_copy(update={"languages": args.language})
        request = research_request(
            args,
            InvestigationMode.COMPARE,
            original.objective,
            repository=original.target_repository,
        )
        return asyncio.run(run_research(args, github, request, database=db))


def _handle_research(
    args: argparse.Namespace,
    *,
    github: GitHubConfig | None,
    request: InvestigationRequest,
) -> int:
    with ExitStack() as resources:
        db = None
        if not args.no_save:
            db = SQLiteDatabase(args.db_path)
            resources.callback(db.close)
            db.initialize()
        return asyncio.run(run_research(args, github, request, database=db))


async def _handle_afterlife(
    args: argparse.Namespace,
    *,
    parser: argparse.ArgumentParser,
    github_config: GitHubConfig | None,
    pipeline_factory: PipelineFactory | None,
    discovery_factory: DiscoveryFactory | None,
) -> int:
    sub = getattr(args, "afterlife_command", None)
    if sub is None:
        parser.parse_args(["afterlife", "--help"])
        return 0

    from reexist.cli.commands import run_discover_command, run_investigate_command

    try:
        cfg = github_config or GitHubConfig.from_env()
    except ValueError:
        _print_error(
            "Invalid GitHub configuration. Check GITHUB_TOKEN and REEXIST_GITHUB_* settings.",
            json_output=args.json_output,
            stdout=sub == "discover",
        )
        return 2
    if sub in {"investigate", "inspect"}:
        _prepare_storage(args)
        return await run_investigate_command(
            args,
            config=cfg,
            pipeline_factory=pipeline_factory,
        )
    if sub == "discover":
        return await run_discover_command(
            args,
            config=cfg,
            discovery_factory=discovery_factory,
        )
    return 2


def _handle_history(args: argparse.Namespace, *, parser: argparse.ArgumentParser) -> int:
    sub = getattr(args, "history_command", None)
    if sub is None:
        parser.parse_args(["history", "--help"])
        return 0

    from reexist.cli.commands import run_history_command

    db = SQLiteDatabase(args.db_path)
    db.initialize()
    try:
        return run_history_command(args, db=db)
    finally:
        db.close()


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the `reexist` console script."""
    return run_cli(argv)
