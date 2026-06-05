import httpx

from core.config import settings
from core.constants import PriorityLevel
from core.exceptions import PushoverError
from core.logging_config import get_logger
from core.schemas import NotificationPayload

log = get_logger(__name__)

PUSHOVER_API_URL = "https://api.pushover.net/1/messages.json"

_PRIORITY_MAP = {
    PriorityLevel.HIGH: 1,
    PriorityLevel.MEDIUM: 0,
    PriorityLevel.LOW: -1,
}

_SOUND_MAP = {
    PriorityLevel.HIGH: "siren",
    PriorityLevel.MEDIUM: "pushover",
    PriorityLevel.LOW: "none",
}


class PushoverService:
    def __init__(self) -> None:
        self._app_token = settings.pushover_app_token
        self._user_key = settings.pushover_user_key

    async def send_job_lead(self, payload: NotificationPayload) -> None:
        job = payload.job_post
        analysis = payload.analysis
        company = job.company.name if job.company else "—"

        priority = _PRIORITY_MAP.get(analysis.priority_level, 0)
        sound = _SOUND_MAP.get(analysis.priority_level, "pushover")

        contact = next((c for c in payload.contacts if c.email and c.is_decision_maker), None)
        if not contact:
            contact = next((c for c in payload.contacts if c.email), None)

        contact_str = ""
        if contact:
            contact_str = f"\n📧 {contact.full_name}: {contact.email}"

        title = f"🇫🇷 Lead recrutement — Score {analysis.lead_score}/100"
        message = (
            f"🏢 {company}\n"
            f"💼 {job.title[:120]}\n"
            f"📍 {job.location or '—'}\n"
            f"🎯 {', '.join(analysis.decision_maker_titles[:2]) or '—'}"
            f"{contact_str}\n"
            f"📊 {analysis.summary[:180]}"
        )

        data = {
            "token": self._app_token,
            "user": self._user_key,
            "title": title,
            "message": message,
            "url": job.url,
            "url_title": "Voir l'offre",
            "priority": priority,
            "sound": sound,
        }
        await self._post(data)
        log.info("pushover.sent", job_post_id=str(job.id), score=analysis.lead_score)

    async def send_alert(self, title: str, message: str, url: str = "") -> None:
        data = {
            "token": self._app_token,
            "user": self._user_key,
            "title": title,
            "message": message,
            "priority": 1,
            "sound": "pushover",
        }
        if url:
            data["url"] = url
        await self._post(data)

    async def send_daily_digest(self, stats: dict) -> None:
        message = (
            f"Sources: {stats.get('sources_scanned', 0)} | "
            f"Nouveaux leads: {stats.get('new_jobs', 0)} | "
            f"Contacts: {stats.get('contacts_found', 0)}"
        )
        await self.send_alert("📊 Rapport recrutement", message)

    async def _post(self, data: dict) -> None:
        async with httpx.AsyncClient(timeout=15) as client:
            try:
                response = await client.post(PUSHOVER_API_URL, data=data)
                response.raise_for_status()
                result = response.json()
                if result.get("status") != 1:
                    raise PushoverError(f"Pushover returned error: {result}")
            except httpx.HTTPStatusError as e:
                raise PushoverError(f"Pushover HTTP error: {e}") from e
            except httpx.RequestError as e:
                raise PushoverError(f"Pushover request error: {e}") from e

    async def health_check(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.post(
                    "https://api.pushover.net/1/users/validate.json",
                    data={"token": self._app_token, "user": self._user_key},
                )
                return r.json().get("status") == 1
        except Exception:
            return False


pushover_service = PushoverService()
