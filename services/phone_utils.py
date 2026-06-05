"""Priorité mobiles décideurs FR : +32 06/07, puis +33 6/7, 06/07 locaux."""

from __future__ import annotations

import re

_PHONE_PARTS_RE = re.compile(r"[,;/|]+|\s+ou\s+|\s+or\s+", re.I)

# Format le plus courant pour cadres FR dans Apollo : +32 06… ou +32 07…
_BE_FR_MOBILE_RE = re.compile(
    r"\+32[\s.-]*0?[67](?:[\s.-]*\d){7,}",
    re.I,
)

# +33 6/7, 06/07, 0033 6/7
_FR_MOBILE_RE = re.compile(
    r"(?:"
    r"\+33[\s.-]*[67]\d|"
    r"0033[\s.-]*[67]\d|"
    r"(?<!\d)0[\s.-]*[67](?:[\s.-]*\d){8}"
    r")",
    re.I,
)

# Mobile belge classique +32 4xx
_BE_CLASSIC_MOBILE_RE = re.compile(r"\+32[\s.-]*[467]\d", re.I)


def extract_phone_candidates(phone: str) -> list[str]:
    raw = (phone or "").strip()
    if not raw:
        return []
    parts = [p.strip() for p in _PHONE_PARTS_RE.split(raw) if p.strip()]
    return parts or [raw]


def _digits(phone: str) -> str:
    return re.sub(r"\D", "", phone or "")


def is_be_fr_mobile_32_06_07(phone: str) -> bool:
    """+32 06… ou +32 07… (mobile cadre français via indicatif belge)."""
    text = (phone or "").strip()
    if not text:
        return False
    if _BE_FR_MOBILE_RE.search(text.replace(" ", "")) or _BE_FR_MOBILE_RE.search(text):
        return True
    d = _digits(text)
    # 32 + 6/7 + 8 chiffres (ex. 32470123456 → 32 47… = classique BE, pas 06/07)
    if d.startswith("32") and len(d) >= 11:
        national = d[2:]
        return national.startswith("06") or national.startswith("07")
    return False


def is_french_mobile_06_07(phone: str) -> bool:
    """Mobile FR : +32 06/07, +33 6/7, ou 06/07 national."""
    if is_be_fr_mobile_32_06_07(phone):
        return True
    text = (phone or "").strip()
    if not text:
        return False
    if _FR_MOBILE_RE.search(text.replace(" ", "")) or _FR_MOBILE_RE.search(text):
        return True
    d = _digits(text)
    if d.startswith("33") and len(d) >= 11:
        return d[2] in "67"
    if d.startswith("0033") and len(d) >= 13:
        return d[4] in "67"
    if d.startswith("0") and len(d) >= 10:
        return d[1] in "67"
    return False


def phone_priority_score(phone: str) -> int:
    if is_be_fr_mobile_32_06_07(phone):
        return 120
    if is_french_mobile_06_07(phone):
        return 100
    if _BE_CLASSIC_MOBILE_RE.search((phone or "").replace(" ", "")):
        return 85
    return 0


def pick_preferred_phone(*phones: str) -> str:
    """Choisit le meilleur numéro (priorité +32 06/07 pour décideurs FR)."""
    candidates: list[str] = []
    for p in phones:
        candidates.extend(extract_phone_candidates(p))
    if not candidates:
        return ""
    return max(candidates, key=lambda n: (phone_priority_score(n), len(n)))


def prefer_mobile_in_field(phone: str) -> str:
    return pick_preferred_phone(phone) or (phone or "").strip()
