"""
Génère un aperçu HTML statique des leads (sans serveur web).
Usage interne depuis: python main.py preview --save
"""

from __future__ import annotations

from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any


def build_html(leads: list[dict[str, Any]], stats: dict[str, Any]) -> str:
    rows = ""
    for lead in leads:
        badge = "Indeed" if "indeed" in lead.get("source_slug", "") else "LinkedIn"
        badge_class = "indeed" if badge == "Indeed" else "linkedin"
        contacts = lead.get("recruiter_name") or "—"
        if lead.get("contacts"):
            for c in lead["contacts"]:
                if c.get("email"):
                    contacts += f"<br><small>{escape(c['email'])}</small>"

        rows += f"""
        <tr>
          <td><span class="badge {badge_class}">{badge}</span></td>
          <td>
            <strong>{escape(lead.get('title', ''))}</strong><br>
            <span class="company">{escape(lead.get('company_name') or 'Entreprise non identifiée')}</span>
          </td>
          <td>{escape(lead.get('location') or '—')}</td>
          <td>{contacts}</td>
          <td><a href="{escape(lead.get('url', '#'))}" target="_blank">Voir →</a></td>
        </tr>"""

    if not rows:
        rows = '<tr><td colspan="5" class="empty">Aucun poste trouvé lors du scan.</td></tr>'

    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <title>Aperçu Pipeline — Machine à Lead</title>
  <style>
    body {{ font-family:Segoe UI,sans-serif; background:#0f172a; color:#e2e8f0; margin:0; padding:2rem; }}
    h1 {{ font-size:1.5rem; margin-bottom:0.25rem; }}
    .sub {{ color:#94a3b8; margin-bottom:1.5rem; }}
    .stats {{ display:flex; gap:1rem; flex-wrap:wrap; margin-bottom:1.5rem; }}
    .stat {{ background:#1e293b; border:1px solid #334155; border-radius:10px; padding:1rem 1.25rem; min-width:120px; }}
    .stat .n {{ font-size:1.8rem; font-weight:700; }}
    .stat .l {{ color:#94a3b8; font-size:0.75rem; text-transform:uppercase; }}
    table {{ width:100%; border-collapse:collapse; background:#1e293b; border-radius:12px; overflow:hidden; }}
    th,td {{ padding:0.85rem 1rem; text-align:left; border-bottom:1px solid #334155; vertical-align:top; }}
    th {{ background:#172033; color:#94a3b8; font-size:0.75rem; text-transform:uppercase; }}
    .badge {{ padding:0.15rem 0.5rem; border-radius:999px; font-size:0.72rem; font-weight:600; }}
    .indeed {{ background:#1d4ed833; color:#93c5fd; }}
    .linkedin {{ background:#0e749033; color:#67e8f9; }}
    .company {{ color:#94a3b8; font-size:0.9rem; }}
    a {{ color:#60a5fa; }}
    .empty {{ text-align:center; color:#94a3b8; padding:2rem; }}
    footer {{ margin-top:1.5rem; color:#64748b; font-size:0.85rem; }}
  </style>
</head>
<body>
  <h1>🇫🇷 Aperçu Pipeline — Décisionnaires France</h1>
  <p class="sub">Indeed France + LinkedIn Jobs · généré le {datetime.now().strftime('%d/%m/%Y à %H:%M')}</p>

  <div class="stats">
    <div class="stat"><div class="n">{stats.get('jobs_found', 0)}</div><div class="l">Postes</div></div>
    <div class="stat"><div class="n">{stats.get('indeed_count', 0)}</div><div class="l">Indeed</div></div>
    <div class="stat"><div class="n">{stats.get('linkedin_count', 0)}</div><div class="l">LinkedIn</div></div>
    <div class="stat"><div class="n">{stats.get('with_company', 0)}</div><div class="l">Avec entreprise</div></div>
  </div>

  <table>
    <thead><tr><th>Source</th><th>Poste / Entreprise</th><th>Lieu</th><th>Recruteur</th><th>Lien</th></tr></thead>
    <tbody>{rows}</tbody>
  </table>

  <footer>Machine à Lead · Relancez avec <code>python main.py preview --save</code></footer>
</body>
</html>"""


def save_preview_html(leads: list[dict[str, Any]], stats: dict[str, Any], path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(build_html(leads, stats), encoding="utf-8")
    return path.resolve()
