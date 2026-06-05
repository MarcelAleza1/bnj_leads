from datetime import datetime

import sendgrid
from sendgrid.helpers.mail import Content, Email, Mail, To

from core.config import settings
from core.constants import PriorityLevel
from core.exceptions import EmailError
from core.logging_config import get_logger
from core.schemas import NotificationPayload

log = get_logger(__name__)

_PRIORITY_COLOR = {
    PriorityLevel.HIGH: "#dc2626",
    PriorityLevel.MEDIUM: "#d97706",
    PriorityLevel.LOW: "#16a34a",
}


def _build_html(payload: NotificationPayload) -> str:
    job = payload.job_post
    analysis = payload.analysis
    company = job.company.name if job.company else "Entreprise non identifiée"
    priority_color = _PRIORITY_COLOR.get(analysis.priority_level, "#6b7280")

    salary_str = "Non spécifié"
    if job.salary_min and job.salary_max:
        salary_str = f"{job.salary_currency} {job.salary_min:,.0f} – {job.salary_max:,.0f}"
    elif job.salary_max:
        salary_str = f"Jusqu'à {job.salary_currency} {job.salary_max:,.0f}"

    contacts_rows = ""
    for c in payload.contacts[:8]:
        role = "Décisionnaire" if c.is_decision_maker else ("Recruteur" if c.is_recruiter else "Contact")
        contacts_rows += f"""
        <tr>
            <td style="padding:8px;border-bottom:1px solid #e5e7eb;">{c.full_name or "—"}</td>
            <td style="padding:8px;border-bottom:1px solid #e5e7eb;">{c.job_title or role}</td>
            <td style="padding:8px;border-bottom:1px solid #e5e7eb;">{c.email or "—"}</td>
            <td style="padding:8px;border-bottom:1px solid #e5e7eb;">{c.phone or "—"}</td>
        </tr>"""

    dm_titles = "".join(f"<li>{t}</li>" for t in analysis.decision_maker_titles[:6]) or "<li>—</li>"
    skills = "".join(f"<li>{s}</li>" for s in analysis.key_skills[:6]) or "<li>—</li>"

    return f"""<!DOCTYPE html>
<html lang="fr">
<head><meta charset="utf-8"><title>Nouveau Lead Recrutement</title></head>
<body style="font-family:Arial,sans-serif;max-width:700px;margin:0 auto;padding:20px;background:#f3f4f6;">
<div style="background:white;border-radius:8px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.1);">
  <div style="background:{priority_color};padding:20px;color:white;">
    <div style="font-size:12px;opacity:.9;">NOUVEAU LEAD — Score {analysis.lead_score}/100</div>
    <h2 style="margin:0;font-size:18px;">{job.title}</h2>
    <div style="margin-top:8px;font-size:14px;">{company} • {job.location or "France"}</div>
  </div>
  <div style="padding:24px;">
    <p><strong>Secteur:</strong> {analysis.industry or "—"} |
       <strong>Taille:</strong> {analysis.company_size_estimate} |
       <strong>Salaire:</strong> {salary_str}</p>
    <h3>🤖 Analyse</h3>
    <p>{analysis.summary}</p>
    <h3>🎯 Décisionnaires cibles</h3>
    <ul>{dm_titles}</ul>
    <h3>📇 Contacts</h3>
    <table style="width:100%;border-collapse:collapse;font-size:14px;">
      <tr style="background:#f9fafb;font-weight:bold;">
        <th style="padding:8px;text-align:left;">Nom</th>
        <th style="padding:8px;text-align:left;">Poste</th>
        <th style="padding:8px;text-align:left;">Email</th>
        <th style="padding:8px;text-align:left;">Téléphone</th>
      </tr>
      {contacts_rows or '<tr><td colspan="4" style="padding:8px;">Aucun contact direct</td></tr>'}
    </table>
    <h3>🏷️ Compétences</h3>
    <ul>{skills}</ul>
    <p><strong>💡 Conseil:</strong> {analysis.outreach_tips or "—"}</p>
    <div style="text-align:center;margin-top:24px;">
      <a href="{job.url}" style="background:{priority_color};color:white;padding:12px 24px;border-radius:6px;text-decoration:none;font-weight:bold;">
        Voir l'offre →
      </a>
    </div>
  </div>
  <div style="padding:16px;background:#f9fafb;font-size:12px;color:#6b7280;text-align:center;">
    Machine à Lead • {datetime.utcnow().strftime("%d/%m/%Y %H:%M UTC")}
  </div>
</div>
</body></html>"""


class SendGridService:
    def __init__(self) -> None:
        self._client = sendgrid.SendGridAPIClient(api_key=settings.sendgrid_api_key)
        self._from_email = settings.sendgrid_from_email
        self._from_name = settings.sendgrid_from_name
        self._to_email = settings.notification_email

    def send_job_lead(self, payload: NotificationPayload) -> None:
        job = payload.job_post
        analysis = payload.analysis
        company = job.company.name if job.company else "Entreprise"
        priority_emoji = {"HIGH": "🔴", "MEDIUM": "🟡", "LOW": "🟢"}.get(analysis.priority_level, "⚪")
        subject = (
            f"{priority_emoji} {company} — {job.title[:60]} "
            f"(Score {analysis.lead_score}/100)"
        )
        mail = Mail(
            from_email=Email(self._from_email, self._from_name),
            to_emails=To(self._to_email),
            subject=subject,
            html_content=Content("text/html", _build_html(payload)),
        )
        try:
            response = self._client.send(mail)
            if response.status_code not in (200, 202):
                raise EmailError(f"SendGrid returned status {response.status_code}")
            log.info("email.sent", to=self._to_email, subject=subject[:60])
        except Exception as e:
            if isinstance(e, EmailError):
                raise
            raise EmailError(f"SendGrid error: {e}") from e

    def send_daily_digest(self, stats: dict) -> None:
        subject = f"📊 Rapport recrutement — {stats.get('new_jobs', 0)} nouveaux leads"
        html = f"""<h2>Rapport quotidien Machine à Lead</h2>
        <table border="1" cellpadding="8" style="border-collapse:collapse;">
            <tr><th>Métrique</th><th>Valeur</th></tr>
            <tr><td>Sources scannées</td><td>{stats.get("sources_scanned", 0)}</td></tr>
            <tr><td>Postes trouvés</td><td>{stats.get("jobs_found", 0)}</td></tr>
            <tr><td>Nouveaux leads</td><td>{stats.get("new_jobs", 0)}</td></tr>
            <tr><td>Contacts enrichis</td><td>{stats.get("contacts_found", 0)}</td></tr>
            <tr><td>Erreurs</td><td>{stats.get("errors", 0)}</td></tr>
        </table>"""
        mail = Mail(
            from_email=Email(self._from_email, self._from_name),
            to_emails=To(self._to_email),
            subject=subject,
            html_content=Content("text/html", html),
        )
        self._client.send(mail)

    def health_check(self) -> bool:
        try:
            response = self._client.client.scopes.get()
            return response.status_code == 200
        except Exception:
            return False


sendgrid_service = SendGridService()
