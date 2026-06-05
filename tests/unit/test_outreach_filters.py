"""Tests filtres outreach."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from core.constants import CompanySize
from services.outreach_filters import COMPANY_SIZE_50_PLUS, publication_cutoff


def test_publication_cutoff_today_paris():
    cutoff = publication_cutoff(0)
    assert cutoff.tzinfo == timezone.utc
    paris = cutoff.astimezone(ZoneInfo("Europe/Paris"))
    assert paris.hour == 0
    assert paris.minute == 0


def test_publication_cutoff_week():
    today = publication_cutoff(0)
    week = publication_cutoff(7)
    assert week < today


def test_company_size_50_plus_includes_medium():
    assert CompanySize.MEDIUM.value in COMPANY_SIZE_50_PLUS
    assert CompanySize.SMALL.value not in COMPANY_SIZE_50_PLUS
