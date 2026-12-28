"""CLI command handlers for AFTERLIFE and local investigation history."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from contextlib import ExitStack
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from reexist.afterlife.discovery import (
    DiscoveryIntent,
    DiscoveryRequest,
    RepositoryDiscoveryService,
    RepositoryFilter,
)
from reexist.afterlife.investigation import (
    AfterlifeInvestigationCancelled,
    AfterlifeInvestigationOutput,
)
from reexist.cli.app import DiscoveryFactory, PipelineFactory
from reexist.cli.presentation import make_console, text
from reexist.cli.presentation.diagnostics import render_diagnostics
from reexist.cli.presentation.discovery import render_discovery
from reexist.cli.presentation.history import render_evidence, render_history
from reexist.cli.presentation.investigation import render_investigation
from reexist.cli.presentation.progress import InvestigationProgress
from reexist.intelligence.github import GitHubConfig
from reexist.memory import (
    EvidenceRepository,
    InvestigationRepository,
    SQLiteDatabase,
)
from reexist.models import (
    InvestigationBudget,
    InvestigationMode,
    InvestigationRequest,
    InvestigationStatus,
    utc_now,
)
from reexist.runtime import FoundationDetails, InvestigationRuntime


def _emit_json(payload: object) -> None:
    """Write one JSON document with portable stdout encoding."""
    print(json.dumps(payload, indent=2, allow_nan=False))


async def run_investigate_command(
    args: argparse.Namespace,
    *,
    config: GitHubConfig,
    pipeline_factory: PipelineFactory | None = None,
) -> int:
    """Execute `reexist afterlife investigate <owner/repo>`."""
    objective = args.objective or f"Evaluate {args.repository} for AFTERLIFE recovery."
    request = InvestigationRequest(
        mode=InvestigationMode.AFTERLIFE,
        objective=objective,
        target_repository=args.repository,
        budget=InvestigationBudget(
            max_requests=args.max_requests,
            max_duration_seconds=args.max_duration,
            max_candidates=1,
        ),
    )

    progress = None if args.json_output else InvestigationProgress(make_console(stderr=True))
    details: AfterlifeInvestigationOutput | None = None

    def capture_details(output: AfterlifeInvestigationOutput) -> None:
        nonlocal details
        details = output

    disabled = getattr(args, "disable_provider", ())
    cancelled: AfterlifeInvestigationCancelled | None = None
    with ExitStack() as resources:
        db = None
        if not args.no_save:
            db = SQLiteDatabase(args.db_path)
            resources.callback(db.close)
            db.initialize()
        runtime = InvestigationRuntime(
            database=db,
            github=config,
            disabled_providers=frozenset(disabled),
            use_cache=not getattr(args, "no_cache", False),
        )
        cache = runtime.cache
        if cache is not None:
            cache.purge_expired(now=utc_now() - timedelta(days=7))
        if progress is not None:
            resources.enter_context(progress.display())
        try:
            async with runtime.open_recovery_pipeline(
                request,
                pipeline_factory=pipeline_factory,
            ) as pipeline:
                if progress is None:
                    if pipeline_factory is None:
                        result = await pipeline.investigate(request, on_details=capture_details)
                    else:
                        result = await pipeline.investigate(request)
                else:
                    result = await pipeline.investigate(
                        request, on_progress=progress.record, on_details=capture_details
                    )
        except AfterlifeInvestigationCancelled as exc:
            result = exc.result
            cancelled = exc
        except (KeyboardInterrupt, asyncio.CancelledError):
            if progress is not None:
                progress.finish(InvestigationStatus.CANCELLED)
            raise
        except Exception:
            if progress is not None:
                progress.finish(InvestigationStatus.FAILED)
            raise

        if progress is not None:
            progress.finish(result.status)

        if db is not None:
            assert runtime.repository is not None
            snapshots = FoundationDetails(afterlife=details) if details is not None else None
            runtime.repository.save_result(
                request, result, details_json=snapshots.model_dump_json() if snapshots else None
            )

    if args.json_output:
        if cancelled is None:
            _emit_json(result.model_dump(mode="json"))
    else:
        console = make_console()
        render_investigation(console, result, repository=request.target_repository, details=details)
        if details is not None:
            render_diagnostics(
                console,
                details,
                request.budget,
                cache_enabled=cache is not None
                and pipeline_factory is None
                and "depsdev" not in disabled,
            )

    if cancelled is not None:
        raise cancelled
    return 1 if result.status == InvestigationStatus.FAILED else 0


async def run_discover_command(
    args: argparse.Namespace,
    *,
    config: GitHubConfig,
    discovery_factory: DiscoveryFactory | None = None,
) -> int:
    """Execute `reexist afterlife discover <query>`."""
    from reexist.intelligence.github import GitHubClient

    budget_cfg = config.model_copy(update={"request_budget": max(1, args.max_requests)})
    req = DiscoveryRequest(
        investigation_id=str(uuid4()),
        objective=f"Discover repositories matching '{args.query}'",
        domain=args.query,
        intent=DiscoveryIntent(getattr(args, "intent", DiscoveryIntent.REVIVAL.value)),
        preferences=getattr(args, "preferences", None),
        filters=RepositoryFilter(languages=list(args.language)),
        max_candidates=max(1, args.limit),
        request_budget=max(1, args.max_requests),
        dormant_after_days=getattr(args, "dormant_after_days", 365),
    )

    async with GitHubClient(budget_cfg) as gh:
        svc = discovery_factory(gh) if discovery_factory else RepositoryDiscoveryService(gh)
        result = await svc.discover(req)

    if args.json_output:
        _emit_json(result.model_dump(mode="json"))
    else:
        render_discovery(make_console(), result, request_limit=req.request_budget)

    return 1 if (not result.candidates and result.errors) else 0


def run_history_command(args: argparse.Namespace, *, db: SQLiteDatabase) -> int:
    """Execute `reexist history ...` subcommands."""
    inv_repo = InvestigationRepository(db)
    ev_repo = EvidenceRepository(db)
    sub = args.history_command
    console = make_console()
    diagnostics = make_console(stderr=True)

    if sub == "list":
        rows = inv_repo.list_investigations(limit=max(1, args.limit))
        if args.json_output:
            _emit_json([row.model_dump(mode="json") for row in rows])
        else:
            render_history(console, rows)
        return 0

    if sub == "show":
        res = inv_repo.get_result(args.investigation_id)
        if res is None:
            diagnostics.print(
                text(f"Investigation '{args.investigation_id}' not found.", style="error")
            )
            return 1
        if args.json_output:
            _emit_json(res.model_dump(mode="json"))
        else:
            render_investigation(console, res)
        return 0

    if sub == "evidence":
        records = ev_repo.list_by_investigation(args.investigation_id)
        if args.json_output:
            _emit_json([record.model_dump(mode="json") for record in records])
        else:
            render_evidence(console, records)
        return 0

    if sub == "export":
        res = inv_repo.get_result(args.investigation_id)
        if res is None:
            diagnostics.print(
                text(f"Investigation '{args.investigation_id}' not found.", style="error")
            )
            return 1
        if args.output is not None:
            out_path: Path = args.output
            out_path.write_text(res.model_dump_json(indent=2), encoding="utf-8")
            if args.json_output:
                _emit_json({"investigation_id": res.investigation_id, "output": str(out_path)})
            else:
                console.print(text(f"Exported investigation {res.investigation_id} to {out_path}"))
        else:
            _emit_json(res.model_dump(mode="json"))
        return 0

    if sub == "delete":
        if not args.yes and sys.stdin.isatty():
            diagnostics.print(
                text(f"Delete investigation '{args.investigation_id}' and its evidence? [y/N]"),
                end=" ",
            )
            if sys.stdin.readline().strip().casefold() not in {"yes", "y"}:
                diagnostics.print(text("Deletion cancelled.", style="partial"))
                if args.json_output:
                    _emit_json({"investigation_id": args.investigation_id, "deleted": False})
                return 0
        deleted = inv_repo.delete_investigation(args.investigation_id)
        if not deleted:
            diagnostics.print(
                text(f"Investigation '{args.investigation_id}' not found.", style="error")
            )
            return 1
        if args.json_output:
            _emit_json({"investigation_id": args.investigation_id, "deleted": True})
        else:
            console.print(text(f"Deleted investigation {args.investigation_id}.", style="success"))
        return 0

    return 2
