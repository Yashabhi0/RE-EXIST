"""CLI command handlers for AFTERLIFE and local investigation history."""

from __future__ import annotations

import argparse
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
    AfterlifeProgressEvent,
    open_investigation_pipeline,
)
from reexist.cli.app import DiscoveryFactory, PipelineFactory, terminal_text
from reexist.intelligence.depsdev import DepsDevConfig
from reexist.intelligence.github import GitHubConfig
from reexist.intelligence.osv import OSVConfig
from reexist.intelligence.pypi import PyPIConfig
from reexist.memory import (
    EvidenceRepository,
    InvestigationRepository,
    ProviderCache,
    SQLiteDatabase,
)
from reexist.models import (
    InvestigationBudget,
    InvestigationMode,
    InvestigationRequest,
    InvestigationStatus,
    utc_now,
)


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

    def on_progress(event: AfterlifeProgressEvent) -> None:
        if not args.json_output:
            print(terminal_text(f"[{event.stage}] {event.message}"), file=sys.stderr)

    disabled = getattr(args, "disable_provider", ())
    with ExitStack() as resources:
        db = None
        if not args.no_save:
            db = SQLiteDatabase(args.db_path)
            resources.callback(db.close)
            db.initialize()
        cache = (
            ProviderCache(db) if db is not None and not getattr(args, "no_cache", False) else None
        )
        if cache is not None:
            cache.purge_expired(now=utc_now() - timedelta(days=7))
        try:
            async with open_investigation_pipeline(
                request,
                github=config,
                pypi=None if "pypi" in disabled else PyPIConfig(),
                osv=None if "osv" in disabled else OSVConfig(),
                depsdev=None if "depsdev" in disabled else DepsDevConfig(),
                cache=cache,
                pipeline_factory=pipeline_factory,
            ) as pipeline:
                result = await pipeline.investigate(request, on_progress=on_progress)
        except AfterlifeInvestigationCancelled as exc:
            if db is not None:
                InvestigationRepository(db).save_result(request, exc.result)
            raise

        if db is not None:
            InvestigationRepository(db).save_result(request, result)

    if args.json_output:
        print(result.model_dump_json(indent=2))
    else:
        print(terminal_text(f"Investigation ID: {result.investigation_id}"))
        print(f"Status:           {result.status.value}")
        print(f"Verdict:          {result.verdict.value if result.verdict else 'none'}")
        print(terminal_text(f"Summary:          {result.summary}"))
        print(f"Evidence count:   {len(result.evidence)}")
        if result.unknowns:
            print(f"Open unknowns:    {len(result.unknowns)}")
        if result.errors:
            print(f"Errors:           {len(result.errors)}")
            for error in result.errors:
                print(terminal_text(f"  {error.component}: {error.code}"))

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
        filters=RepositoryFilter(languages=list(args.language)),
        max_candidates=max(1, args.limit),
        request_budget=max(1, args.max_requests),
        dormant_after_days=getattr(args, "dormant_after_days", 365),
    )

    async with GitHubClient(budget_cfg) as gh:
        svc = discovery_factory(gh) if discovery_factory else RepositoryDiscoveryService(gh)
        result = await svc.discover(req)

    if args.json_output:
        print(result.model_dump_json(indent=2))
    else:
        print(f"Discovery intent: {result.intent.value}")
        print(f"Candidates found: {len(result.candidates)} (unverified discovery candidates)")
        for cand in result.candidates:
            repo = cand.repository
            print(
                terminal_text(
                    f"- {repo.full_name} "
                    f"[lang={repo.language or 'unknown'}, "
                    f"discovery_priority={cand.priority_score}] "
                    f"{repo.html_url}"
                )
            )
            if cand.priority_reasons:
                print(terminal_text(f"    why: {'; '.join(cand.priority_reasons[:3])}"))
        if result.diagnostics.search_cap_hit:
            print(
                terminal_text(
                    f"Search cap encountered in {len(result.diagnostics.partitioned_searches)} "
                    f"strateg(ies); {result.diagnostics.partitions_executed} bounded "
                    "date partition(s) sampled."
                )
            )
        if result.partial_info.is_partial:
            reason = result.partial_info.reason or "bounded/incomplete"
            print(terminal_text(f"Partial discovery: {reason}"))

    return 1 if (not result.candidates and result.errors) else 0


def run_history_command(args: argparse.Namespace, *, db: SQLiteDatabase) -> int:
    """Execute `reexist history ...` subcommands."""
    inv_repo = InvestigationRepository(db)
    ev_repo = EvidenceRepository(db)
    sub = args.history_command

    if sub == "list":
        rows = inv_repo.list_investigations(limit=max(1, args.limit))
        if args.json_output:
            print(json.dumps([r.model_dump(mode="json") for r in rows], indent=2))
        elif not rows:
            print("No persisted investigations found.")
        else:
            for r in rows:
                print(
                    terminal_text(
                        f"{r.investigation_id} | {r.mode.value} | {r.status.value} | "
                        f"{r.target_repository or '-'} | {r.objective[:50]}"
                    )
                )
        return 0

    if sub == "show":
        res = inv_repo.get_result(args.investigation_id)
        if res is None:
            print(
                terminal_text(f"Investigation '{args.investigation_id}' not found."),
                file=sys.stderr,
            )
            return 1
        if args.json_output:
            print(res.model_dump_json(indent=2))
        else:
            print(terminal_text(f"ID:      {res.investigation_id}"))
            print(f"Status:  {res.status.value}")
            print(f"Verdict: {res.verdict.value if res.verdict else 'none'}")
            print(terminal_text(f"Summary: {res.summary}"))
        return 0

    if sub == "evidence":
        records = ev_repo.list_by_investigation(args.investigation_id)
        if args.json_output:
            print(json.dumps([rec.model_dump(mode="json") for rec in records], indent=2))
        elif not records:
            print("No evidence records found.")
        else:
            for rec in records:
                print(
                    terminal_text(
                        f"[{rec.evidence_id}] ({rec.source_type.value}) "
                        f"{rec.claim} -> {rec.source_url}"
                    )
                )
        return 0

    if sub == "export":
        res = inv_repo.get_result(args.investigation_id)
        if res is None:
            print(
                terminal_text(f"Investigation '{args.investigation_id}' not found."),
                file=sys.stderr,
            )
            return 1
        payload = res.model_dump_json(indent=2)
        if args.output is not None:
            out_path: Path = args.output
            out_path.write_text(payload, encoding="utf-8")
            print(terminal_text(f"Exported to {out_path}"))
        else:
            print(payload)
        return 0

    if sub == "delete":
        deleted = inv_repo.delete_investigation(args.investigation_id)
        if not deleted:
            print(
                terminal_text(f"Investigation '{args.investigation_id}' not found."),
                file=sys.stderr,
            )
            return 1
        print(terminal_text(f"Deleted investigation {args.investigation_id}."))
        return 0

    return 2
