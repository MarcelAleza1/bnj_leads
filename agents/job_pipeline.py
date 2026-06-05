"""
Job Lead Pipeline — recherche d'offres d'emploi et enrichissement contacts.

Étapes :
  1. Scanner Indeed France + LinkedIn Jobs
  2. Sauvegarder offres, entreprises et contacts inline
  3. Enrichir recruteur + contacts depuis l'annonce et le site web
  4. Analyser l'offre (IA) → titres de décisionnaires probables
  5. Enrichir emails/téléphones via Hunter.io et Apollo.io
  6. Notifier (optionnel)
"""

import asyncio
import uuid
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import and_, delete, exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from services.contact_api_enricher import (
    apollo_kaspr_available,
    contact_api_available,
    contact_needs_api_enrich,
    enrich_job_apollo_kaspr,
    enrich_job_contact_api,
)
from services.contact_picker import pick_enrichable_contact, pick_outreach_contact
from services.location_parser import location_fields_for_ingest
from services.outreach_contact import outreach_contact_exists
from agents.contact_enricher import contact_enricher
from agents.lead_scorer import merge_with_llm_analysis, score_job_post, to_analysis_dict
from agents.notifier import notifier_agent
from agents.recommender import recommender_agent
from agents.search.base_search_agent import BaseSearchAgent
from agents.search.registry import get_all_agents
from core.config import settings
from core.constants import PriorityLevel, RecommendationStatus
from core.database import get_db_session
from core.logging_config import get_logger
from core.models import (
    Company,
    Contact,
    JobAnalysis,
    JobPost,
    Recommendation,
    SearchProfile,
    Source,
)
from core.schemas import (
    CompanyRead,
    ContactCreate,
    ContactRead,
    JobAnalysisRead,
    JobPostCreate,
    JobPostRead,
    NotificationPayload,
    RecommendationWithProfile,
    SearchProfileRead,
)

log = get_logger(__name__)


