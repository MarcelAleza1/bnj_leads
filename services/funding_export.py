"""Export CSV levées de fonds."""

from __future__ import annotations

import csv
import io
from typing import Any

from core.models import JobPost
from services.funding_intel import latest_funding_round, rounds_from_intel_data

CSV_HEADERS = [
    "company name",
    "job title",
    "website url",
    "location",
    "funding summary",
    "last funding round",
    "last funding amount",
    "last funding year",
    "lead investors",
    "recent funding",
    "rounds count",
]


def job_to_funding_row(job: JobPost) -> list[str]:
    company = job.company
    intel = (company.intel_data or {}) if company else {}
    rounds = rounds_from_intel_data(intel)
    latest = latest_funding_round(rounds)
    investors = ", ".join(latest.investors[:5]) if latest else ""
    return [
        (company.name if company else "") or "",
        (job.title or "").strip(),
        (company.website if company else "") or "",
        (job.location or "").strip(),
        str(intel.get("funding_summary") or ""),
        latest.round_type if latest else "",
        latest.amount if latest else "",
        latest.year if latest else "",
        investors,
        "yes" if intel.get("recent_funding") else "no",
        str(len(rounds)),
    ]


def build_funding_csv(jobs: list[JobPost]) -> str:
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer, quoting=csv.QUOTE_ALL, lineterminator="\n")
    writer.writerow(CSV_HEADERS)
    for job in jobs:
        if job.company:
            writer.writerow(job_to_funding_row(job))
    return buffer.getvalue()
