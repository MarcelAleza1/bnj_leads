"""Client Apollo.io — résolution domaine + recherche cadres (API 2024+)."""

from __future__ import annotations

import re
from typing import Any

import httpx

from core.config import settings
from core.logging_config import get_logger

from services.website_contact_scraper import sanitize_contact_name

log = get_logger(__name__)

_APOLLO_HEADERS = {
    "Content-Type": "application/json",
    "Cache-Control": "no-cache",
}

_DECISION_TITLES = (
    "DSI",
    "Directeur IT",
    "Directeur des Systèmes d'Information",
    "DRH",
    "Directeur des Ressources Humaines",
    "Directeur Général",
    "CEO",
    "PDG",
    "Directeur Commercial",
    "Directeur Marketing",
    "DAF",
    "Directeur Financier",
    "Head of HR",
    "Talent Acquisition",
    "Responsable RH",
    "Responsable Recrutement",
    "VP",
    "Directeur",
    "Directrice",
)


def _headers() -> dict[str, str]:
    return {**_APOLLO_HEADERS, "X-Api-Key": settings.apollo_api_key}


def _company_variants(name: str) -> list[str]:
    base = re.sub(r"[|,.;:()\-_/\\]+", " ", (name or "").lower())
    base = re.sub(r"\s+", " ", base).strip()
    pieces = [p.strip() for p in re.split(r"[|,;:\-]", name or "") if p.strip()]
    variants = [name] + pieces + [base]
    seen: set[str] = set()
    result: list[str] = []
    for v in variants:
        key = v.lower().strip()
        if len(key) >= 3 and key not in seen:
            seen.add(key)
            result.append(v.strip())
    return result[:5]


async def resolve_organization(
    http_client: httpx.AsyncClient, company_name: str, domain_hint: str = ""
) -> dict[str, str]:
    """Retourne domain, website, org_id via Apollo."""
    if not settings.apollo_api_key:
        return {}

    for variant in _company_variants(company_name):
        try:
            resp = await http_client.post(
                "https://api.apollo.io/v1/organizations/search",
                headers=_headers(),
                json={"q_organization_name": variant, "page": 1, "per_page": 3},
                timeout=20,
            )
            if resp.status_code != 200:
                continue
            orgs = resp.json().get("organizations") or []
            if not orgs:
                continue
            norm = variant.lower().replace(" ", "")
            for org in orgs:
                org_name = (org.get("name") or "").lower().replace(" ", "")
                if norm[:6] in org_name or org_name[:6] in norm:
                    return {
                        "domain": org.get("primary_domain") or domain_hint,
                        "website": org.get("website_url") or "",
                        "org_id": org.get("id") or "",
                    }
            org = orgs[0]
            return {
                "domain": org.get("primary_domain") or domain_hint,
                "website": org.get("website_url") or "",
                "org_id": org.get("id") or "",
            }
        except Exception as e:
            log.debug("apollo.org_search_failed", company=variant, error=str(e))
    return {}


async def search_people(
    http_client: httpx.AsyncClient,
    *,
    company_name: str = "",
    domain: str = "",
    org_id: str = "",
    titles: list[str] | None = None,
) -> list[dict[str, Any]]:
    if not settings.apollo_api_key:
        return []

    payload: dict[str, Any] = {
        "person_titles": titles or list(_DECISION_TITLES),
        "person_locations": ["France"],
        "page": 1,
        "per_page": 10,
    }
    if org_id:
        payload["organization_ids"] = [org_id]
    elif domain:
        payload["q_organization_domains_list"] = [domain]
    elif company_name:
        payload["q_organization_name"] = company_name
    else:
        return []

    try:
        resp = await http_client.post(
            "https://api.apollo.io/api/v1/mixed_people/api_search",
            headers=_headers(),
            json=payload,
            timeout=25,
        )
        if resp.status_code != 200:
            log.warning(
                "apollo.people_search_http",
                status=resp.status_code,
                body=resp.text[:200],
            )
            return []
        return resp.json().get("people") or []
    except Exception as e:
        log.warning("apollo.people_search_failed", error=str(e))
        return []


async def match_person(
    http_client: httpx.AsyncClient, person_id: str
) -> dict[str, Any]:
    """Révèle email, LinkedIn et téléphone via ID Apollo."""
    return await reveal_person(http_client, person_id=person_id)


async def reveal_person(
    http_client: httpx.AsyncClient,
    *,
    person_id: str = "",
    full_name: str = "",
    organization_name: str = "",
    domain: str = "",
    linkedin_url: str = "",
    title: str = "",
) -> dict[str, Any]:
    """Révèle email, LinkedIn et téléphone (match par ID, LinkedIn ou nom)."""
    if not settings.apollo_api_key:
        return {}
    if not any([person_id, linkedin_url, full_name, domain, organization_name]):
        return {}

    first_name, last_name = _split_full_name(full_name)
    payload: dict[str, Any] = {
        "reveal_phone_number": True,
        "reveal_personal_emails": True,
    }
    if person_id:
        payload["id"] = person_id
    if linkedin_url:
        payload["linkedin_url"] = linkedin_url
    if first_name:
        payload["first_name"] = first_name
    if last_name:
        payload["last_name"] = last_name
    if organization_name:
        payload["organization_name"] = organization_name
    if domain:
        payload["domain"] = domain
    if title:
        payload["title"] = title

    try:
        resp = await http_client.post(
            "https://api.apollo.io/api/v1/people/match",
            headers=_headers(),
            json=payload,
            timeout=25,
        )
        if resp.status_code != 200:
            log.debug("apollo.reveal_http", status=resp.status_code, body=resp.text[:200])
            return {}
        person = resp.json().get("person") or {}
        phone = _pick_phone_from_person(person)
        return {
            "first_name": person.get("first_name") or "",
            "last_name": person.get("last_name") or "",
            "name": person.get("name") or "",
            "title": person.get("title") or "",
            "email": person.get("email") or "",
            "linkedin_url": person.get("linkedin_url") or "",
            "phone": phone,
            "phone_numbers": person.get("phone_numbers") or [],
        }
    except Exception as e:
        log.warning("apollo.reveal_failed", error=str(e))
        return {}


def _split_full_name(full_name: str) -> tuple[str, str]:
    clean = sanitize_contact_name((full_name or "").strip())
    if not clean or clean.lower().startswith("profil linkedin"):
        return "", ""
    parts = clean.split()
    if len(parts) == 1:
        return parts[0], ""
    return parts[0], " ".join(parts[1:])


def _pick_phone_from_person(person: dict[str, Any]) -> str:
    from services.phone_utils import pick_preferred_phone

    numbers = person.get("phone_numbers") or []
    candidates: list[str] = []
    for entry in numbers:
        num = (entry.get("sanitized_number") or entry.get("raw_number") or "").strip()
        if num:
            candidates.append(num)
    fallback = (person.get("sanitized_phone") or person.get("mobile_phone") or "").strip()
    if fallback:
        candidates.append(fallback)
    return pick_preferred_phone(*candidates)


def score_contact_title(title: str) -> int:
    t = (title or "").lower()
    if any(k in t for k in ("ceo", "pdg", "directeur général", "président")):
        return 95
    if any(k in t for k in ("dsi", "directeur it", "directeur des systèmes")):
        return 90
    if any(k in t for k in ("drh", "ressources humaines", "chief people")):
        return 85
    if "directeur" in t or "directrice" in t:
        return 70
    if any(k in t for k in ("head of", "vp ", "responsable")):
        return 60
    return 20
