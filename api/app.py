"""
API REST — recherche d'offres, recruteurs et décisionnaires.

Endpoints principaux :
  POST /api/v1/search          Recherche synchrone (retourne les leads)
  GET  /api/v1/jobs            Lister les offres sauvegardées
  GET  /api/v1/jobs/{id}       Détail d'une offre
  GET  /api/v1/contacts        Lister les contacts
  GET  /health
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from agents.job_pipeline import job_pipeline
from agents.lead_scorer import score_lead
from api.mappers import (
    analysis_from_model,
    analysis_out,
    company_out,
    contact_out,
    job_to_lead,
    lead_from_dict,
)
from api.schemas import (
    AnalysisOut,
    CompanyOut,
    ContactOut,
    JobLeadListOut,
    JobLeadOut,
    ScanRequest,
    ScanStatusOut,
    SearchRequest,
    SearchResponse,
    SearchStatsOut,
)
from core.config import settings
from core.database import dispose_engine, get_db, get_db_session, init_db
from core.logging_config import get_logger
from core.models import Company, Contact, JobAnalysis, JobPost

log = get_logger(__name__)

_scan_state: dict[str, Any] = {"status": "idle", "stats": {}, "error": None, "messages": []}
_scan_lock = asyncio.Lock()


# Aliases for backward compatibility within this module
_contact_out = contact_out
_company_out = company_out
_analysis_out = analysis_out
_analysis_from_model = analysis_from_model
_lead_from_dict = lead_from_dict
_job_to_lead = job_to_lead


async def _schedule_auto_scan_on_startup() -> None:
    """Scan Indeed + LinkedIn en arrière-plan au boot de l'API."""
    if not settings.auto_scan_on_startup:
        return
    await asyncio.sleep(1.5)
    async with _scan_lock:
        if _scan_state.get("status") == "running":
            return
        _scan_state.update({
            "status": "running",
            "error": None,
            "stats": {"phase": "scan"},
            "messages": ["Scan automatique au démarrage…"],
        })
    task = asyncio.create_task(_run_search_background(None))
    task.add_done_callback(_on_background_task_done)
    log.info("api.auto_scan_scheduled")


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    try:
        from scripts.seed_sources import seed_sources

        await seed_sources()
        log.info("api.startup_ready")
    except Exception as e:
        log.warning("api.seed_skipped", error=str(e))
    asyncio.create_task(_schedule_auto_scan_on_startup())
    yield
    await dispose_engine()


app = FastAPI(
    title="Machine à Lead API",
    description=(
        "Recherche d'offres d'emploi en France — recruteurs, "
        "decisionnaires, emails et analyse IA. Sans bot Telegram."
    ),
    version="2.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _stats_from_pipeline(stats: dict[str, Any]) -> SearchStatsOut:
    return SearchStatsOut(
        jobs_found=stats.get("jobs_found", 0),
        new_jobs=stats.get("new_jobs", 0),
        recruiters_found=stats.get("recruiters_found", 0),
        decision_makers_found=stats.get("decision_makers_found", 0),
        emails_found=stats.get("emails_found", 0),
        contacts_found=stats.get("contacts_found", 0),
        analyzed=stats.get("analyzed", 0),
        sources_scanned=stats.get("sources_scanned", 0),
        errors=stats.get("errors", 0),
    )


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "mode": "api_only",
        "notifications_enabled": settings.notifications_enabled,
        "llm_enabled": settings.llm_enabled,
        "contact_enrichment_mode": "website" if not settings.contact_uses_paid_apis else "website+apis",
        "contact_enrich_use_apis": settings.contact_enrich_use_apis,
        "hunter_enabled": bool(settings.hunter_api_key),
        "apollo_enabled": bool(settings.apollo_api_key),
        "kaspr_enabled": bool(settings.kaspr_api_key),
        "contact_api_enabled": bool(
            settings.hunter_api_key
            or settings.apollo_api_key
            or settings.kaspr_api_key
        ),
        "apollo_kaspr_enabled": bool(settings.apollo_api_key or settings.kaspr_api_key),
        "pipeline_auto_apollo_kaspr": settings.pipeline_auto_apollo_kaspr,
        "auto_scan_on_startup": settings.auto_scan_on_startup,
        "contact_enrichment": {
            "primary": ["annonce", "site web entreprise (probe + scrape + DuckDuckGo)"],
            "optional_apis": {
                "enabled": settings.contact_uses_paid_apis,
                "hunter": "HUNTER_API_KEY (export / legacy)",
                "apollo": "APOLLO_API_KEY (email + téléphone, priorité)",
                "kaspr": "KASPER_API_KEY (secours si Apollo vide)",
            },
        },
    }


