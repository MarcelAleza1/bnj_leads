"""
Test a single recruitment source agent independently.
Usage:
  python scripts/test_source.py indeed_france
  python scripts/test_source.py linkedin_jobs --limit 5
  python scripts/test_source.py --list
"""

import argparse
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rich.console import Console
from rich.json import JSON
from rich.panel import Panel
from rich.table import Table

from core.logging_config import configure_logging

configure_logging(debug=True)
console = Console()


def parse_args():
    parser = argparse.ArgumentParser(description="Test a recruitment source agent")
    parser.add_argument("source", nargs="?", help="Source slug (indeed_france, linkedin_jobs)")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--health", action="store_true")
    return parser.parse_args()


async def list_all_sources():
    from agents.search.registry import get_all_agents
    table = Table(title="Registered Recruitment Sources")
    table.add_column("Slug", style="bold cyan")
    table.add_column("Name", style="white")
    table.add_column("Category", style="yellow")
    for cls in get_all_agents():
        table.add_row(cls.source_slug, cls.source_name, cls.source_category.value)
    console.print(table)


async def test_source(slug: str, limit: int, save: bool, health_only: bool):
    from agents.search.registry import get_agent_by_slug

    agent_cls = get_agent_by_slug(slug)
    if not agent_cls:
        console.print(f"[red]Source '{slug}' not found.[/red]")
        sys.exit(1)

    console.print(Panel(
        f"[bold]{agent_cls.source_name}[/bold]\nURL: {agent_cls.base_url}",
        title="Source Info",
    ))
    agent = agent_cls()

    if health_only:
        ok = await agent.health_check()
        console.print("[green]✓ OK[/green]" if ok else "[red]✗ FAILED[/red]")
        return

    console.print("\n[bold]Fetching job posts...[/bold]")
    results = await agent.search()
    if not results:
        console.print("[yellow]No results[/yellow]")
        return

    table = Table(title=f"Top {min(limit, len(results))} results")
    table.add_column("#", width=3)
    table.add_column("Title", max_width=45)
    table.add_column("Company", max_width=25)
    table.add_column("Location", max_width=20)

    for i, r in enumerate(results[:limit], 1):
        table.add_row(str(i), r.title[:45], r.company_name[:25] or "—", r.location[:20] or "—")
    console.print(table)

    if results:
        first = results[0]
        detail = {
            "external_id": first.external_id,
            "title": first.title,
            "company_name": first.company_name,
            "url": first.url,
            "location": first.location,
            "recruiter_name": first.recruiter_name,
        }
        console.print(JSON(json.dumps(detail, ensure_ascii=False, indent=2)))

    if save:
        with open("output.json", "w", encoding="utf-8") as f:
            json.dump([r.model_dump(mode="json") for r in results], f, ensure_ascii=False, indent=2, default=str)
        console.print(f"[green]Saved {len(results)} results to output.json[/green]")


async def main():
    args = parse_args()
    if args.list or not args.source:
        await list_all_sources()
        return
    await test_source(args.source, args.limit, args.save, args.health)


if __name__ == "__main__":
    asyncio.run(main())
