"""
Notifier Agent — Sends recruitment lead alerts (email + pushover).
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
from core.constants import NotificationChannel, NotificationStatus
from core.logging_config import get_logger
from core.schemas import NotificationPayload
from services.pushover_service import pushover_service
from services.sendgrid_service import sendgrid_service

log = get_logger(__name__)

MIN_SCORE_PUSHOVER = 60
MIN_SCORE_EMAIL = 50


class NotifierAgent:
    """Multi-channel notification delivery for recruitment leads."""

    async def notify(
        self,
        payload: NotificationPayload,
        db: AsyncSession,
    ) -> dict[str, bool]:
        analysis = payload.analysis
        job = payload.job_post
        results: dict[str, bool] = {}

        log.info(
            "notifier.start",
            job_post_id=str(job.id),
            score=analysis.lead_score,
            priority=analysis.priority_level,
        )

        if analysis.lead_score >= MIN_SCORE_PUSHOVER:
            results["pushover"] = await self._send_pushover(payload, db)
        if analysis.lead_score >= MIN_SCORE_EMAIL:
            results["email"] = await self._send_email(payload, db)

        return results

    async def _send_pushover(self, payload: NotificationPayload, db: AsyncSession) -> bool:
        try:
            await pushover_service.send_job_lead(payload)
            await self._log_notification(db, payload.job_post.id, NotificationChannel.PUSHOVER, True)
            return True
        except Exception as e:
            log.error("notifier.pushover_failed", error=str(e))
            await self._log_notification(db, payload.job_post.id, NotificationChannel.PUSHOVER, False, str(e))
            return False

    async def _send_email(self, payload: NotificationPayload, db: AsyncSession) -> bool:
        try:
            sendgrid_service.send_job_lead(payload)
            await self._log_notification(
                db, payload.job_post.id, NotificationChannel.EMAIL, True,
                recipient=settings.notification_email,
            )
            return True
        except Exception as e:
            log.error("notifier.email_failed", error=str(e))
            await self._log_notification(db, payload.job_post.id, NotificationChannel.EMAIL, False, str(e))
            return False

    async def send_daily_digest(self, stats: dict) -> None:
        try:
            await pushover_service.send_daily_digest(stats)
        except Exception as e:
            log.error("notifier.pushover_digest_failed", error=str(e))
        try:
            sendgrid_service.send_daily_digest(stats)
        except Exception as e:
            log.error("notifier.email_digest_failed", error=str(e))

    async def _log_notification(
        self,
        db: AsyncSession,
        job_post_id: uuid.UUID,
        channel: NotificationChannel,
        success: bool,
        error: str = "",
        recipient: str = "",
    ) -> None:
        from core.models import NotificationLog
        db.add(NotificationLog(
            job_post_id=job_post_id,
            channel=channel.value,
            status=NotificationStatus.SENT.value if success else NotificationStatus.FAILED.value,
            recipient=recipient,
            sent_at=datetime.now(timezone.utc) if success else None,
            error_message=error,
        ))
        await db.flush()

    async def health_check(self) -> dict[str, bool]:
        return {
            "pushover": await pushover_service.health_check(),
            "sendgrid": sendgrid_service.health_check(),
        }


notifier_agent = NotifierAgent()
