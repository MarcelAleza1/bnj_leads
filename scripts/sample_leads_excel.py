"""Génère un échantillon Excel de leads avec email + téléphone."""

from __future__ import annotations

import asyncio
from pathlib import Path

from core.database import get_db_session
from services.sample_leads_export import build_sample_leads_xlsx

OUTPUT = Path(__file__).resolve().parent.parent / "exports" / "sample_5_leads_email_phone.xlsx"


async def _main() -> None:
    import httpx

    from core.config import settings

    async with get_db_session() as db:
        async with httpx.AsyncClient(
            timeout=settings.scraper_request_timeout,
            follow_redirects=True,
            verify=settings.scraper_ssl_verify,
        ) as http_client:
            content, count = await build_sample_leads_xlsx(db, http_client, limit=5)
    if count == 0:
        raise SystemExit("Aucun lead avec email + telephone trouve.")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(content)
    print(f"Written {count} leads -> {OUTPUT}")


if __name__ == "__main__":
    asyncio.run(_main())
