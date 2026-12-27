import pytest

from app.services.registration import parse_registration_details


def test_parse_registration_details_accepts_name_mobile_and_optional_national_code():
    details = parse_registration_details("علی رضایی | 09123456789 | 1234567890")
    assert details == {
        "full_name": "علی رضایی",
        "mobile": "09123456789",
        "national_code": "1234567890",
    }


def test_parse_registration_details_accepts_persian_digits_and_no_national_code():
    details = parse_registration_details("مریم احمدی | ۰۹۱۲۳۴۵۶۷۸۹")
    assert details["mobile"] == "09123456789"
    assert details["national_code"] is None


@pytest.mark.parametrize("value", [
    "علی رضایی",
    "| 09123456789",
    "علی رضایی | 123",
    "علی رضایی | 09123456789 | 123",
    "علی رضایی | 09123456789 | 1234567890 | extra",
])
def test_parse_registration_details_rejects_invalid_input(value):
    with pytest.raises(ValueError):
        parse_registration_details(value)
