"""Name normalisation for matching organisations across sources.

Rules, in order of trust:
  1. Same EIN  -> same organisation.
  2. No EIN    -> compare normalised names. A high similarity within the same
                  state is only a merge *candidate*; a person confirms it.
People are never merged on name alone.
"""
from __future__ import annotations

import re
import unicodedata

# Legal-form words carry no identity. Words such as FOUNDATION, FUND and TRUST
# are kept on purpose: "Smith Foundation" and "Smith Trust" can be different
# organisations.
_LEGAL_FORMS = {
    "INC", "INCORPORATED", "CORP", "CORPORATION", "LLC", "LTD", "LIMITED",
    "CO", "COMPANY", "THE",
}

MERGE_CANDIDATE_THRESHOLD = 94  # rapidfuzz ratio, 0-100


def normalize_ein(raw: str | int | None) -> str | None:
    """Return a nine-digit EIN string, or None when the value is not an EIN."""
    if raw is None:
        return None
    digits = re.sub(r"\D", "", str(raw))
    if not digits or len(digits) > 9:
        return None
    return digits.zfill(9)


def name_key(name: str) -> str:
    """Normalise an organisation name into a comparison key."""
    text = unicodedata.normalize("NFKD", name)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.upper().replace("&", " AND ")
    text = re.sub(r"[^A-Z0-9 ]+", " ", text)
    words = [w for w in text.split() if w not in _LEGAL_FORMS]
    return " ".join(words)


def is_merge_candidate(name_a: str, state_a: str | None,
                       name_b: str, state_b: str | None) -> bool:
    """True when two EIN-less records look like the same organisation.

    The result is a suggestion for human review, never an automatic merge.
    """
    from rapidfuzz import fuzz

    if not state_a or not state_b or state_a.upper() != state_b.upper():
        return False
    key_a, key_b = name_key(name_a), name_key(name_b)
    if not key_a or not key_b:
        return False
    return fuzz.ratio(key_a, key_b) >= MERGE_CANDIDATE_THRESHOLD
