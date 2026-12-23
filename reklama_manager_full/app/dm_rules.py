"""Dependency-free deterministic DM rule matching, shared by runtime and QA."""
from __future__ import annotations
import unicodedata
from typing import Iterable, Mapping, Any


def normalize_rule_text(value: str) -> str:
    """Normalize Unicode compatibility forms and case for stable matching."""
    return unicodedata.normalize('NFKC', str(value or '')).casefold().strip()


def match_reply_rules(rows: Iterable[Mapping[str, Any]], incoming_text: str,
                      fallback_text: str = '') -> tuple[str | None, int | None, str]:
    """Evaluate already priority-sorted enabled rules; no AI or fuzzy matching."""
    items = list(rows)
    if not items:
        return (str(fallback_text or '').strip() or None, None, 'legacy_default')
    incoming = normalize_rule_text(incoming_text)
    for row in items:
        kind = str(row.get('match_type') or '')
        needle = normalize_rule_text(str(row.get('match_value') or ''))
        matched = (
            (kind == 'contains' and bool(needle) and needle in incoming)
            or (kind == 'exact' and bool(needle) and needle == incoming)
            or (kind == 'starts_with' and bool(needle) and incoming.startswith(needle))
        )
        if matched:
            return str(row.get('reply_text') or ''), int(row.get('id') or 0) or None, kind
    fallback = str(fallback_text or '').strip()
    if fallback:
        return fallback, None, 'fallback_default'
    return None, None, 'no_matching_rule'
