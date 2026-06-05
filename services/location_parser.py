"""Extraction structurée de la localisation depuis les chaînes scraper (Indeed / LinkedIn)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from core.config import settings
from core.llm import llm_client
from core.logging_config import get_logger

log = get_logger(__name__)

_CONTRACT_PREFIX_RE = re.compile(
    r"^(?:CDI|CDD|MND|INT|ALT|STG|INTERIM|STAGE|APPRENTISSAGE)\s*",
    re.I,
)
_REMOTE_RE = re.compile(
    r"t[ée]l[ée]travail\s*(?P<policy>partiel|total|occasionnel|hybride|flexible|complet)?",
    re.I,
)
_POSTAL_CITY_RE = re.compile(
    r"(?:^|[\s,.;]|(?:à|a)\s*)(?P<postal>\d{5})\s+(?P<city>[A-Za-zÀ-ÿ''\-\s]+?)(?:\s*[|,;]|$)",
    re.I,
)
_CITY_PAREN_RE = re.compile(r"^(.+?)\s*\((\d{2,3})\)\s*$")
_GLUE_RE = re.compile(r"([a-zàâäéèêëïîôùûü])([A-ZÀÂÄÉÈÊËÏÎÔÙÛÜ])")
_NOISE_CUT_RE = re.compile(
    r"(?:"
    r"\bsoyez\s+(?:un\s+des\s+)?premiers?\s+candidats?\b"
    r"|\bbe\s+among\s+the\s+first\s+applicants?\b"
    r"|\bil\s+y\s+a\s+\d+\b"
    r"|\b(?:re)?publi(?:é|e|ée?)\s+il\s+y\s+a\b"
    r"|\bfacilement\s+accessible\b"
    r"|\bcandidature\s+simplifi(?:ée|e)\b"
    r"|\bentreprise\s+engag(?:ée|e)\b"
    r"|\bpromoted\b"
    r"|\b(?:\+?\d+\s+)?personnes?\s+(?:ont\s+)?(?:postulé|cliqué)\b"
    r"|\b\d+\s+(?:minute|minutes|heure|heures|jour|jours|semaine|semaines|mois)\b"
    r")",
    re.I,
)


def _normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def strip_location_noise(text: str) -> str:
    """Retire badges LinkedIn/Indeed (candidats, il y a X jours, etc.)."""
    text = _normalize_space(text)
    if not text:
        return ""
    match = _NOISE_CUT_RE.search(text)
    if match:
        text = text[: match.start()]
    text = _normalize_space(text.strip(" ·,;|-"))
    return text


def format_location(raw: str) -> str:
    """Localisation lisible pour l'UI et l'export."""
    return parse_location_heuristic(raw).clean_location or strip_location_noise(raw)


@dataclass
class LocationInfo:
    raw: str = ""
    city: str = ""
    postal_code: str = ""
    region: str = ""
    remote_policy: str = ""
    clean_location: str = ""
    contract_type: str = ""


def _split_glued_prefix(text: str) -> str:
    """MNDTélétravail partiel -> MND Télétravail partiel."""
    text = _CONTRACT_PREFIX_RE.sub(lambda m: f"{m.group(0).strip()} ", text)
    return _GLUE_RE.sub(r"\1 \2", text)


def _guess_region_from_city(city: str) -> str:
    city_lower = (city or "").lower()
    if "paris" in city_lower or "île-de-france" in city_lower:
        return "Île-de-France"
    return ""


def _build_clean_location(info: LocationInfo) -> str:
    parts: list[str] = []
    if info.postal_code and info.city:
        parts.append(f"{info.postal_code} {info.city}")
    elif info.city:
        parts.append(info.city)
    if info.remote_policy:
        parts.append(info.remote_policy)
    if parts:
        return " · ".join(parts)
    return _normalize_space(info.raw)


def parse_location_heuristic(raw: str) -> LocationInfo:
    """Parse rapide sans LLM — couvre la majorité des offres FR/BE."""
    raw = strip_location_noise(_normalize_space(raw))
    info = LocationInfo(raw=raw)
    if not raw:
        return info

    text = _split_glued_prefix(raw)
    contract = _CONTRACT_PREFIX_RE.match(text)
    if contract:
        info.contract_type = contract.group(0).strip()

    remote_match = _REMOTE_RE.search(text)
    if remote_match:
        policy = (remote_match.group("policy") or "").strip().lower()
        info.remote_policy = (
            f"Télétravail {policy}" if policy else "Télétravail"
        )

    postal_match = _POSTAL_CITY_RE.search(text)
    if postal_match:
        info.postal_code = postal_match.group("postal")
        info.city = _normalize_space(postal_match.group("city")).strip(" ,")
    else:
        paren = _CITY_PAREN_RE.match(text)
        if paren:
            info.city = paren.group(1).strip()
        else:
            segment = text.split(",")[0].strip()
            segment = _REMOTE_RE.sub("", segment).strip(" ·,-")
            segment = re.sub(r"(?:à|a)\s*$", "", segment, flags=re.I).strip()
            if segment and not re.fullmatch(r"\d{5}", segment):
                info.city = segment[:100]

    info.region = _guess_region_from_city(info.city)
    info.clean_location = _build_clean_location(info)
    return info


def _needs_llm_parse(raw: str, info: LocationInfo) -> bool:
    if not raw or not settings.llm_enabled:
        return False
    if info.city and info.postal_code:
        return False
    messy = bool(_GLUE_RE.search(raw)) or bool(_CONTRACT_PREFIX_RE.match(raw.replace(" ", "")))
    has_remote = bool(_REMOTE_RE.search(raw))
    missing_city = not info.city
    return messy or (has_remote and missing_city) or (len(raw) > 35 and missing_city)


async def parse_location_with_llm(raw: str, *, job_title: str = "") -> LocationInfo:
    heuristic = parse_location_heuristic(raw)
    if not _needs_llm_parse(raw, heuristic):
        return heuristic

    try:
        text = await llm_client.complete_text(
            system=(
                "Tu extrais la localisation d'une offre d'emploi en France/Belgique. "
                "Réponds UNIQUEMENT en JSON valide, sans markdown."
            ),
            user=(
                f"Titre : {job_title or '—'}\n"
                f"Texte brut : {raw}\n\n"
                'JSON : {"city":"","postal_code":"","region":"","remote_policy":"",'
                '"clean_location":"","contract_type":""}\n'
                "remote_policy : ex. Télétravail partiel, Télétravail, ou vide."
            ),
            max_tokens=180,
            temperature=0.1,
        )
        payload = json.loads(text.strip().strip("`").split("\n")[-1])
        info = LocationInfo(
            raw=raw,
            city=_normalize_space(str(payload.get("city", "")))[:100],
            postal_code=str(payload.get("postal_code", ""))[:10],
            region=_normalize_space(str(payload.get("region", "")))[:100],
            remote_policy=_normalize_space(str(payload.get("remote_policy", "")))[:100],
            clean_location=_normalize_space(str(payload.get("clean_location", "")))[:200],
            contract_type=_normalize_space(str(payload.get("contract_type", "")))[:30],
        )
        if not info.clean_location:
            info.clean_location = _build_clean_location(info) or heuristic.clean_location
        if not info.region and info.city:
            info.region = _guess_region_from_city(info.city)
        return info
    except Exception as e:
        log.debug("location_parser.llm_failed", raw=raw[:80], error=str(e))
        return heuristic


async def parse_job_location(
    raw: str,
    *,
    job_title: str = "",
    use_llm: bool = True,
) -> LocationInfo:
    if use_llm and settings.llm_enabled:
        return await parse_location_with_llm(raw, job_title=job_title)
    return parse_location_heuristic(raw)


def apply_location_to_job(job, info: LocationInfo) -> None:
    """Persiste les champs parsés sur le JobPost (sans écraser une ville entreprise fiable)."""
    if info.clean_location:
        job.location = info.clean_location
    if info.region and not (job.region or "").strip():
        job.region = info.region
    if info.remote_policy:
        job.remote_policy = info.remote_policy


def location_fields_for_ingest(
    raw: str,
    *,
    fallback_region: str = "",
    fallback_remote: str = "",
) -> dict[str, str]:
    """Champs localisation normalisés à l'import scraper."""
    info = parse_location_heuristic(raw)
    city_fallback = raw.split(",")[0].strip() if raw else ""
    return {
        "location": info.clean_location or raw,
        "region": info.region or fallback_region,
        "remote_policy": info.remote_policy or fallback_remote,
        "city": info.city or city_fallback,
    }
