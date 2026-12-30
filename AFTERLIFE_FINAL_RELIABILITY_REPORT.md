# AFTERLIFE final reliability report

30 December 2026 · feat/final-mvp-integration · clean starting point bfa5f8c

## Findings and corrections

**Historical issues.** History retrieves issues and turns up to ten into timeline evidence. The demand service receives the source issues. Previously only classified observations could supply historical IDs to the investigation adapter. The shared rubric independently recognizes “workaround” in timeline records, even when the classifier produces no observation.

Community analysis now records historical issue evidence IDs before author or keyword filtering and deduplication. DemandAssessment persists the sorted IDs, combining them with historical observations for older payloads. The adapter and shared rubric already honor these exclusions. Open, unclosed issues updated within the existing inclusive 180-day window remain eligible. Scoring weights, keywords and confidence logic are unchanged.

**Explicit successors.** The workflow checked normalized identity against an empty topic list. Once metadata arrived, verification proceeded directly to activity checks. It now checks the retrieved topics with the existing exclusion matcher after identity validation and before requesting commits. Explicit exclusions remove the candidate before recovery and alternative generation. The original upstream reference remains historical source material. When domains are excluded and topics are omitted, maintenance stays unknown. An explicitly supplied empty list is distinct from an omitted field. No extra provider calls were added.

## Regression evidence

Ten new cases ran first against unchanged production code. Seven failed and three passed. All ten now pass. Each run used mocked GitHub responses, an in-memory database, a 30-request ceiling and saved dossier reload.

| Control | Before | After |
|---|---|---|
| Two closed workaround issues, 5 or 1,000 days old | Unknown demand scored 75 or 60 | Unknown demand, no demand score |
| Open 181-day build notes | Neither historical ID recorded | Both IDs retained |
| Recent open workaround pair | 75 | 75 |
| One recent open plus one closed workaround | 75 | 60, equal to the open issue alone |
| Gaming or mixed cli/games successor | Commit lookup despite exclusion | No commit lookup, active flag, alternative or successor evidence |
| Omitted topics under domain exclusions | Commit lookup | Unknown, no commit lookup |
| cli or explicit empty topics with recent meaningful commits | Active | Active |

Both issue titles survived Markdown and JSON export even when excluded from scoring. The normalized successor URL with a query and fragment led to one metadata lookup. Both excluded topic cases matched the final score and verdict of a name-blocked control. Name blocking made zero successor requests.

## Validation

- Reliability module passed all 32 cases, including the previous 22 covering incomplete technical inspection, release classification and export, successor verification and historical demand.
- AFTERLIFE, dormancy, scoring and dossier selection passed 278 with 2 optional skips and 450 deselected.
- Full pytest suite passed 727 with 3 optional live GitHub skips in 38.00 seconds. One existing urllib3 optional PySocks warning.
- Ruff check passed. Ruff format checked 355 files. Mypy passed for 167 source files. Git diff and cached diff whitespace checks passed with Windows line-ending notices.

## Files changed

- src/reexist/afterlife/demand/community.py
- src/reexist/afterlife/demand/models.py
- src/reexist/afterlife/demand/service.py
- src/reexist/afterlife/history/successors.py
- src/reexist/afterlife/investigation/workflow.py
- tests/integration/test_afterlife_reliability.py
- AFTERLIFE_FINAL_RELIABILITY_REPORT.md

## Limits

Offline fixtures only. Live GitHub behavior remains unverified. Existing saved results remain readable but missing historical IDs cannot be recovered retroactively from unclassified observations. Recency still uses issue update time. Topic checks rely on provider metadata and the existing alias table. No schema, dependency, BEFORELIFE or EXPLORE changes. Nothing staged or committed.
