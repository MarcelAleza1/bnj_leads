"""Tests priorité téléphone décideurs FR (+32 06/07)."""

from services.phone_utils import (
    is_be_fr_mobile_32_06_07,
    is_french_mobile_06_07,
    pick_preferred_phone,
    prefer_mobile_in_field,
)


def test_be_fr_mobile_32_06_07():
    assert is_be_fr_mobile_32_06_07("+32 06 12 34 56 78")
    assert is_be_fr_mobile_32_06_07("+32 07 98 76 54 32")
    assert is_french_mobile_06_07("+32 06 12 34 56 78")
    assert not is_be_fr_mobile_32_06_07("+32 476 12 34 56")


def test_french_domestic_mobile():
    assert is_french_mobile_06_07("06 12 34 56 78")
    assert is_french_mobile_06_07("+33 6 12 34 56 78")
    assert not is_french_mobile_06_07("+33 1 23 45 67 89")


def test_pick_preferred_phone_32_06_over_landline():
    assert pick_preferred_phone(
        "+33 1 23 45 67 89",
        "+32 06 12 34 56 78",
    ) == "+32 06 12 34 56 78"


def test_pick_preferred_phone_domestic_06():
    assert pick_preferred_phone(
        "+33 1 23 45 67 89",
        "06 12 34 56 78",
    ) == "06 12 34 56 78"


def test_prefer_mobile_in_field_multiple():
    assert prefer_mobile_in_field("01 23 45 67 89 / +32 07 98 76 54 32") == "+32 07 98 76 54 32"
