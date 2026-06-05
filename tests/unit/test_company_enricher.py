"""Unit tests for company employee enrichment."""

import pytest

from core.constants import CompanySize
from services.company_enricher import (
    company_size_from_count,
    company_size_from_insee_tranche,
    parse_employee_text,
)


class TestParseEmployeeText:

    def test_range_with_employees_fr(self):
        result = parse_employee_text("Entreprise de 51 à 200 employés en France")
        assert result is not None
        assert result.employee_count == 125
        assert result.company_size == CompanySize.MEDIUM

    def test_plus_employees(self):
        result = parse_employee_text("10 001+ employés")
        assert result is not None
        assert result.employee_count == 10001
        assert result.company_size == CompanySize.CORPORATE

    def test_linkedin_style_range(self):
        result = parse_employee_text("51-200 employees")
        assert result is not None
        assert result.company_size == CompanySize.MEDIUM

    def test_single_number(self):
        result = parse_employee_text("Environ 350 collaborateurs")
        assert result is not None
        assert result.employee_count == 350
        assert result.company_size == CompanySize.LARGE

    def test_no_match(self):
        assert parse_employee_text("Poste CDI à Paris") is None


class TestCompanySizeMapping:

    def test_from_count(self):
        assert company_size_from_count(8) == CompanySize.MICRO
        assert company_size_from_count(45) == CompanySize.SMALL
        assert company_size_from_count(120) == CompanySize.MEDIUM
        assert company_size_from_count(800) == CompanySize.ENTERPRISE
        assert company_size_from_count(5000) == CompanySize.CORPORATE

    def test_from_insee_tranche(self):
        assert company_size_from_insee_tranche("12") == CompanySize.SMALL
        assert company_size_from_insee_tranche("52") == CompanySize.CORPORATE
        assert company_size_from_insee_tranche("NN") == CompanySize.UNKNOWN
