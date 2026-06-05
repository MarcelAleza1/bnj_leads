"""Préparation des jobs avant export CSV (Apollo + localisation IA)."""

from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from core.logging_config import get_logger
from core.models import JobPost
from services.contact_api_enricher import contact_api_available, enrich_job_contact_api
from services.location_parser import apply_location_to_job, parse_job_location
from services.outreach_export import ExportRowContext, build_export_context

log = get_logger(__name__)

_LOCATION_SEM = asyncio.Semaphore(8)
_APOLLO_SEM = asyncio.Semaphore(5)


async def _parse_one(job: JobPost) -> tuple[UUID, ExportRowContext]:
    async with _LOCATION_SEM:
        loc = await parse_job_location(
            job.location or "",
            job_title=job.title or "",
            use_llm=True,
        )
        apply_location_to_job(job, loc)
        base = build_export_context(job)
        return job.id, ExportRowContext(
            location=loc,
            job_brief=base.job_brief,
            company_brief=base.company_brief,
        )


async def _enrich_one(
    http_client: httpx.AsyncClient,
    job: JobPost,
    db: AsyncSession,
) -> bool:
    async with _APOLLO_SEM:
        result = await enrich_job_contact_api(http_client, job, fields=None)
        if result.get("updated"):
            await db.commit()
            return True
    return False


async def prepare_jobs_for_export(
    jobs: list[JobPost],
    db: AsyncSession,
    http_client: httpx.AsyncClient,
    *,
    enrich_apollo: bool = True,
    parse_locations: bool = True,
) -> dict[Any, ExportRowContext]:
    """Enrichit Apollo + parse localisation, retourne contextes par job id."""
    contexts: dict[Any, ExportRowContext] = {}

    if parse_locations:
        loc_results = await asyncio.gather(*[_parse_one(job) for job in jobs])
        for job_id, ctx in loc_results:
            contexts[job_id] = ctx
        try:
            await db.commit()
        except Exception as e:
            log.warning("export.location_commit_failed", error=str(e))

    if enrich_apollo and contact_api_available():
        enrich_tasks = [_enrich_one(http_client, job, db) for job in jobs]
        results = await asyncio.gather(*enrich_tasks, return_exceptions=True)
        updated = sum(1 for r in results if r is True)
        log.info("export.contact_api_done", jobs=len(jobs), updated=updated)

    if not contexts:
        for job in jobs:
            contexts[job.id] = build_export_context(job)

    return contexts
