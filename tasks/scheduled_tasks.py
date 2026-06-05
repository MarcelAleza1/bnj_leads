"""Celery task definitions."""

import asyncio

from core.logging_config import get_logger
from tasks.celery_app import app

log = get_logger(__name__)


def _run_async(coro):
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


@app.task(
    name="tasks.scheduled_tasks.run_full_scan",
    bind=True,
    max_retries=2,
    default_retry_delay=300,
    queue="default",
)
def run_full_scan(self):
    log.info("task.run_full_scan.start", task_id=self.request.id)
    try:
        from agents.job_pipeline import job_pipeline

        stats = _run_async(job_pipeline.run())
        log.info(
            "task.run_full_scan.complete",
            task_id=self.request.id,
            new_jobs=stats.get("new_jobs", 0),
            emails_found=stats.get("emails_found", 0),
        )
        return stats
    except Exception as exc:
        log.error("task.run_full_scan.failed", task_id=self.request.id, error=str(exc))
        raise self.retry(exc=exc) from exc


@app.task(
    name="tasks.scheduled_tasks.run_single_source",
    bind=True,
    max_retries=3,
    default_retry_delay=60,
    queue="default",
)
def run_single_source(self, source_slug: str):
    log.info("task.run_single_source.start", source=source_slug)
    try:
        from agents.search.registry import get_agent_by_slug

        agent_cls = get_agent_by_slug(source_slug)
        if not agent_cls:
            return {"error": f"Agent not found: {source_slug}"}

        async def _scan():
            agent = agent_cls()
            return await agent.search()

        jobs = _run_async(_scan())
        return {"source": source_slug, "jobs_found": len(jobs)}
    except Exception as exc:
        log.error("task.run_single_source.failed", source=source_slug, error=str(exc))
        raise self.retry(exc=exc) from exc


@app.task(name="tasks.scheduled_tasks.run_health_check", queue="default")
def run_health_check():
    log.info("task.health_check.start")

    async def _check():
        from agents.notifier import notifier_agent

        return await notifier_agent.health_check()

    try:
        health = _run_async(_check())
        failed = [name for name, ok in health.items() if not ok]
        if failed:
            log.warning("task.health_check.failures", failed=failed)
            from core.config import settings

            if settings.notifications_enabled:
                async def _alert():
                    from services.pushover_service import pushover_service

                    await pushover_service.send_alert(
                        title="Machine à Lead — service indisponible",
                        message=f"Services défaillants : {', '.join(failed)}",
                    )

                _run_async(_alert())
        return health
    except Exception as e:
        log.error("task.health_check.error", error=str(e))
        return {"error": str(e)}


@app.task(name="tasks.scheduled_tasks.analyze_pending", queue="default")
def analyze_pending_jobs():
    log.info("task.analyze_pending.start")

    async def _analyze():
        from sqlalchemy import select

        from agents.analyzer import analyzer_agent
        from agents.job_pipeline import _model_to_read
        from core.database import get_db_session
        from core.models import JobAnalysis, JobPost

        async with get_db_session() as db:
            result = await db.execute(
                select(JobPost).where(JobPost.is_processed == False).limit(20)
            )
            pending = list(result.scalars())
            analyzed = 0
            for job_model in pending:
                try:
                    job_read = _model_to_read(job_model)
                    analysis_create = await analyzer_agent.analyze(job_read)
                    db.add(JobAnalysis(
                        job_post_id=job_model.id,
                        summary=analysis_create.summary,
                        key_skills=analysis_create.key_skills,
                        seniority_level=analysis_create.seniority_level,
                        company_size_estimate=analysis_create.company_size_estimate.value,
                        decision_maker_titles=analysis_create.decision_maker_titles,
                        industry=analysis_create.industry,
                        lead_score=analysis_create.lead_score,
                        priority_level=analysis_create.priority_level.value,
                        outreach_tips=analysis_create.outreach_tips,
                        red_flags=analysis_create.red_flags,
                        model_used=analysis_create.model_used,
                        tokens_used=analysis_create.tokens_used,
                    ))
                    job_model.is_processed = True
                    analyzed += 1
                except Exception as e:
                    log.error(
                        "task.analyze_pending.failed",
                        job_id=str(job_model.id),
                        error=str(e),
                    )
            return analyzed

    count = _run_async(_analyze())
    log.info("task.analyze_pending.complete", analyzed=count)
    return {"analyzed": count}