@app.post("/api/v1/search", response_model=SearchResponse)
async def search_leads(body: SearchRequest | None = None):
    """
    Recherche synchrone (bloquante ~1–2 min).

    - save=true (defaut) : persiste en base SQLite
    - save=false : preview sans DB

    Pour l'UI outreach, preferer POST /api/v1/search/async + GET /api/v1/search/status.
    """
    source = body.source if body else None
    save = body.save if body else True

    try:
        stats = await job_pipeline.run(source_slug=source, save_to_db=save)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        log.error("api.search_failed", error=str(e))
        raise HTTPException(status_code=500, detail=str(e)) from e

    if save:
        async with get_db_session() as db:
            result = await db.execute(
                select(JobPost)
                .options(
                    selectinload(JobPost.company),
                    selectinload(JobPost.contacts),
                    selectinload(JobPost.analysis),
                    selectinload(JobPost.source),
                )
                .order_by(JobPost.first_seen_at.desc())
                .limit(max(stats.get("new_jobs", 0), 1))
            )
            jobs = list(result.scalars())
        leads = [_job_to_lead(j) for j in jobs]
    else:
        leads = [_lead_from_dict(raw) for raw in stats.get("leads", [])]

    return SearchResponse(
        saved=save,
        stats=_stats_from_pipeline(stats),
        leads=leads,
    )


@app.get("/api/v1/jobs", response_model=JobLeadListOut)
async def list_jobs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: str | None = Query(None, description="Recherche titre/entreprise/lieu"),
    decision_maker_only: bool = Query(False),
    min_score: int | None = Query(None, ge=0, le=100, description="Score minimum"),
    tech_job_only: bool = Query(
        False,
        description="Uniquement les postes tech (score rule-based)",
    ),
    db: AsyncSession = Depends(get_db),
):
    base = select(JobPost).options(
        selectinload(JobPost.company),
        selectinload(JobPost.contacts),
        selectinload(JobPost.analysis),
        selectinload(JobPost.source),
    )

    if min_score is not None:
        base = base.join(JobAnalysis, JobPost.id == JobAnalysis.job_post_id).where(
            JobAnalysis.lead_score >= min_score
        )

    if q or decision_maker_only:
        base = base.join(Company, JobPost.company_id == Company.id, isouter=True)
        if decision_maker_only:
            base = base.join(Contact, Contact.job_post_id == JobPost.id).where(
                Contact.is_decision_maker == True
            )
        if q:
            like = f"%{q}%"
            base = base.where(
                JobPost.title.ilike(like)
                | JobPost.location.ilike(like)
                | Company.name.ilike(like)
            )
        if decision_maker_only:
            base = base.distinct()

    count_result = await db.execute(select(func.count()).select_from(base.subquery()))
    total = count_result.scalar() or 0

    offset = (page - 1) * page_size
    result = await db.execute(
        base.order_by(JobPost.first_seen_at.desc()).offset(offset).limit(page_size)
    )
    jobs = list(result.scalars().unique())

    if tech_job_only:
        filtered = []
        for job in jobs:
            score = score_lead(
                title=job.title,
                company_name=job.company.name if job.company else "",
                company_industry=job.company.industry if job.company else "",
                description=job.description,
                raw_content=job.raw_content or "",
            )
            if score.is_tech_job:
                filtered.append(job)
        jobs = filtered
        total = len(jobs)

    return JobLeadListOut(
        total=total,
        page=page,
        page_size=page_size,
        items=[_job_to_lead(j) for j in jobs],
    )


@app.get("/api/v1/jobs/{job_id}", response_model=JobLeadOut)
async def get_job(job_id: uuid.UUID, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(JobPost)
        .where(JobPost.id == job_id)
        .options(
            selectinload(JobPost.company),
            selectinload(JobPost.contacts),
            selectinload(JobPost.analysis),
            selectinload(JobPost.source),
        )
    )
    job = result.scalar_one_or_none()
    if not job:
        raise HTTPException(status_code=404, detail="Job post not found")
    return _job_to_lead(job)


