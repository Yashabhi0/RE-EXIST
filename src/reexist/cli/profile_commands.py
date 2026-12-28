"""CLI access for local developer preferences."""

from __future__ import annotations

import argparse
import sys

from reexist.cli.presentation import make_console, text
from reexist.cli.product import print_json
from reexist.discovery.preferences import DiscoveryPreferences, resolve, unique
from reexist.memory import SQLiteDatabase
from reexist.memory.profile import DeveloperProfile, ProfileError, get_profile, update_profile

_REPEATABLE = {
    "language": "languages",
    "domain": "domains",
    "interest": "interests",
    "learning-objective": "learning_objectives",
    "license": "licenses",
    "exclude-domain": "excluded_domains",
    "exclude-opportunity": "excluded_opportunities",
}


def register_profile[P: argparse.ArgumentParser](subparsers: argparse._SubParsersAction[P]) -> None:
    group = subparsers.add_parser("profile", help="Show or update local developer preferences.")
    group.epilog = "Run reexist profile setup to edit the shared BEFORELIFE and AFTERLIFE profile."
    commands = group.add_subparsers(dest="profile_command", required=True)
    setup = commands.add_parser(
        "setup", help="Guide local setup for both foundations. Run again to edit."
    )
    show = commands.add_parser("show", help="Show saved developer preferences.")
    edit = commands.add_parser("set", help="Update provided fields, preserving other preferences.")
    for flag, destination in _REPEATABLE.items():
        edit.add_argument(f"--{flag}", dest=destination, action="append", default=argparse.SUPPRESS)
    for flag in ("experience", "budget", "complexity"):
        edit.add_argument(f"--{flag}", default=argparse.SUPPRESS)
    for flag in ("hours-per-week", "team-size"):
        edit.add_argument(f"--{flag}", type=int, default=argparse.SUPPRESS)
    edit.add_argument(
        "--clear",
        choices=(
            *_REPEATABLE.values(),
            "experience",
            "budget",
            "complexity",
            "hours_per_week",
            "team_size",
        ),
        action="append",
        default=[],
    )
    for parser in (show, edit, setup):
        parser.add_argument(
            "--json", dest="json_output", action="store_true", default=argparse.SUPPRESS
        )


def run_profile(args: argparse.Namespace) -> int:
    db = SQLiteDatabase(args.db_path)
    try:
        db.initialize()
        if args.profile_command == "setup":
            get_profile(db)
            profile = wizard(db, args.json_output)
        elif args.profile_command == "set":
            fields = (
                *_REPEATABLE.values(),
                "experience",
                "hours_per_week",
                "team_size",
                "budget",
                "complexity",
            )
            changes = {name: getattr(args, name) for name in fields if hasattr(args, name)}
            for field in args.clear:
                changes[field] = [] if field in _REPEATABLE.values() else None
            profile = update_profile(db, changes)
        else:
            profile = get_profile(db)
    finally:
        db.close()
    if args.json_output:
        print_json(profile.model_dump(mode="json"))
    else:
        console = make_console()
        for name, value in profile.model_dump().items():
            if value is not None and value != []:
                formatted = ", ".join(value) if isinstance(value, list) else value
                console.print(
                    text(name.replace("_", " ").capitalize(), style="brand"), text(formatted)
                )
    return 0


def wizard(db: SQLiteDatabase, json_output: bool) -> DeveloperProfile:
    if json_output or not sys.stdin.isatty():
        raise ProfileError(
            "Setup requires an interactive terminal. Use reexist profile set for automation."
        )
    print(
        "Shared local profile (saved even with --no-save). Separate choices "
        "with commas. Enter keeps current values.",
        file=sys.stderr,
    )
    changes: dict[str, object] = {}
    try:
        for field, label in (
            ("domains", "Domains"),
            ("languages", "Languages or stack"),
            ("interests", "Interests"),
            ("excluded_domains", "Excluded domains"),
            ("licenses", "Preferred licenses"),
            ("experience", "Experience or skill level"),
        ):
            while True:
                raw = input(label + ": ").strip()
                if not raw:
                    break
                values = unique(raw.split(","))
                if values and len(raw) <= 300 and raw.isprintable():
                    changes[field] = raw if field == "experience" else values
                    break
                print("Enter up to 300 printable characters or skip.", file=sys.stderr)
    except (KeyboardInterrupt, EOFError) as exc:
        raise ProfileError(
            "Setup cancelled. Resume with reexist profile setup or run discovery with --json."
        ) from exc
    return update_profile(db, {**changes, "setup_completed": True})


def resolve_cli(args: argparse.Namespace) -> DiscoveryPreferences:
    db = SQLiteDatabase(args.db_path)
    try:
        db.initialize()
        profile = get_profile(db)
        if (
            not profile.setup_completed
            and not args.json_output
            and not any(
                value is not None and value != [] and value != ""
                for value in profile.model_dump(exclude={"setup_completed"}).values()
            )
        ):
            if sys.stdin.isatty():
                profile = wizard(db, False)
            else:
                print("Personalize discovery with reexist profile setup.", file=sys.stderr)
        return resolve(
            profile,
            domains=args.domain,
            languages=args.language,
            interests=args.interest,
            excluded_domains=args.exclude_domain,
            no_saved_exclusions=args.no_saved_exclusions,
        )
    finally:
        db.close()
