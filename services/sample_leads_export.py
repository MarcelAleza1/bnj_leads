"""Export Excel — offres visibles à l'écran (filtres + page) ou échantillon legacy."""

from __future__ import annotations

import zipfile
from io import BytesIO
from xml.sax.saxutils import escape

import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from core.models import JobPost
from services.outreach_contact import (
    is_generic_name,
    is_placeholder_name,
    is_valid_email,
)
from services.outreach_export import (
    CSV_HEADERS,
    _company_phone,
    lead_to_csv_row,
    pick_export_contact,
    split_phone_numbers,
)
from services.outreach_export_prep import prepare_jobs_for_export
from services.outreach_filters import build_outreach_query, matches_sector_filters, outreach_order
from services.outreach_person_dedup import dedupe_jobs_by_person


def _col_letter(index: int) -> str:
    result = ""
    n = index
    while True:
        result = chr(65 + n % 26) + result
        n = n // 26 - 1
        if n < 0:
            break
    return result


def _cell(ref: str, value: str | int, *, string_table: list[str]) -> str:
    if value == "" or value is None:
        return f'<c r="{ref}"/>'
    if isinstance(value, int):
        return f'<c r="{ref}"><v>{value}</v></c>'
    idx = string_table.index(str(value))
    return f'<c r="{ref}" t="s"><v>{idx}</v></c>'


def build_xlsx(rows: list[list[str | int]], headers: list[str]) -> bytes:
    string_table: list[str] = []
    for row in [headers, *rows]:
        for cell in row:
            text = str(cell)
            if text not in string_table:
                string_table.append(text)

    sheet_rows = []
    for r_idx, row in enumerate([headers, *rows], start=1):
        cells = []
        for c_idx, cell in enumerate(row):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            cells.append(_cell(ref, cell, string_table=string_table))
        sheet_rows.append(f'<row r="{r_idx}">{"".join(cells)}</row>')

    si_items = "".join(f"<si><t>{escape(s)}</t></si>" for s in string_table)
    sheet_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetData>{"".join(sheet_rows)}</sheetData>
</worksheet>"""
    workbook_xml = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="Leads" sheetId="1" r:id="rId1"/></sheets>
</workbook>"""
    shared_strings_xml = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(string_table)}" uniqueCount="{len(string_table)}">{si_items}</sst>"""
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
  <Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>
</Types>"""
    rels_root = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""
    rels_workbook = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
  <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>
</Relationships>"""

    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels_root)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_workbook)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
        zf.writestr("xl/sharedStrings.xml", shared_strings_xml)
    return buf.getvalue()


def qualifies_sample_job(job: JobPost, *, require_linkedin: bool = True) -> bool:
    """Nom cadre + email + téléphone (+ LinkedIn si require_linkedin)."""
    contact = pick_export_contact(job)
    if not contact:
        return False
    name = (contact.full_name or "").strip()
    if is_generic_name(name) or is_placeholder_name(name):
        return False
    if not is_valid_email(contact.email or ""):
        return False
    if require_linkedin and not (contact.linkedin_url or "").strip():
        return False
    landline, mobile = split_phone_numbers(contact.phone or "")
    return bool(landline or mobile or _company_phone(job))


async def collect_sample_jobs(
    db: AsyncSession,
    *,
    limit: int = 5,
    posted_days: int = 90,
) -> list[JobPost]:
    base = build_outreach_query(
        min_score=None,
        source=None,
        q=None,
        has_contact=True,
        has_email=None,
        posted_days=posted_days,
        min_employees=None,
    )
    order = outreach_order(None)
    result = await db.execute(
        base.options(
            selectinload(JobPost.company),
            selectinload(JobPost.contacts),
            selectinload(JobPost.analysis),
        )
        .order_by(order)
        .limit(1500)
    )
    jobs = list(result.scalars().unique())

    samples: list[JobPost] = []
    seen_companies: set[str] = set()

    def try_add(job: JobPost, *, require_linkedin: bool) -> bool:
        if not qualifies_sample_job(job, require_linkedin=require_linkedin):
            return False
        company_key = str(job.company_id or (job.company.name if job.company else job.id))
        if company_key in seen_companies:
            return False
        seen_companies.add(company_key)
        samples.append(job)
        return len(samples) >= limit

    for job in jobs:
        if try_add(job, require_linkedin=True):
            return samples
    for job in jobs:
        if try_add(job, require_linkedin=False):
            return samples
    return samples


