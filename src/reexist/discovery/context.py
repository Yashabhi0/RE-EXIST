"""Bounded search terms for investigation-led repository research."""

import re

from reexist.discovery.preferences import normalized


def research_query(objective: str, statement: str) -> str:
    """Keep the objective first and admit at most one named tool from the report."""
    query = " ".join(objective.split())[:120].rstrip()
    # A source sentence may contain prose, URLs or provider operators. Never
    # forward it verbatim. Only consider a short name in a tool context.
    match = re.search(
        r"\b(?i:with|using|via) ([A-Z][a-zA-Z0-9+#]{1,23})(?=[.,;!?]?\s|[.!?]?$)",
        statement,
    )
    if match:
        name = match[1].lower()
        expanded = f"{query} {name}"
        if (
            name not in {"and", "or", "not"}
            and name not in normalized(objective).split()
            and len(expanded) <= 120
        ):
            return expanded
    return query
