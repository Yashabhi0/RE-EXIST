"""RE:EXIST command-line interface foundation."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from unicodedata import category

from reexist import __version__
from reexist.afterlife.discovery import DiscoveryIntent, RepositoryDiscoveryService
from reexist.afterlife.investigation import AfterlifePipeline
from reexist.intelligence.github import GitHubClient, GitHubConfig
from reexist.memory import SQLiteDatabase

PipelineFactory = Callable[[GitHubClient], AfterlifePipeline]
DiscoveryFactory = Callable[[GitHubClient], RepositoryDiscoveryService]


def _default_db_path() -> Path:
    return Path(os.getenv("REEXIST_DB_PATH", "./data/reexist.sqlite3"))


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level `reexist` CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="reexist",
        description="RE:EXIST single-agent software opportunity intelligence.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"reexist {__version__}",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=_default_db_path(),
        help="Path to local SQLite database (default: REEXIST_DB_PATH or ./data/reexist.sqlite3).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Emit machine-readable JSON output.",
    )

    subparsers = parser.add_subparsers(dest="command")

    # afterlife group
    afterlife_parser = subparsers.add_parser(
        "afterlife",
        help="AFTERLIFE dormant software discovery and recovery intelligence.",
    )
    afterlife_sub = afterlife_parser.add_subparsers(dest="afterlife_command")

    inv_parser = afterlife_sub.add_parser(
        "inspect",
        aliases=["investigate"],
        help="Investigate a specific GitHub repository (owner/repo).",
    )
    inv_parser.add_argument("repository", help="GitHub repository slug (owner/repo).")
    inv_parser.add_argument("--objective", default=None, help="Optional investigation objective.")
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
    inv_parser.add_argument("--json", action="store_true", dest="json_output", help="JSON output.")

    disc_parser = afterlife_sub.add_parser(
        "discover",
        help="Discover candidate repositories for a domain or query.",
    )
    disc_parser.add_argument("query", help="Domain or topic query.")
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
    disc_parser.add_argument("--json", action="store_true", dest="json_output", help="JSON output.")

    # history group
    hist_parser = subparsers.add_parser(
        "history",
        help="Inspect, export, or delete locally persisted investigations.",
    )
    hist_sub = hist_parser.add_subparsers(dest="history_command")

    list_p = hist_sub.add_parser("list", help="List persisted investigations.")
    list_p.add_argument("--limit", type=int, default=25, help="Maximum rows to display.")
    list_p.add_argument("--json", action="store_true", dest="json_output", help="JSON output.")

    show_p = hist_sub.add_parser("show", help="Show a persisted investigation result.")
    show_p.add_argument("investigation_id", help="Investigation ID.")
    show_p.add_argument("--json", action="store_true", dest="json_output", help="JSON output.")

    ev_p = hist_sub.add_parser("evidence", help="List evidence references for an investigation.")
    ev_p.add_argument("investigation_id", help="Investigation ID.")
    ev_p.add_argument("--json", action="store_true", dest="json_output", help="JSON output.")

    exp_p = hist_sub.add_parser("export", help="Export a persisted investigation as JSON.")
    exp_p.add_argument("investigation_id", help="Investigation ID.")
    exp_p.add_argument("--output", "-o", type=Path, default=None, help="Optional output file.")

    del_p = hist_sub.add_parser("delete", help="Delete a persisted investigation.")
    del_p.add_argument("investigation_id", help="Investigation ID.")

    return parser


def terminal_text(text: str) -> str:
    """Escape control and formatting characters for human-readable terminal output."""
    return "".join(
        f"\\u{ord(char):04x}" if category(char) in {"Cc", "Cf", "Zl", "Zp"} else char
        for char in text
    )


def _print_error(message: str, *, json_output: bool) -> None:
    if json_output:
        print(json.dumps({"error": message}), file=sys.stderr)
    else:
        print(f"Error: {terminal_text(message)}", file=sys.stderr)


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

    if args.command is None:
        parser.print_help()
        return 0

    try:
        if args.command == "afterlife":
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
        _print_error("Operation cancelled by user.", json_output=json_output)
        return 130
    except ValueError as exc:
        _print_error(str(exc), json_output=json_output)
        return 2
    except Exception as exc:
        _print_error(f"Unexpected error: {type(exc).__name__}", json_output=json_output)
        return 1

    parser.print_help()
    return 0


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

    cfg = github_config or GitHubConfig.from_env()
    if sub in {"investigate", "inspect"}:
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
