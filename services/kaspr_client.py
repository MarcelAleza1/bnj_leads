"""Client Kaspr.io — enrichissement via LinkedIn / nom."""

from __future__ import annotations

from typing import Any

import httpx

from core.config import settings
from core.logging_config import get_logger

log = get_logger(__name__)

_KASPR_URL = "https://api.kaspr.io/v2/person/enrich"


def kaspr_available() -> bool:
    return bool(settings.kaspr_api_key)


def _headers() -> dict[str, str]:
    return {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Authorization": f"Bearer {settings.kaspr_api_key}",
    }


async def enrich_person(
    http_client: httpx.AsyncClient,
    *,
    linkedin_url: str = "",
    full_name: str = "",
    company_name: str = "",
) -> dict[str, Any]:
    """Appelle POST /v2/person/enrich. Retourne le JSON brut ou {}."""
    if not kaspr_available():
        return {}

    payload: dict[str, str] = {}
    linkedin = (linkedin_url or "").strip()
    name = (full_name or "").strip()
    company = (company_name or "").strip()

    if linkedin:
        payload["linkedinUrl"] = linkedin
    elif name:
        payload["fullName"] = name
        if company:
            payload["companyName"] = company
    else:
        return {}

    try:
        resp = await http_client.post(
            _KASPR_URL,
            json=payload,
            headers=_headers(),
            timeout=30.0,
        )
        if resp.status_code >= 400:
            log.debug(
                "kaspr.enrich_http",
                status=resp.status_code,
                body=resp.text[:300],
            )
            return {}
        data = resp.json()
        return data if isinstance(data, dict) else {}
    except Exception as e:
        log.warning("kaspr.enrich_failed", error=str(e))
        return {}