async def collect_filtered_jobs(
    db: AsyncSession,
    *,
    limit: int = 5000,
    q: str | None = None,
    min_score: int | None = None,
    tech_job_only: bool = False,
    non_tech_company_only: bool = False,
    has_contact: bool | None = None,
    has_email: bool | None = None,
    source: str | None = None,
    posted_days: int | None = None,
    min_employees: int | None = None,
    unique_person: bool = False,
) -> list[JobPost]:
    """Toutes les offres correspondant aux filtres (toutes pages du tableau)."""
    base = build_outreach_query(
        min_score=min_score,
        source=source,
        q=q,
        has_contact=has_contact,
        has_email=has_email,
        posted_days=posted_days,
        min_employees=min_employees,
    )
    order = outreach_order(min_score)
    post_filter = tech_job_only or non_tech_company_only
    load_opts = (
        selectinload(JobPost.company),
        selectinload(JobPost.contacts),
        selectinload(JobPost.analysis),
    )

    if post_filter or unique_person:
        result = await db.execute(base.options(*load_opts).order_by(order))
        filtered = [
            job
            for job in result.scalars().unique()
            if matches_sector_filters(
                job,
                tech_job_only=tech_job_only,
                non_tech_company_only=non_tech_company_only,
            )
        ]
        if unique_person:
            filtered = dedupe_jobs_by_person(filtered)
        return filtered[:limit]

    result = await db.execute(
        base.options(*load_opts).order_by(order).limit(limit)
    )
    return list(result.scalars().unique())


async def build_filtered_leads_xlsx(
    db: AsyncSession,
    http_client: httpx.AsyncClient,
    *,
    limit: int = 5000,
    q: str | None = None,
    min_score: int | None = None,
    tech_job_only: bool = False,
    non_tech_company_only: bool = False,
    has_contact: bool | None = None,
    has_email: bool | None = None,
    source: str | None = None,
    posted_days: int | None = None,
    min_employees: int | None = None,
    unique_person: bool = False,
    parse_locations: bool = True,
) -> tuple[bytes, int]:
    """Excel de toutes les offres après filtres (toutes pages confondues)."""
    jobs = await collect_filtered_jobs(
        db,
        limit=limit,
        q=q,
        min_score=min_score,
        tech_job_only=tech_job_only,
        non_tech_company_only=non_tech_company_only,
        has_contact=has_contact,
        has_email=has_email,
        source=source,
        posted_days=posted_days,
        min_employees=min_employees,
        unique_person=unique_person,
    )
    if not jobs:
        return build_xlsx([], CSV_HEADERS), 0

    contexts = await prepare_jobs_for_export(
        jobs,
        db,
        http_client,
        enrich_apollo=False,
        parse_locations=parse_locations,
    )

    rows: list[list[str | int]] = []
    for job in jobs:
        row = lead_to_csv_row(job, ctx=contexts.get(job.id))
        if row:
            rows.append(row)

    return build_xlsx(rows, CSV_HEADERS), len(rows)


async def build_sample_leads_xlsx(
    db: AsyncSession,
    http_client: httpx.AsyncClient,
    *,
    limit: int = 5,
    parse_locations: bool = True,
) -> tuple[bytes, int]:
    jobs = await collect_sample_jobs(db, limit=limit)
    if not jobs:
        return build_xlsx([], CSV_HEADERS), 0

    contexts = await prepare_jobs_for_export(
        jobs,
        db,
        http_client,
        enrich_apollo=False,
        parse_locations=parse_locations,
    )

    rows: list[list[str | int]] = []
    for job in jobs:
        row = lead_to_csv_row(job, ctx=contexts.get(job.id))
        if row:
            rows.append(row)

    return build_xlsx(rows, CSV_HEADERS), len(rows)
