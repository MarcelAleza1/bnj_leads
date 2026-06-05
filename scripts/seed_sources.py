"""
Seed recruitment sources and default search profile.
Run: python scripts/seed_sources.py
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select

from agents.search.registry import get_all_agents
from core.constants import DECISION_MAKER_TITLES, FRENCH_REGIONS, INDUSTRIES
from core.database import get_db_session
from core.logging_config import configure_logging, get_logger
from core.models import SearchProfile, Source

configure_logging(debug=True)
log = get_logger("seed_sources")


async def seed_sources() -> None:
    async with get_db_session() as db:
        result = await db.execute(select(Source.slug))
        existing_slugs = {row[0] for row in result}

        agent_classes = get_all_agents()
        created = 0

        for agent_cls in agent_classes:
            slug = agent_cls.source_slug
            if slug in existing_slugs:
                continue
            db.add(Source(
                name=agent_cls.source_name,
                slug=slug,
                source_type=agent_cls.source_type.value,
                category=agent_cls.source_category.value,
                base_url=agent_cls.base_url,
                is_active=True,
                scrape_interval_hours=12,
                scraping_config={},
            ))
            created += 1
            log.info("seed.source_created", slug=slug)

        # Default search profile for French decision makers
        profile_result = await db.execute(select(SearchProfile).limit(1))
        if not profile_result.scalar_one_or_none():
            db.add(SearchProfile(
                name="Décisionnaires France — Veille générale",
                description="Profil par défaut: postes direction et management en France",
                target_industries=INDUSTRIES[:8],
                target_company_sizes=["11-50", "51-200", "201-500", "501-1000", "1000+"],
                target_job_titles=DECISION_MAKER_TITLES[:10],
                target_regions=FRENCH_REGIONS[:6],
                is_active=True,
                notify_on_match=True,
            ))
            log.info("seed.default_profile_created")

        log.info("seed.complete", sources_created=created, total_sources=len(agent_classes))


if __name__ == "__main__":
    asyncio.run(seed_sources())
