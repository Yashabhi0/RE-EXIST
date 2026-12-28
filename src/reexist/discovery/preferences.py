"""Local discovery context and deterministic metadata matching."""

import re

from reexist.models.preferences import DiscoveryPreferences as DiscoveryPreferences


def unique(values: list[str]) -> list[str]:
    labels: dict[str, str] = {}
    for value in values:
        label = " ".join(value.split())
        if label:
            labels.setdefault(label.casefold(), label)
    return list(labels.values())


def resolve(
    profile: DiscoveryPreferences,
    *,
    no_saved_exclusions: bool = False,
    **overrides: list[str] | None,
) -> DiscoveryPreferences:
    data = profile.model_dump(include=set(DiscoveryPreferences.model_fields))
    for key, value in data.items():
        if key in {"excluded_domains", "excluded_opportunities"}:
            values = unique(([] if no_saved_exclusions else value) + (overrides.get(key) or []))
            if key == "excluded_domains":
                labels: dict[str, str] = {}
                for label in values:
                    labels.setdefault(normalized(label), label)
                values = list(labels.values())
            data[key] = values
        elif isinstance(value, list):
            data[key] = unique(overrides.get(key) or value)
    return DiscoveryPreferences.model_validate(data)


def normalized(label: str) -> str:
    return " ".join(re.findall(r"[\w+#]+", label.casefold().replace("_", " ")))


def relevance(
    p: DiscoveryPreferences,
    content: str,
    language: str | None = None,
    license_id: str | None = None,
    *,
    tags: list[str] | None = None,
) -> tuple[int, list[str]]:
    reasons = []
    words = " " + normalized(content) + " "
    for kind, terms in (
        ("domain", p.domains),
        ("interest", p.interests),
        ("learning objective", p.learning_objectives),
        ("complexity", [p.complexity or ""]),
        ("experience", [p.experience or ""]),
    ):
        for term in terms:
            key = normalized(term)
            if key and f" {key} " in words:
                reasons.append(f"Preferred {kind} match: {term}")
                break
    if license_id and license_id.casefold() in {v.casefold() for v in p.licenses}:
        reasons.append(f"Preferred license match: {license_id}")
    points = min(12, len(reasons) * 4)
    if tags:
        language = next(
            (tag for tag in tags if tag.casefold() in {v.casefold() for v in p.languages}), None
        )
    if language and p.languages:
        if language.casefold() in {v.casefold() for v in p.languages}:
            points += 6
            reasons.append(f"Preferred language match: {language}")
        else:
            reasons.append(
                f"Alternative retained: uses {language} (preferred {', '.join(p.languages)})"
            )
    if not reasons and any(
        (
            p.domains,
            p.interests,
            p.languages,
            p.licenses,
            p.learning_objectives,
            p.complexity,
            p.experience,
        )
    ):
        reasons.append("Alternative retained: no confirmed preference match")
    return points, reasons


_TOPIC_ALIASES = {"game": "gaming", "games": "gaming", "video games": "gaming"}


def exclusion(
    p: DiscoveryPreferences,
    identity: str,
    content: str,
    topics: list[str],
    *,
    repository_topics: bool = True,
) -> tuple[bool, str]:
    tags = {normalized(t) for t in topics}
    if repository_topics:
        tags.update(_TOPIC_ALIASES[tag] for tag in tags.intersection(_TOPIC_ALIASES))
    uncertain = ""
    for kind, terms in (("domain", p.excluded_domains), ("opportunity", p.excluded_opportunities)):
        for label in terms:
            key = normalized(label)
            if not key:
                continue
            if (kind == "domain" and key in tags) or (
                kind == "opportunity" and label.casefold() == identity.casefold()
            ):
                return True, f"Excluded by explicit {kind} constraint: {label}"[:500]
            if f" {key} " in f" {normalized(content)} ":
                uncertain = f"Uncertain {kind} match retained: {label}"
    return False, uncertain