@app.get("/api/v1/contacts", response_model=list[ContactOut])
async def list_contacts(
    decision_maker: bool | None = Query(None),
    recruiter: bool | None = Query(None),
    company_id: uuid.UUID | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    query = select(Contact).order_by(Contact.created_at.desc()).limit(limit)
    if decision_maker is not None:
        query = query.where(Contact.is_decision_maker == decision_maker)
    if recruiter is not None:
        query = query.where(Contact.is_recruiter == recruiter)
    if company_id:
        query = query.where(Contact.company_id == company_id)

    result = await db.execute(query)
    return [_contact_out(c) for c in result.scalars()]


@app.get("/api/v1/companies", response_model=list[CompanyOut])
async def list_companies(
    q: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
):
    query = select(Company).order_by(Company.updated_at.desc()).limit(limit)
    if q:
        query = query.where(Company.name.ilike(f"%{q}%"))
    result = await db.execute(query)
    return [_company_out(c) for c in result.scalars() if c]


@app.post("/api/v1/scan", response_model=ScanStatusOut, deprecated=True)
async def trigger_scan(body: ScanRequest | None = None):
    """Alias deprecated — utiliser POST /api/v1/search/async."""
    return await start_async_search(
        SearchRequest(source=body.source if body else None, save=True)
    )


def _scan_log(msg: str) -> None:
    _scan_state.setdefault("messages", []).append(msg)
    if len(_scan_state["messages"]) > 200:
        _scan_state["messages"] = _scan_state["messages"][-200:]
    log.info("api.scan_progress", msg=msg)


def _scan_stats(stats: dict[str, Any]) -> None:
    _scan_state["stats"] = {**_scan_state.get("stats", {}), **stats}
    contacts = stats.get("contacts_found", 0)
    if isinstance(contacts, int) and contacts > 0 and contacts % 5 == 0:
        _scan_log(f"{contacts} contacts enregistrés — rafraîchissement du tableau")


async def _run_search_background(source: str | None) -> None:
    from datetime import timezone

    try:
        _scan_state["started_at"] = datetime.now(timezone.utc).isoformat()
        _scan_state["messages"] = []
        _scan_state["stats"] = {"phase": "scan"}
        _scan_log("Démarrage du scan…")
        _scan_log(f"Sources : {source or 'Indeed France + LinkedIn Jobs'}")
        log.info("api.async_search_start", source=source or "all")
        stats = await job_pipeline.run(
            source_slug=source,
            save_to_db=True,
            progress=_scan_log,
            stats_callback=_scan_stats,
        )
        found = stats.get("jobs_found", 0)
        new = stats.get("new_jobs", 0)
        contacts = stats.get("contacts_found", 0)
        _scan_log(f"Scan terminé — {found} offres trouvées, {new} nouvelles, {contacts} contacts")
        _scan_state.update({
            "status": "done",
            "stats": stats,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
        log.info("api.async_search_done", jobs_found=found)
    except Exception as e:
        log.exception("api.async_search_failed", error=str(e))
        _scan_log(f"Erreur : {e}")
        _scan_state.update({
            "status": "error",
            "error": str(e),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })


def _on_background_task_done(task: asyncio.Task) -> None:
    if task.cancelled():
        return
    exc = task.exception()
    if exc:
        log.error("api.background_task_crashed", error=str(exc))


@app.post("/api/v1/search/async", response_model=ScanStatusOut)
async def start_async_search(body: SearchRequest | None = None):
    """
    Lance un scan en arriere-plan et sauvegarde en base (save=true).

    Suivre la progression via GET /api/v1/search/status.
    """
    async with _scan_lock:
        if _scan_state.get("status") == "running":
            raise HTTPException(status_code=409, detail="Scan already running")

        source = body.source if body else None
        _scan_state.update({
            "status": "running",
            "error": None,
            "stats": {},
            "messages": ["Initialisation du scan…"],
        })
        task = asyncio.create_task(_run_search_background(source))
        task.add_done_callback(_on_background_task_done)
        return ScanStatusOut(status="running", started_at=_scan_state.get("started_at"))


async def _run_re_enrich_background(limit: int) -> None:
    from datetime import timezone

    try:
        _scan_state["started_at"] = datetime.now(timezone.utc).isoformat()
        _scan_state["messages"] = []
        _scan_state["stats"] = {"phase": "re_enrich"}
        _scan_log("Ré-enrichissement contacts via site web entreprise…")
        stats = await job_pipeline.re_enrich_contacts(
            limit=limit, progress=_scan_log, stats_callback=_scan_stats
        )
        _scan_log(
            f"Terminé — {stats.get('jobs_processed', 0)} offres, "
            f"{stats.get('emails_found', 0)} emails"
        )
        _scan_state.update({
            "status": "done",
            "stats": stats,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
    except Exception as e:
        log.exception("api.re_enrich_failed", error=str(e))
        _scan_log(f"Erreur : {e}")
        _scan_state.update({
            "status": "error",
            "error": str(e),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })


async def _run_re_enrich_apollo_background(limit: int) -> None:
    from datetime import timezone

    try:
        _scan_state["started_at"] = datetime.now(timezone.utc).isoformat()
        _scan_state["messages"] = []
        _scan_state["stats"] = {"phase": "apollo_enrich"}
        _scan_log("Enrichissement Apollo + Kaspr…")
        stats = await job_pipeline.re_enrich_apollo_contacts(
            limit=limit, progress=_scan_log, stats_callback=_scan_stats
        )
        _scan_log(
            f"Terminé — {stats.get('jobs_updated', 0)} offres, "
            f"{stats.get('emails_found', 0)} emails, "
            f"{stats.get('phones_found', 0)} téléphones"
        )
        _scan_state.update({
            "status": "done",
            "stats": stats,
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })
    except Exception as e:
        log.exception("api.re_enrich_apollo_failed", error=str(e))
        _scan_log(f"Erreur : {e}")
        _scan_state.update({
            "status": "error",
            "error": str(e),
            "completed_at": datetime.now(timezone.utc).isoformat(),
        })


@app.post("/api/v1/outreach/re-enrich-apollo", response_model=ScanStatusOut)
async def start_re_enrich_apollo(limit: int = Query(200, ge=1, le=500)):
    """
    Enrichit email + téléphone via Apollo puis Kaspr pour les offres qui ont déjà un contact.
    Nécessite APOLLO_API_KEY et/ou KASPER_API_KEY.
    """
    if not settings.apollo_api_key and not settings.kaspr_api_key:
        raise HTTPException(
            status_code=400,
            detail="APOLLO_API_KEY or KASPER_API_KEY not configured",
        )

    async with _scan_lock:
        if _scan_state.get("status") == "running":
            raise HTTPException(status_code=409, detail="Task already running")

        _scan_state.update({
            "status": "running",
            "error": None,
            "stats": {},
            "messages": ["Initialisation Apollo + Kaspr…"],
        })
        task = asyncio.create_task(_run_re_enrich_apollo_background(limit))
        task.add_done_callback(_on_background_task_done)
        return ScanStatusOut(status="running", started_at=_scan_state.get("started_at"))


@app.post("/api/v1/outreach/re-enrich", response_model=ScanStatusOut)
async def start_re_enrich(limit: int = Query(100, ge=1, le=500)):
    """
    Ré-enrichit les offres existantes sans contact cadre exploitable.
    Source : site web entreprise (+ annonce). Hunter/Apollo si CONTACT_ENRICH_USE_APIS=true.
    """
    async with _scan_lock:
        if _scan_state.get("status") == "running":
            raise HTTPException(status_code=409, detail="Task already running")

        _scan_state.update({
            "status": "running",
            "error": None,
            "stats": {},
            "messages": ["Initialisation du ré-enrichissement…"],
        })
        task = asyncio.create_task(_run_re_enrich_background(limit))
        task.add_done_callback(_on_background_task_done)
        return ScanStatusOut(status="running", started_at=_scan_state.get("started_at"))


@app.get("/api/v1/search/status", response_model=ScanStatusOut)
async def search_status():
    """Etat du scan asynchrone (idle | running | done | error)."""
    return ScanStatusOut(
        status=_scan_state.get("status", "idle"),
        started_at=_scan_state.get("started_at"),
        completed_at=_scan_state.get("completed_at"),
        stats=_scan_state.get("stats", {}),
        messages=_scan_state.get("messages", []),
        error=_scan_state.get("error"),
    )


@app.get("/api/v1/scan/status", response_model=ScanStatusOut, deprecated=True)
async def scan_status():
    return await search_status()


from api.contacts import router as contacts_router
from api.outreach import router as outreach_router
from api.funding import router as funding_router

app.include_router(contacts_router)
app.include_router(outreach_router)
app.include_router(funding_router)


def create_app() -> FastAPI:
    return app
