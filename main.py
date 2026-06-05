"""
Machine à Lead — CLI entry point.

Usage:
  python main.py hunt                      # Pipeline complet (offres + contacts)
  python main.py hunt --preview            # Sans base de données
  python main.py hunt --source indeed_france
  python main.py init --seed               # Initialiser SQLite/PostgreSQL
  python main.py status                    # Vérifier la base de données
  python main.py api                       # API REST
"""

import asyncio
import uuid
from typing import TYPE_CHECKING

import typer

from core.config import settings
from core.logging_config import configure_logging

if TYPE_CHECKING:
    from rich.console import Console

configure_logging(debug=settings.app_debug, sentry_dsn=settings.sentry_dsn)

app = typer.Typer(
    name="leads",
    help="Machine à Lead — Offres d'emploi, recruteurs et décisionnaires",
)


def _console() -> "Console":
    from rich.console import Console

    return Console()


def _print_pipeline_stats(stats: dict) -> None:
    c = _console()
    c.print("\n[bold green]Pipeline terminé ![/bold green]")
    for key in (
        "sources_scanned",
        "jobs_found",
        "new_jobs",
        "recruiters_found",
        "decision_makers_found",
        "emails_found",
        "contacts_found",
        "analyzed",
        "notified",
        "errors",
    ):
        if key in stats:
            c.print(f"  {key}: {stats[key]}")


def _print_leads_table(leads: list[dict], limit: int = 10) -> None:
    from rich.table import Table

    c = _console()
    table = Table(title=f"Leads — {min(limit, len(leads))} premiers résultats")
    table.add_column("Poste", style="bold", max_width=35)
    table.add_column("Entreprise", max_width=20)
    table.add_column("Recruteur", max_width=18)
    table.add_column("Contacts", max_width=8)
    table.add_column("Emails", max_width=8)

    for lead in leads[:limit]:
        contacts = lead.get("contacts", [])
        emails = sum(1 for c in contacts if c.get("email"))
        recruiters = sum(1 for c in contacts if c.get("is_recruiter"))
        table.add_row(
            lead.get("title", "")[:35],
            (lead.get("company") or "—")[:20],
            (lead.get("recruiter") or "—")[:18],
            str(len(contacts)),
            str(emails if emails else recruiters),
        )
    c.print(table)

    c.print("\n[dim]Détail contacts (3 premiers leads) :[/dim]")
    for lead in leads[:3]:
        c.print(f"\n  [bold]{lead.get('title', '')[:60]}[/bold]")
        c.print(f"  {lead.get('company', '—')} — {lead.get('url', '')}")
        for contact in lead.get("contacts", [])[:4]:
            role = (
                "RH"
                if contact.get("is_recruiter")
                else ("DM" if contact.get("is_decision_maker") else "—")
            )
            email = contact.get("email") or "pas d'email"
            c.print(
                f"    [{role}] {contact.get('name') or '—'} — "
                f"{contact.get('title') or '—'} — {email}"
            )


@app.command()
def hunt(
    source: str = typer.Option(None, "--source", "-s", help="indeed_france ou linkedin_jobs"),
    preview: bool = typer.Option(False, "--preview", "-p", help="Sans base de données"),
    limit: int = typer.Option(10, "--limit", "-n", help="Résultats affichés (mode preview)"),
):
    """Pipeline recrutement : offres, recruteur, decisionnaires, emails."""

    async def _hunt():
        from agents.job_pipeline import job_pipeline

        c = _console()
        if preview:
            c.print("[bold]Mode aperçu — scan + enrichissement sans base[/bold]")
            stats = await job_pipeline.run(source, save_to_db=False)
            leads = stats.get("leads", [])
            if not leads:
                c.print("[yellow]Aucun résultat.[/yellow]")
                return
            _print_pipeline_stats(stats)
            _print_leads_table(leads, limit=limit)
            return

        c.print("[bold]Lancement du pipeline recrutement...[/bold]")
        stats = await job_pipeline.run(source, save_to_db=True)
        _print_pipeline_stats(stats)

    asyncio.run(_hunt())


@app.command()
def scan(
    source: str = typer.Option(None, "--source", "-s", help="Alias de hunt --source"),
):
    """Alias de hunt — pipeline complet avec sauvegarde en base."""
    hunt(source=source, preview=False, limit=10)