class JobPipeline:
    """Pipeline recrutement : offres → recruteur → décisionnaires → emails."""

    def __init__(self) -> None:
        self._semaphore = asyncio.Semaphore(settings.scraper_max_concurrent)

    async def run(
        self,
        source_slug: str | None = None,
        *,
        save_to_db: bool = True,
        progress: Callable[[str], None] | None = None,
        stats_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        def step(msg: str) -> None:
            if progress:
                progress(msg)

        def emit_stats() -> None:
            if stats_callback:
                stats_callback(
                    {k: v for k, v in stats.items() if isinstance(v, (int, float, str))}
                )

        if not save_to_db:
            return await self._run_preview(source_slug)

        run_id = uuid.uuid4()
        started_at = datetime.now(timezone.utc)
        stats: dict[str, Any] = {
            "run_id": str(run_id),
            "sources_scanned": 0,
            "sources_failed": 0,
            "jobs_found": 0,
            "new_jobs": 0,
            "recruiters_found": 0,
            "decision_makers_found": 0,
            "emails_found": 0,
            "phones_found": 0,
            "contacts_found": 0,
            "analyzed": 0,
            "notified": 0,
            "errors": 0,
            "started_at": started_at.isoformat(),
        }

        log.info("pipeline.start", run_id=str(run_id))
        step("Chargement des sources actives…")

        async with get_db_session() as db:
            sources = await self._load_active_sources(db)
            if source_slug:
                sources = [s for s in sources if s.slug == source_slug]
                if not sources:
                    raise ValueError(f"Source introuvable ou inactive : {source_slug}")
            source_ids = [s.id for s in sources]
            active_slugs = {s.slug for s in sources}

        # Scraping long (~1–2 min) — sans session DB ouverte (évite crash SQLite)
        stats["phase"] = "scraping"
        emit_stats()
        step("Recherche Indeed / LinkedIn + effectifs entreprise…")
        all_jobs = await self._run_all_searches(active_slugs, stats, source_slug=source_slug)
        stats["jobs_found"] = len(all_jobs)
        emit_stats()
        step(f"{len(all_jobs)} offres collectées")

        stats["phase"] = "saving"
        emit_stats()
        step("Sauvegarde en base SQLite…")
        async with get_db_session() as db:
            new_jobs = await self._save_new_jobs(db, all_jobs)
            stats["new_jobs"] = len(new_jobs)
            new_job_ids = [j.id for j in new_jobs]
        step(f"{stats['new_jobs']} nouvelles offres enregistrées")
        stats["total_jobs"] = len(new_job_ids)
        stats["jobs_processed"] = 0
        stats["phase"] = "enriching"
        emit_stats()

        if not new_job_ids:
            async with get_db_session() as db:
                await self._update_source_ids(db, source_ids)
            stats["completed_at"] = datetime.now(timezone.utc).isoformat()
            if settings.notifications_enabled:
                await notifier_agent.send_daily_digest(stats)
            return stats

        profiles: list[SearchProfile] = []
        if settings.recommendations_enabled:
            async with get_db_session() as db:
                profiles = await self._load_search_profiles(db)

        step(f"Enrichissement contacts cadres — {len(new_job_ids)} offres…")
        async with httpx.AsyncClient(
            timeout=settings.scraper_request_timeout,
            follow_redirects=True,
            verify=settings.scraper_ssl_verify,
        ) as http_client:
            for idx, job_id in enumerate(new_job_ids, start=1):
                try:
                    async with get_db_session() as db:
                        result = await db.execute(
                            select(JobPost)
                            .where(JobPost.id == job_id)
                            .options(
                                selectinload(JobPost.company),
                                selectinload(JobPost.contacts),
                            )
                        )
                        job_model = result.scalar_one_or_none()
                        if not job_model:
                            continue
                        await self._process_job(
                            db, job_model, profiles, http_client, stats, emit_stats=emit_stats
                        )
                    stats["jobs_processed"] = idx
                    emit_stats()
                    if idx == 1 or idx % 5 == 0 or idx == len(new_job_ids):
                        step(
                            f"Enrichissement {idx}/{len(new_job_ids)} — "
                            f"{stats.get('emails_found', 0)} emails · "
                            f"{stats.get('contacts_found', 0)} contacts"
                        )
                except Exception as e:
                    stats["errors"] += 1
                    log.error("pipeline.job_failed", job_id=str(job_id), error=str(e))

        step(
            f"Contacts : {stats.get('contacts_found', 0)} · "
            f"Emails : {stats.get('emails_found', 0)} · "
            f"Cadres : {stats.get('decision_makers_found', 0)}"
        )

        async with get_db_session() as db:
            await self._update_source_ids(db, source_ids)

        stats["completed_at"] = datetime.now(timezone.utc).isoformat()
        if settings.notifications_enabled:
            try:
                await notifier_agent.send_daily_digest(stats)
            except Exception as e:
                log.error("pipeline.digest_failed", error=str(e))

        log.info(
            "pipeline.complete",
            **{k: v for k, v in stats.items() if isinstance(v, (int, str))},
        )
        return stats

    async def _run_preview(self, source_slug: str | None) -> dict[str, Any]:
        """Scan + enrichissement sans base de données."""
        from agents.search.registry import get_agent_by_slug

        agent_classes = get_all_agents()
        if source_slug:
            cls = get_agent_by_slug(source_slug)
            if not cls:
                raise ValueError(f"Source inconnue : {source_slug}")
            agent_classes = [cls]

        stats: dict[str, Any] = {
            "jobs_found": 0,
            "recruiters_found": 0,
            "decision_makers_found": 0,
            "emails_found": 0,
            "contacts_found": 0,
            "leads": [],
        }

        async with httpx.AsyncClient(
            timeout=settings.scraper_request_timeout,
            follow_redirects=True,
            verify=settings.scraper_ssl_verify,
        ) as http_client:
            for agent_cls in agent_classes:
                agent = agent_cls()
                jobs = await agent.search()
                stats["jobs_found"] += len(jobs)

                for job_create in jobs:
                    company_read = None
                    if job_create.company_name:
                        from agents.search.base_search_agent import BaseSearchAgent

                        loc = location_fields_for_ingest(
                            job_create.location or "",
                            fallback_region=job_create.region,
                            fallback_remote=job_create.remote_policy,
                        )
                        company_read = CompanyRead(
                            id=uuid.uuid4(),
                            name=job_create.company_name,
                            normalized_name=BaseSearchAgent.normalize_company_name(
                                job_create.company_name
                            ),
                            website=job_create.company_website,
                            linkedin_url=job_create.company_linkedin,
                            domain=BaseSearchAgent.guess_domain(
                                job_create.company_name, job_create.company_website
                            ),
                            employee_count=job_create.employee_count,
                            company_size=job_create.company_size,
                            industry=job_create.company_industry,
                            city=loc["city"],
                            region=loc["region"],
                            country="France",
                            siret="",
                            description="",
                            created_at=datetime.now(timezone.utc),
                            updated_at=datetime.now(timezone.utc),
                        )
                    else:
                        loc = location_fields_for_ingest(
                            job_create.location or "",
                            fallback_region=job_create.region,
                            fallback_remote=job_create.remote_policy,
                        )

                    job_read = JobPostRead(
                        id=uuid.uuid4(),
                        external_id=job_create.external_id,
                        source_id=uuid.uuid4(),
                        company_id=company_read.id if company_read else None,
                        title=job_create.title,
                        description=job_create.description,
                        employment_type=job_create.employment_type.value,
                        status=job_create.status.value,
                        location=loc["location"],
                        region=loc["region"],
                        remote_policy=loc["remote_policy"],
                        skills=job_create.skills,
                        seniority_level=job_create.seniority_level,
                        salary_min=job_create.salary_min,
                        salary_max=job_create.salary_max,
                        salary_currency=job_create.salary_currency,
                        recruiter_name=job_create.recruiter_name,
                        recruiter_title=job_create.recruiter_title,
                        url=job_create.url,
                        raw_content=job_create.raw_content,
                        posted_date=job_create.posted_date,
                        application_deadline=job_create.application_deadline,
                        first_seen_at=datetime.now(timezone.utc),
                        is_processed=False,
                        is_notified=False,
                        company=company_read,
                        contacts=[],
                    )

                    target_titles: list[str] = []
                    analysis_data: dict[str, Any] | None = None
                    rule_result = score_job_post(job_read)
                    rule_analysis = to_analysis_dict(
                        rule_result,
                        company_size=job_create.company_size.value,
                        employee_count=job_create.employee_count,
                    )
                    target_titles = rule_result.decision_maker_titles

                    if settings.llm_enabled:
                        try:
                            analysis = await analyzer_agent.analyze(job_read)
                            llm_analysis = {
                                "summary": analysis.summary,
                                "key_skills": analysis.key_skills,
                                "seniority_level": analysis.seniority_level,
                                "company_size_estimate": analysis.company_size_estimate.value,
                                "decision_maker_titles": analysis.decision_maker_titles,
                                "industry": analysis.industry,
                                "lead_score": analysis.lead_score,
                                "priority_level": analysis.priority_level.value,
                                "outreach_tips": analysis.outreach_tips,
                                "red_flags": analysis.red_flags,
                            }
                            analysis_data = merge_with_llm_analysis(rule_analysis, llm_analysis)
                            target_titles = (
                                analysis.decision_maker_titles or rule_result.decision_maker_titles
                            )
                        except Exception as e:
                            log.warning("pipeline.preview_analysis_failed", error=str(e))
                            analysis_data = rule_analysis
                    else:
                        analysis_data = rule_analysis

                    contacts = await contact_enricher.enrich(
                        job_read, company_read, http_client, target_titles=target_titles
                    )
                    self._update_contact_stats(stats, contacts)

                    stats["leads"].append(
                        self._lead_dict_from_job(
                            job_create,
                            agent_cls.source_slug,
                            contacts,
                            analysis_data,
                        )
                    )

        return stats

    async def _run_all_searches(
        self, active_slugs: set[str], stats: dict, source_slug: str | None = None
    ) -> list[tuple[JobPostCreate, str]]:
        agent_classes = get_all_agents()
        if source_slug:
            active_slugs = {source_slug}

        tasks = [
            self._run_single_agent(agent_cls, stats)
            for agent_cls in agent_classes
            if agent_cls.source_slug in active_slugs
        ]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        all_jobs: list[tuple[JobPostCreate, str]] = []
        for result in results:
            if isinstance(result, Exception):
                stats["errors"] += 1
                log.error("pipeline.agent_exception", error=str(result))
            elif isinstance(result, list):
                all_jobs.extend(result)
        return all_jobs

    async def _run_single_agent(
        self, agent_cls: type[BaseSearchAgent], stats: dict
    ) -> list[tuple[JobPostCreate, str]]:
        async with self._semaphore:
            try:
                agent = agent_cls()
                jobs = await agent.search()
                await self._enrich_jobs_company_data(jobs)
                stats["sources_scanned"] += 1
                return [(job, agent_cls.source_slug) for job in jobs]
            except Exception as e:
                stats["sources_failed"] += 1
                log.error("pipeline.agent_failed", source=agent_cls.source_slug, error=str(e))
                return []

    async def _enrich_jobs_company_data(self, jobs: list[JobPostCreate]) -> None:
        """Effectif entreprise — cache par nom normalisé pour limiter les appels API."""
        from core.constants import CompanySize
        from services.company_enricher import CompanyEnrichment, company_enricher

        if not jobs:
            return

        cache: dict[str, CompanyEnrichment] = {}
        async with httpx.AsyncClient(
            timeout=settings.scraper_request_timeout,
            follow_redirects=True,
            verify=settings.scraper_ssl_verify,
        ) as http_client:
            for job in jobs:
                if not job.company_name:
                    continue
                norm = BaseSearchAgent.normalize_company_name(job.company_name)
                if norm not in cache:
                    cache[norm] = await company_enricher.enrich_company(
                        name=job.company_name,
                        domain=BaseSearchAgent.guess_domain(
                            job.company_name, job.company_website
                        ),
                        linkedin_url=job.company_linkedin,
                        text_blobs=[job.title, job.description, job.raw_content],
                        http_client=http_client,
                    )
                data = cache[norm]
                if job.employee_count is None and data.employee_count is not None:
                    job.employee_count = data.employee_count
                if (
                    job.company_size == CompanySize.UNKNOWN
                    and data.company_size != CompanySize.UNKNOWN
                ):
                    job.company_size = data.company_size
                if data.industry and not job.company_industry:
                    job.company_industry = data.industry
                if data.siret and not job.company_siret:
                    job.company_siret = data.siret
                if data.linkedin_url and not job.company_linkedin:
                    job.company_linkedin = data.linkedin_url

    @staticmethod
    def _apply_company_fields(company: Company, job_create: JobPostCreate) -> None:
        from core.constants import CompanySize

        if job_create.employee_count and not company.employee_count:
            company.employee_count = job_create.employee_count
        if (
            job_create.company_size != CompanySize.UNKNOWN
            and company.company_size == CompanySize.UNKNOWN.value
        ):
            company.company_size = job_create.company_size.value
        if job_create.company_industry and not company.industry:
            company.industry = job_create.company_industry
        if job_create.company_siret and not company.siret:
            company.siret = job_create.company_siret
        if job_create.company_linkedin and not company.linkedin_url:
            company.linkedin_url = job_create.company_linkedin
        if job_create.company_website and not company.website:
            company.website = job_create.company_website

    async def _save_new_jobs(
        self,
        db: AsyncSession,
        jobs_with_source: list[tuple[JobPostCreate, str]],
    ) -> list[JobPost]:
        sources_result = await db.execute(select(Source))
        sources_map = {s.slug: s.id for s in sources_result.scalars()}

        existing_result = await db.execute(select(JobPost.external_id, JobPost.source_id))
        existing_keys = {(row.external_id, row.source_id) for row in existing_result}

        companies_result = await db.execute(select(Company))
        companies_map = {c.normalized_name: c for c in companies_result.scalars()}

        new_models: list[JobPost] = []

        for job_create, source_slug in jobs_with_source:
            source_id = sources_map.get(source_slug)
            if not source_id:
                continue

            key = (job_create.external_id, source_id)
            if key in existing_keys:
                continue

            company_model = None
            loc = location_fields_for_ingest(
                job_create.location or "",
                fallback_region=job_create.region,
                fallback_remote=job_create.remote_policy,
            )
            if job_create.company_name:
                norm = BaseSearchAgent.normalize_company_name(job_create.company_name)
                company_model = companies_map.get(norm)
                if not company_model:
                    domain = BaseSearchAgent.guess_domain(
                        job_create.company_name, job_create.company_website
                    )
                    company_model = Company(
                        name=job_create.company_name,
                        normalized_name=norm,
                        website=job_create.company_website,
                        linkedin_url=job_create.company_linkedin,
                        domain=domain,
                        employee_count=job_create.employee_count,
                        company_size=job_create.company_size.value,
                        industry=job_create.company_industry,
                        siret=job_create.company_siret,
                        city=loc["city"],
                        region=loc["region"],
                    )
                    db.add(company_model)
                    await db.flush()
                    companies_map[norm] = company_model
                else:
                    self._apply_company_fields(company_model, job_create)

            job_model = JobPost(
                external_id=job_create.external_id,
                source_id=source_id,
                company_id=company_model.id if company_model else None,
                title=job_create.title,
                description=job_create.description,
                employment_type=job_create.employment_type.value,
                status=job_create.status.value,
                location=loc["location"],
                region=loc["region"],
                remote_policy=loc["remote_policy"],
                skills=job_create.skills,
                seniority_level=job_create.seniority_level,
                salary_min=job_create.salary_min,
                salary_max=job_create.salary_max,
                salary_currency=job_create.salary_currency,
                recruiter_name=job_create.recruiter_name,
                recruiter_title=job_create.recruiter_title,
                url=job_create.url,
                raw_content=job_create.raw_content,
                posted_date=job_create.posted_date,
                application_deadline=job_create.application_deadline,
            )
            db.add(job_model)
            await db.flush()

            for contact_create in job_create.contacts:
                if company_model:
                    db.add(self._contact_model(contact_create, company_model.id, job_model.id))

            new_models.append(job_model)
            existing_keys.add(key)

        await db.flush()
        return new_models

    async def _process_job(
        self,
        db: AsyncSession,
        job_model: JobPost,
        profiles: list[SearchProfile],
        http_client: httpx.AsyncClient,
        stats: dict,
        *,
        emit_stats: Callable[[], None] | None = None,
    ) -> None:
        await db.refresh(job_model, ["company", "contacts"])
        job_read = _model_to_read(job_model)
        company_read = _company_to_read(job_model.company) if job_model.company else None

        if not job_model.company_id:
            job_model.is_processed = True
            await db.flush()
            return

        # Phase 1 — contacts depuis l'annonce + site web + Hunter général
        await self._persist_contacts(
            db, job_model, company_read, job_read, http_client, stats, emit_stats=emit_stats
        )
        await db.refresh(job_model, ["company", "contacts"])
        job_read = _model_to_read(job_model)

        # Phase 2 — scoring rule-based + analyse IA optionnelle
        analysis_model = None
        target_titles: list[str] = []
        rule_result = score_job_post(job_read)
        rule_analysis = to_analysis_dict(
            rule_result,
            company_size=company_read.company_size.value if company_read else "UNKNOWN",
            employee_count=company_read.employee_count if company_read else None,
        )
        target_titles = rule_result.decision_maker_titles
        analysis_data = rule_analysis

        if settings.llm_enabled:
            try:
                analysis_create = await analyzer_agent.analyze(job_read)
                llm_analysis = {
                    "summary": analysis_create.summary,
                    "key_skills": analysis_create.key_skills,
                    "seniority_level": analysis_create.seniority_level,
                    "company_size_estimate": analysis_create.company_size_estimate.value,
                    "decision_maker_titles": analysis_create.decision_maker_titles,
                    "industry": analysis_create.industry,
                    "lead_score": analysis_create.lead_score,
                    "priority_level": analysis_create.priority_level.value,
                    "outreach_tips": analysis_create.outreach_tips,
                    "red_flags": analysis_create.red_flags,
                }
                analysis_data = merge_with_llm_analysis(rule_analysis, llm_analysis)
                target_titles = (
                    analysis_create.decision_maker_titles or rule_result.decision_maker_titles
                )
            except Exception as e:
                log.error("pipeline.analysis_failed", job_id=str(job_model.id), error=str(e))

        analysis_model = self._analysis_from_dict(job_model.id, analysis_data)
        db.add(analysis_model)
        stats["analyzed"] += 1
        await db.flush()

        # Phase 3 — enrichissement ciblé (Hunter + Apollo sur les titres)
        if target_titles:
            await self._persist_contacts(
                db,
                job_model,
                company_read,
                job_read,
                http_client,
                stats,
                target_titles=target_titles,
                emit_stats=emit_stats,
            )
            await db.refresh(job_model, ["contacts"])
            job_read = _model_to_read(job_model)

        await self._auto_apollo_kaspr_if_needed(
            db, job_model, http_client, stats, emit_stats=emit_stats
        )

        job_model.is_processed = True
        await db.flush()

        recs_with_profiles: list[RecommendationWithProfile] = []
        if settings.recommendations_enabled and profiles and analysis_model:
            recs_with_profiles = await self._save_recommendations(
                db, job_model, job_read, profiles, analysis_model
            )

        if settings.notifications_enabled and analysis_model:
            try:
                await db.refresh(job_model, ["contacts"])
                contact_rows = (
                    await db.execute(
                        select(Contact).where(Contact.job_post_id == job_model.id)
                    )
                ).scalars().all()
                payload = NotificationPayload(
                    job_post=job_read,
                    analysis=_analysis_to_read(analysis_model),
                    contacts=[_contact_to_read(c) for c in contact_rows],
                    recommendations=recs_with_profiles,
                )
                notif_results = await notifier_agent.notify(payload, db)
                if any(notif_results.values()):
                    job_model.is_notified = True
                    stats["notified"] += 1
            except Exception as e:
                log.error("pipeline.notify_failed", job_id=str(job_model.id), error=str(e))

    CONTACTS_EMIT_BATCH = 5

    async def _auto_apollo_kaspr_if_needed(
        self,
        db: AsyncSession,
        job_model: JobPost,
        http_client: httpx.AsyncClient,
        stats: dict,
        *,
        emit_stats: Callable[[], None] | None = None,
    ) -> None:
        """Apollo puis Kaspr dès qu'un contact cadre est en base (pipeline automatique)."""
        if not settings.pipeline_auto_apollo_kaspr or not apollo_kaspr_available():
            return
        await db.refresh(job_model, ["contacts", "company"])
        contact = pick_enrichable_contact(list(job_model.contacts or []))
        if not contact or not contact_needs_api_enrich(contact):
            return
        local = await enrich_job_apollo_kaspr(http_client, job_model)
        if local.get("email_added"):
            stats["emails_found"] = stats.get("emails_found", 0) + 1
        if local.get("phone_added"):
            stats["phones_found"] = stats.get("phones_found", 0) + 1
        if local.get("updated"):
            await db.flush()
            if emit_stats:
                await db.commit()
                emit_stats()
            log.info(
                "pipeline.auto_apollo_kaspr",
                job_id=str(job_model.id),
                email=bool(local.get("email_added")),
                phone=bool(local.get("phone_added")),
            )

    async def _emit_contacts_batch(
        self,
        db: AsyncSession,
        stats: dict,
        emit_stats: Callable[[], None] | None,
    ) -> None:
        if not emit_stats:
            return
        count = stats.get("contacts_found", 0)
        if count > 0 and count % self.CONTACTS_EMIT_BATCH == 0:
            await db.commit()
            emit_stats()

    async def _persist_contacts(
        self,
        db: AsyncSession,
        job_model: JobPost,
        company_read: CompanyRead | None,
        job_read: JobPostRead,
        http_client: httpx.AsyncClient,
        stats: dict,
        *,
        target_titles: list[str] | None = None,
        emit_stats: Callable[[], None] | None = None,
    ) -> None:
        try:
            result = await contact_enricher.enrich_with_meta(
                job_read, company_read, http_client, target_titles=target_titles
            )
            enriched = [
                c for c in result.contacts if contact_enricher._is_real_contact(c)
            ]

            if job_model.company_id:
                await db.refresh(job_model, ["company"])
                if job_model.company:
                    if result.domain and not job_model.company.domain:
                        job_model.company.domain = result.domain
                    if result.website and not job_model.company.website:
                        job_model.company.website = result.website

            if enriched:
                await db.execute(
                    delete(Contact).where(
                        Contact.job_post_id == job_model.id,
                        Contact.full_name.like("[À identifier]%"),
                    )
                )
                await db.flush()

            rows = (
                await db.execute(
                    select(Contact).where(Contact.job_post_id == job_model.id)
                )
            ).scalars().all()
            existing_emails = {c.email for c in rows if c.email}
            existing_linkedin = {c.linkedin_url for c in rows if c.linkedin_url}

            for contact_create in enriched:
                if contact_create.email and contact_create.email in existing_emails:
                    continue
                if (
                    contact_create.linkedin_url
                    and contact_create.linkedin_url in existing_linkedin
                ):
                    continue
                if contact_create.linkedin_url and job_model.company_id:
                    dup_li = await db.execute(
                        select(Contact.id).where(
                            Contact.company_id == job_model.company_id,
                            Contact.linkedin_url == contact_create.linkedin_url,
                            Contact.job_post_id != job_model.id,
                        ).limit(1)
                    )
                    if dup_li.scalar_one_or_none():
                        title = (contact_create.job_title or "").lower()
                        if "profil linkedin" in title:
                            continue
                db.add(
                    self._contact_model(
                        contact_create, job_model.company_id, job_model.id
                    )
                )
                if contact_create.email:
                    existing_emails.add(contact_create.email)
                if contact_create.linkedin_url:
                    existing_linkedin.add(contact_create.linkedin_url)
                self._update_contact_stats(stats, [contact_create])
                await self._emit_contacts_batch(db, stats, emit_stats)
            all_rows = (
                await db.execute(select(Contact).where(Contact.job_post_id == job_model.id))
            ).scalars().all()
            from services.outreach_contact import consolidate_job_contacts

            if consolidate_job_contacts(list(all_rows)):
                await db.flush()
            elif enriched:
                await db.flush()
        except Exception as e:
            log.warning("pipeline.enrich_failed", job_id=str(job_model.id), error=str(e))

    async def re_enrich_contacts(
        self,
        *,
        limit: int = 100,
        progress: Callable[[str], None] | None = None,
        stats_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Ré-enrichit les offres sans email / LinkedIn / téléphone."""

        def step(msg: str) -> None:
            if progress:
                progress(msg)

        def emit_stats() -> None:
            if stats_callback:
                stats_callback(
                    {k: v for k, v in stats.items() if isinstance(v, (int, float, str))}
                )

        stats: dict[str, Any] = {
            "jobs_processed": 0,
            "contacts_found": 0,
            "emails_found": 0,
            "decision_makers_found": 0,
            "errors": 0,
        }

        real_contact = exists().where(
            Contact.job_post_id == JobPost.id,
            or_(
                and_(Contact.email.isnot(None), Contact.email != ""),
                and_(Contact.linkedin_url.isnot(None), Contact.linkedin_url != ""),
                and_(Contact.phone.isnot(None), Contact.phone != ""),
            ),
        )

        step("Recherche des offres sans coordonnées…")
        async with get_db_session() as db:
            result = await db.execute(
                select(JobPost.id)
                .where(JobPost.company_id.isnot(None))
                .where(~real_contact)
                .order_by(JobPost.first_seen_at.desc())
                .limit(limit)
            )
            job_ids = list(result.scalars())

        stats["total_jobs"] = len(job_ids)
        stats["jobs_processed"] = 0
        stats["phase"] = "enriching"
        emit_stats()
        step(f"{len(job_ids)} offres à ré-enrichir (site web entreprise)")
        if not job_ids:
            return stats

        async with httpx.AsyncClient(
            timeout=settings.scraper_request_timeout,
            follow_redirects=True,
            verify=settings.scraper_ssl_verify,
        ) as http_client:
            for idx, job_id in enumerate(job_ids, start=1):
                try:
                    async with get_db_session() as db:
                        result = await db.execute(
                            select(JobPost)
                            .where(JobPost.id == job_id)
                            .options(
                                selectinload(JobPost.company),
                                selectinload(JobPost.contacts),
                                selectinload(JobPost.analysis),
                            )
                        )
                        job_model = result.scalar_one_or_none()
                        if not job_model or not job_model.company_id:
                            continue

                        await db.execute(
                            delete(Contact).where(
                                Contact.job_post_id == job_model.id,
                                Contact.full_name.like("[À identifier]%"),
                            )
                        )
                        await db.flush()
                        await db.refresh(job_model, ["contacts", "analysis", "company"])

                        company_read = (
                            _company_to_read(job_model.company)
                            if job_model.company
                            else None
                        )
                        job_read = _model_to_read(job_model)

                        await self._persist_contacts(
                            db,
                            job_model,
                            company_read,
                            job_read,
                            http_client,
                            stats,
                            emit_stats=emit_stats,
                        )
                        await db.refresh(job_model, ["contacts", "analysis", "company"])
                        job_read = _model_to_read(job_model)

                        titles: list[str] | None = None
                        if job_model.analysis and job_model.analysis.decision_maker_titles:
                            titles = job_model.analysis.decision_maker_titles

                        if titles:
                            company_read = (
                                _company_to_read(job_model.company)
                                if job_model.company
                                else None
                            )
                            await self._persist_contacts(
                                db,
                                job_model,
                                company_read,
                                job_read,
                                http_client,
                                stats,
                                target_titles=titles,
                                emit_stats=emit_stats,
                            )

                        stats["jobs_processed"] = idx
                        emit_stats()
                        if idx == 1 or idx % 5 == 0 or idx == len(job_ids):
                            step(
                                f"{idx}/{len(job_ids)} — "
                                f"{stats.get('emails_found', 0)} emails · "
                                f"{stats.get('contacts_found', 0)} contacts"
                            )
                except Exception as e:
                    stats["errors"] += 1
                    log.error("pipeline.re_enrich_failed", job_id=str(job_id), error=str(e))

        step(
            f"Ré-enrichissement terminé — {stats['jobs_processed']} offres, "
            f"{stats.get('emails_found', 0)} emails, "
            f"{stats.get('contacts_found', 0)} contacts"
        )
        return stats

    async def re_enrich_apollo_contacts(
        self,
        *,
        limit: int = 200,
        progress: Callable[[str], None] | None = None,
        stats_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> dict[str, Any]:
        """Enrichit email + téléphone via Apollo puis Kaspr (offres avec contact existant)."""

        def step(msg: str) -> None:
            if progress:
                progress(msg)

        def emit_stats() -> None:
            if stats_callback:
                stats_callback(
                    {k: v for k, v in stats.items() if isinstance(v, (int, float, str))}
                )

        stats: dict[str, Any] = {
            "jobs_processed": 0,
            "jobs_updated": 0,
            "emails_found": 0,
            "phones_found": 0,
            "skipped": 0,
            "errors": 0,
            "phase": "apollo_enrich",
        }

        if not apollo_kaspr_available():
            step("Apollo/Kaspr indisponible — renseignez APOLLO_API_KEY ou KASPER_API_KEY")
            stats["error"] = "APOLLO_API_KEY or KASPER_API_KEY missing"
            return stats

        step("Recherche des offres avec contact (email/tél. manquants)…")
        async with get_db_session() as db:
            result = await db.execute(
                select(JobPost)
                .where(JobPost.company_id.isnot(None))
                .where(outreach_contact_exists())
                .options(selectinload(JobPost.company), selectinload(JobPost.contacts))
                .order_by(JobPost.first_seen_at.desc())
                .limit(limit)
            )
            jobs = list(result.scalars())

        targets: list[JobPost] = []
        for job in jobs:
            contact = pick_enrichable_contact(list(job.contacts or []))
            if contact and contact_needs_api_enrich(contact):
                targets.append(job)
        stats["total_jobs"] = len(targets)
        emit_stats()
        step(f"{len(targets)} offres à enrichir via Apollo + Kaspr (parallèle)")
        if not targets:
            return stats

        async with httpx.AsyncClient(
            timeout=settings.scraper_request_timeout,
            follow_redirects=True,
            verify=settings.scraper_ssl_verify,
        ) as http_client:

            async def _process(job: JobPost) -> None:
                try:
                    async with get_db_session() as db:
                        result = await db.execute(
                            select(JobPost)
                            .where(JobPost.id == job.id)
                            .options(
                                selectinload(JobPost.company),
                                selectinload(JobPost.contacts),
                            )
                        )
                        job_model = result.scalar_one_or_none()
                        if not job_model:
                            return
                        local = await enrich_job_apollo_kaspr(http_client, job_model)
                        if local.get("skipped"):
                            stats["skipped"] += 1
                        if local.get("updated"):
                            stats["jobs_updated"] += 1
                            await db.commit()
                        if local.get("email_added"):
                            stats["emails_found"] += 1
                        if local.get("phone_added"):
                            stats["phones_found"] += 1
                        stats["jobs_processed"] += 1
                        emit_stats()
                except Exception as e:
                    stats["errors"] += 1
                    log.error("pipeline.apollo_kaspr_enrich_failed", job_id=str(job.id), error=str(e))

            await asyncio.gather(*[_process(job) for job in targets])

        step(
            f"Apollo/Kaspr terminé — {stats['jobs_updated']} offres mises à jour, "
            f"{stats['emails_found']} emails, {stats['phones_found']} téléphones"
        )
        return stats

    async def _save_recommendations(
        self,
        db: AsyncSession,
        job_model: JobPost,
        job_read: JobPostRead,
        profiles: list[SearchProfile],
        analysis_model: JobAnalysis,
    ) -> list[RecommendationWithProfile]:
        recs_with_profiles: list[RecommendationWithProfile] = []
        try:
            profile_reads = [_profile_to_read(p) for p in profiles]
            analysis_read = _analysis_to_read(analysis_model)
            rec_creates = await recommender_agent.recommend(job_read, analysis_read, profile_reads)
            profile_map = {p.id: _profile_to_read(p) for p in profiles}
            for rec_create in rec_creates:
                db.add(Recommendation(
                    job_post_id=job_model.id,
                    search_profile_id=rec_create.search_profile_id,
                    match_score=rec_create.match_score,
                    match_reasoning=rec_create.match_reasoning,
                    matching_criteria=rec_create.matching_criteria,
                    status=RecommendationStatus.PENDING.value,
                ))
                profile = profile_map.get(rec_create.search_profile_id)
                if profile:
                    from core.schemas import RecommendationRead

                    recs_with_profiles.append(RecommendationWithProfile(
                        recommendation=RecommendationRead(
                            job_post_id=rec_create.job_post_id,
                            search_profile_id=rec_create.search_profile_id,
                            match_score=rec_create.match_score,
                            match_reasoning=rec_create.match_reasoning,
                            matching_criteria=rec_create.matching_criteria,
                            id=uuid.uuid4(),
                            status=RecommendationStatus.PENDING.value,
                            recommended_at=datetime.now(timezone.utc),
                            notified_at=None,
                        ),
                        search_profile=profile,
                    ))
            await db.flush()
        except Exception as e:
            log.warning(
                "pipeline.recommendation_failed", job_id=str(job_model.id), error=str(e)
            )
        return recs_with_profiles

    @staticmethod
    def _contact_model(
        contact_create: ContactCreate, company_id: uuid.UUID, job_post_id: uuid.UUID
    ) -> Contact:
        return Contact(
            company_id=company_id,
            job_post_id=job_post_id,
            full_name=contact_create.full_name,
            job_title=contact_create.job_title,
            email=contact_create.email,
            phone=contact_create.phone,
            linkedin_url=contact_create.linkedin_url,
            is_recruiter=contact_create.is_recruiter,
            is_decision_maker=contact_create.is_decision_maker,
            confidence_score=contact_create.confidence_score,
            source=contact_create.source.value,
        )

    @staticmethod
    def _analysis_from_dict(job_post_id: uuid.UUID, data: dict[str, Any]) -> JobAnalysis:
        return JobAnalysis(
            job_post_id=job_post_id,
            summary=data.get("summary", ""),
            key_skills=data.get("key_skills") or [],
            seniority_level=data.get("seniority_level", ""),
            company_size_estimate=data.get("company_size_estimate", "UNKNOWN"),
            decision_maker_titles=data.get("decision_maker_titles") or [],
            industry=data.get("industry", ""),
            lead_score=data.get("lead_score", 0),
            priority_level=data.get("priority_level", PriorityLevel.MEDIUM.value),
            outreach_tips=data.get("outreach_tips", ""),
            red_flags=data.get("red_flags") or [],
            model_used="rule-based/tech-scorer",
            tokens_used=0,
        )

    @staticmethod
    def _lead_dict_from_job(
        job_create: JobPostCreate,
        source_slug: str,
        contacts: list[ContactCreate],
        analysis: dict[str, Any] | None,
    ) -> dict[str, Any]:
        contact_rows = [
            {
                "full_name": c.full_name,
                "job_title": c.job_title,
                "email": c.email,
                "phone": c.phone,
                "linkedin_url": c.linkedin_url,
                "is_recruiter": c.is_recruiter,
                "is_decision_maker": c.is_decision_maker,
                "confidence_score": c.confidence_score,
                "source": c.source.value,
            }
            for c in contacts
        ]
        return {
            "title": job_create.title,
            "description": job_create.description,
            "employment_type": job_create.employment_type.value,
            "location": job_create.location,
            "region": job_create.region,
            "url": job_create.url,
            "recruiter_name": job_create.recruiter_name,
            "recruiter_title": job_create.recruiter_title,
            "salary_min": job_create.salary_min,
            "salary_max": job_create.salary_max,
            "salary_currency": job_create.salary_currency,
            "posted_date": job_create.posted_date.isoformat() if job_create.posted_date else None,
            "source": source_slug,
            "company": {
                "name": job_create.company_name,
                "website": job_create.company_website,
                "linkedin_url": job_create.company_linkedin,
                "industry": job_create.company_industry,
                "employee_count": job_create.employee_count,
            },
            "contacts": contact_rows,
            "decision_makers": [c for c in contact_rows if c["is_decision_maker"]],
            "recruiters": [c for c in contact_rows if c["is_recruiter"]],
            "analysis": analysis,
        }

    @staticmethod
    def _update_contact_stats(stats: dict, contacts: list[ContactCreate]) -> None:
        for c in contacts:
            stats["contacts_found"] = stats.get("contacts_found", 0) + 1
            if c.is_recruiter:
                stats["recruiters_found"] = stats.get("recruiters_found", 0) + 1
            if c.is_decision_maker:
                stats["decision_makers_found"] = stats.get("decision_makers_found", 0) + 1
            if c.email:
                stats["emails_found"] = stats.get("emails_found", 0) + 1

    async def _load_active_sources(self, db: AsyncSession) -> list[Source]:
        result = await db.execute(select(Source).where(Source.is_active == True))
        return list(result.scalars())

    async def _load_search_profiles(self, db: AsyncSession) -> list[SearchProfile]:
        result = await db.execute(select(SearchProfile).where(SearchProfile.is_active == True))
        return list(result.scalars())

    async def _update_source_ids(self, db: AsyncSession, source_ids: list[uuid.UUID]) -> None:
        now = datetime.now(timezone.utc)
        for source_id in source_ids:
            await db.execute(
                update(Source).where(Source.id == source_id).values(last_scraped_at=now)
            )

    async def _update_source_timestamps(self, db: AsyncSession, sources: list[Source]) -> None:
        await self._update_source_ids(db, [s.id for s in sources])


def _company_to_read(model: Company) -> CompanyRead:
    from core.constants import CompanySize

    try:
        size = CompanySize(model.company_size)
    except ValueError:
        size = CompanySize.UNKNOWN
    return CompanyRead(
        id=model.id,
        name=model.name,
        normalized_name=model.normalized_name,
        website=model.website,
        linkedin_url=model.linkedin_url,
        domain=model.domain,
        employee_count=model.employee_count,
        company_size=size,
        industry=model.industry,
        city=model.city,
        region=model.region,
        country=model.country,
        siret=model.siret,
        description=model.description,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _contact_to_read(model: Contact) -> ContactRead:
    return ContactRead(
        id=model.id,
        company_id=model.company_id,
        job_post_id=model.job_post_id,
        full_name=model.full_name,
        job_title=model.job_title,
        email=model.email,
        phone=model.phone,
        linkedin_url=model.linkedin_url,
        is_recruiter=model.is_recruiter,
        is_decision_maker=model.is_decision_maker,
        confidence_score=model.confidence_score,
        source=model.source,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _analysis_to_read(model: JobAnalysis) -> JobAnalysisRead:
    from core.constants import CompanySize, PriorityLevel

    return JobAnalysisRead(
        id=model.id,
        job_post_id=model.job_post_id,
        summary=model.summary,
        key_skills=model.key_skills or [],
        seniority_level=model.seniority_level,
        company_size_estimate=CompanySize(model.company_size_estimate),
        decision_maker_titles=model.decision_maker_titles or [],
        industry=model.industry,
        lead_score=model.lead_score,
        priority_level=PriorityLevel(model.priority_level),
        outreach_tips=model.outreach_tips,
        red_flags=model.red_flags or [],
        model_used=model.model_used,
        tokens_used=model.tokens_used,
        analyzed_at=model.analyzed_at,
    )


def _model_to_read(model: JobPost) -> JobPostRead:
    return JobPostRead(
        id=model.id,
        external_id=model.external_id,
        source_id=model.source_id,
        company_id=model.company_id,
        title=model.title,
        description=model.description,
        employment_type=model.employment_type,
        status=model.status,
        location=model.location,
        region=model.region,
        remote_policy=model.remote_policy,
        skills=model.skills or [],
        seniority_level=model.seniority_level,
        salary_min=model.salary_min,
        salary_max=model.salary_max,
        salary_currency=model.salary_currency,
        recruiter_name=model.recruiter_name,
        recruiter_title=model.recruiter_title,
        url=model.url,
        raw_content=model.raw_content,
        posted_date=model.posted_date,
        application_deadline=model.application_deadline,
        first_seen_at=model.first_seen_at,
        is_processed=model.is_processed,
        is_notified=model.is_notified,
        company=_company_to_read(model.company) if model.company else None,
        contacts=[_contact_to_read(c) for c in (model.contacts or [])],
    )


def _profile_to_read(model: SearchProfile) -> SearchProfileRead:
    return SearchProfileRead(
        id=model.id,
        name=model.name,
        description=model.description,
        target_industries=model.target_industries or [],
        target_company_sizes=model.target_company_sizes or [],
        target_job_titles=model.target_job_titles or [],
        target_regions=model.target_regions or [],
        contact_email=model.contact_email,
        website=model.website,
        notify_on_match=model.notify_on_match,
        notification_email=model.notification_email,
        is_active=model.is_active,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


job_pipeline = JobPipeline()
