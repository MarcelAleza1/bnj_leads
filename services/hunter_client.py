"""Client Hunter.io v2 — recherche email professionnel."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

import httpx

from core.config import settings
from core.logging_config import get_logger

log = get_logger(__name__)

_HUNTER_BASE = "https://api.hunter.io/v2"


def hunter_available() -> bool:
    return bool(settings.hunter_api_key)


def domain_from_website(website: str) -> str:
    site = (website or "").strip().lower()
    if not site:
        return ""
    if "://" not in site:
        site = f"https://{site}"
    try:
        host = urlparse(site).netloc or site
    except Exception:
        host = site
    host = host.split("/")[0].strip()
    if host.startswith("www."):
        host = host[4:]
    return host


def linkedin_handle(url: str) -> str:
    raw = (url or "").strip().rstrip("/")
    if not raw:
        return ""
    match = re.search(r"linkedin\.com/in/([^/?#]+)", raw, re.I)
    return match.group(1) if match else ""


def _params(extra: dict[str, Any] | None = None) -> dict[str, Any]:
    params = {"api_key": settings.hunter_api_key}
    if extra:
        params.update({k: v for k, v in extra.items() if v not in (None, "")})
    return params


async def email_finder(
    http_client: httpx.AsyncClient,
    *,
    domain: str = "",
    company: str = "",
    first_name: str = "",
    last_name: str = "",
    linkedin_url: str = "",
) -> dict[str, Any]:
    if not hunter_available():
        return {}
    handle = linkedin_handle(linkedin_url)
    params = _params(
        {
            "domain": domain,
            "company": company if not domain else "",
            "first_name": first_name,
            "last_name": last_name,
            "linkedin_handle": handle,
        }
    )
    if not params.get("domain") and not params.get("company") and not handle:
        return {}
    if not handle and (not first_name or not (domain or company)):
        return {}
    try:
        resp = await http_client.get(
            f"{_HUNTER_BASE}/email-finder",
            params=params,
            timeout=20,
        )
        if resp.status_code != 200:
            log.debug(
                "hunter.email_finder_http",
                status=resp.status_code,
                body=resp.text[:200],
            )
            return {}
        data = resp.json().get("data") or {}
        if not data.get("email"):
            return {}
        return data
    except Exception as e:
        log.warning("hunter.email_finder_failed", error=str(e))
        return {}


async def domain_search(
    http_client: httpx.AsyncClient,
    *,
    domain: str = "",
    company: str = "",
    seniority: str = "",
    limit: int = 10,
) -> list[dict[str, Any]]:
    if not hunter_available():
        return []
    params = _params(
        {
            "domain": domain,
            "company": company if not domain else "",
            "seniority": seniority,
            "limit": min(max(limit, 1), 20),
        }
    )
    if not params.get("domain") and not params.get("company"):
        return []
    try:
        resp = await http_client.get(
            f"{_HUNTER_BASE}/domain-search",
            params=params,
            timeout=25,
        )
        if resp.status_code != 200:
            log.debug(
                "hunter.domain_search_http",
                status=resp.status_code,
                body=resp.text[:200],
            )
            return []
        emails = resp.json().get("data", {}).get("emails") or []
        return [e for e in emails if isinstance(e, dict) and e.get("value")]
    except Exception as e:
        log.warning("hunter.domain_search_failed", error=str(e))
        return []