@app.command()
def status():
    """Vérifier la connexion à la base de données."""

    async def _check():
        from sqlalchemy import text
        from core.database import get_db_session

        from rich.table import Table

        c = _console()
        c.print("[bold]Vérification des services...[/bold]\n")
        results: dict[str, bool] = {}

        try:
            async with get_db_session() as db:
                await db.execute(text("SELECT 1"))
            results["database"] = True
        except Exception:
            results["database"] = False

        if settings.notifications_enabled:
            from agents.notifier import notifier_agent
            results.update(await notifier_agent.health_check())

        table = Table(title="État des services")
        table.add_column("Service", style="bold")
        table.add_column("Statut")
        for service, ok in results.items():
            table.add_row(
                service.title(),
                "[green]✓ OK[/green]" if ok else "[red]✗ ERREUR[/red]",
            )
        c.print(table)
        if not all(results.values()):
            raise typer.Exit(1)

    asyncio.run(_check())


@app.command()
def sources():
    """Lister les sources d'offres d'emploi enregistrées."""
    from agents.search.registry import get_all_agents
    from rich.table import Table

    c = _console()
    agents = get_all_agents()
    table = Table(title=f"Sources ({len(agents)})")
    table.add_column("Slug", style="cyan")
    table.add_column("Nom", style="white")
    table.add_column("Catégorie", style="yellow")

    for cls in agents:
        table.add_row(cls.source_slug, cls.source_name, cls.source_category.value)
    c.print(table)


@app.command()
def init(
    seed: bool = typer.Option(True, "--seed/--no-seed"),
    reset: bool = typer.Option(False, "--reset", help="Supprimer et recréer les tables"),
):
    """Initialiser la base et enregistrer les sources."""

    async def _init():
        from core.database import init_db

        c = _console()
        if reset:
            typer.confirm("Cela supprimera toutes les tables. Continuer ?", abort=True)
            from core.database import Base, engine

            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.drop_all)
            c.print("[yellow]Tables supprimées[/yellow]")

        await init_db()
        c.print("[green]✓ Base initialisée[/green]")

        if seed:
            from scripts.seed_sources import seed_sources

            await seed_sources()
            c.print("[green]✓ Sources enregistrées[/green]")

    asyncio.run(_init())


@app.command()
def analyze(job_id: str = typer.Argument(..., help="UUID du poste à analyser")):
    """Analyser manuellement une offre avec l'IA."""

    async def _analyze():
        from sqlalchemy import select

        from agents.analyzer import analyzer_agent
        from agents.job_pipeline import _model_to_read
        from core.database import get_db_session
        from core.models import JobPost

        async with get_db_session() as db:
            result = await db.execute(select(JobPost).where(JobPost.id == uuid.UUID(job_id)))
            job = result.scalar_one_or_none()
            c = _console()
            if not job:
                c.print(f"[red]Offre introuvable : {job_id}[/red]")
                raise typer.Exit(1)

            job_read = _model_to_read(job)
            analysis = await analyzer_agent.analyze(job_read)
            c.print("\n[bold]Analyse[/bold]")
            c.print(f"Score : [bold]{analysis.lead_score}/100[/bold]")
            c.print(f"Priorité : {analysis.priority_level.value}")
            c.print(f"Décisionnaires : {', '.join(analysis.decision_maker_titles)}")
            c.print(f"\n[bold]Résumé :[/bold]\n{analysis.summary}")

    asyncio.run(_analyze())


@app.command()
def api(
    host: str = typer.Option(None, "--host", "-h", help="Remplacer API_HOST du .env"),
    port: int = typer.Option(None, "--port", "-p", help="Remplacer API_PORT du .env"),
    reload: bool = typer.Option(False, "--reload"),
):
    """Démarrer l'API REST. Docs : http://127.0.0.1:8000/docs"""
    import uvicorn

    bind_host = host or settings.api_host
    bind_port = port or settings.api_port
    print(f"API  : http://{bind_host}:{bind_port}")
    print(f"Docs : http://{bind_host}:{bind_port}/docs")
    uvicorn.run("api.app:app", host=bind_host, port=bind_port, reload=reload)


if __name__ == "__main__":
    app()
