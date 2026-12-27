import pytest

from app.services.student_search import build_student_search_query


def test_student_search_matches_name_mobile_or_national_code_and_limits_pii_fields():
    statement = build_student_search_query("  09123456789  ", page=2, page_size=5)
    compiled = str(statement.compile(compile_kwargs={"literal_binds": True}))

    assert "lower(student_profiles.full_name) LIKE lower('%09123456789%')" in compiled
    assert "lower(student_profiles.mobile) LIKE lower('%09123456789%')" in compiled
    assert "lower(student_profiles.national_code) LIKE lower('%09123456789%')" in compiled
    assert "users.telegram_id" in compiled
    assert "LIMIT 5 OFFSET 5" in compiled


def test_student_search_rejects_empty_query_and_invalid_pagination():
    with pytest.raises(ValueError):
        build_student_search_query("   ")
    with pytest.raises(ValueError):
        build_student_search_query("علی", page=0)
    with pytest.raises(ValueError):
        build_student_search_query("علی", page_size=51)


def test_student_search_escapes_like_wildcards_and_caps_query_length():
    statement = build_student_search_query("50%_off")
    compiled = str(statement.compile(compile_kwargs={"literal_binds": True}))
    assert "50\\%\\_off" in compiled
    with pytest.raises(ValueError):
        build_student_search_query("x" * 81)
