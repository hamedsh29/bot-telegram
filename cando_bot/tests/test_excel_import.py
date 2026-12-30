from pathlib import Path
from inspect import signature
from types import SimpleNamespace

from openpyxl import Workbook

from app.services.excel_import import (
    _department_slug,
    _integer,
    _source_identity,
    course_model_values,
    course_identity_matches,
    import_courses,
    import_students,
    read_course_rows,
    read_student_rows,
    summarize_import,
)


def test_integer_parser_rejects_malformed_or_fractional_values_instead_of_silently_zeroing():
    import pytest
    assert _integer("12") == 12
    assert _integer(0) == 0
    with pytest.raises(ValueError):
        _integer("not-a-number")
    with pytest.raises(ValueError):
        _integer("12.5")


def test_synthetic_course_workbook_reads_source_row_numbers(tmp_path: Path):
    path = tmp_path / "courses.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Page1"
    ws.append(["بله", None, "K01", 18_900_000, 12, "-", "Candokids", "Kids", "انگلیسی", 1])
    ws.append([None] * 10)
    ws.append(["بله", None, "K02", 0, 8, "Candokids plus", "تعیین سطح", "General", "انگلیسی", 2])
    wb.save(path)

    rows = read_course_rows(path)
    assert len(rows) == 2
    assert [row["source_row_number"] for row in rows] == [1, 3]
    assert rows[0]["price_irr"] == 18_900_000
    assert rows[1]["price_irr"] == 0
    assert rows[0]["prerequisite_text"] is None
    assert rows[1]["prerequisite_text"] == "Candokids plus"


def test_synthetic_student_workbook_preserves_all_source_columns(tmp_path: Path):
    path = tmp_path / "students.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Page1"
    cells = [None] * 36
    cells[6] = "انگلیسی"
    cells[12] = "09120000000"
    cells[31] = "نام‌خانوادگی"
    cells[32] = "نام"
    cells[33] = "0012345678"
    cells[34] = "ALT-1"
    ws.append(cells)
    wb.save(path)

    rows = read_student_rows(path)
    assert len(rows) == 1
    assert rows[0]["full_name"] == "نام نام‌خانوادگی"
    assert rows[0]["national_code"] == "0012345678"
    assert "column_36" in rows[0]["raw_data"] or "column_35" in rows[0]["raw_data"]


def test_preview_flags_duplicate_ids_and_mobiles_without_exposing_values():
    courses = [{"source_row_number": 1, "price_irr": 0, "title": "عنوان"}]
    students = [
        {"source_row_number": 4, "national_code": "secret-id", "student_mobile": "secret-phone", "father_mobile": "father-phone-1", "birth_date": "1380/01/01", "full_name": "A"},
        {"source_row_number": 9, "national_code": "secret-id", "student_mobile": "secret-phone", "father_mobile": "father-phone-2", "birth_date": "1381/02/02", "full_name": "B"},
        {"source_row_number": 10, "national_code": None, "student_mobile": None, "father_mobile": None, "birth_date": None, "full_name": None},
    ]
    report = summarize_import(courses, students)
    rendered = str(report)
    assert report["courses"]["zero_price_rows"] == 1
    assert report["students"]["duplicate_national_code_rows"] == [4, 9]
    assert report["students"]["duplicate_student_mobile_rows"] == [4, 9]
    assert report["students"]["missing_name_rows"] == [10]
    assert report["students"]["missing_student_mobile_rows"] == [10]
    assert report["students"]["missing_father_mobile_rows"] == [10]
    assert report["students"]["missing_birth_date_rows"] == [10]
    assert "secret-id" not in rendered
    assert "secret-phone" not in rendered


def test_preview_flags_malformed_identifier_formats_without_exposing_values():
    courses = []
    students = [
        {"source_row_number": 12, "national_code": "bad-secret-id", "student_mobile": "bad-secret-phone", "father_mobile": "09123456789"},
        {"source_row_number": 13, "national_code": "0012345678", "student_mobile": "09123456789", "father_mobile": "bad-father-phone"},
    ]
    report = summarize_import(courses, students)
    rendered = str(report)
    assert report["students"]["invalid_national_code_format_rows"] == [12]
    assert report["students"]["invalid_student_mobile_format_rows"] == [12]
    assert report["students"]["invalid_father_mobile_format_rows"] == [13]
    assert "bad-secret-id" not in rendered
    assert "bad-secret-phone" not in rendered
    assert "bad-father-phone" not in rendered


def test_course_model_values_maps_raw_excel_data_to_model_metadata():
    item = {
        "course_code": "C1", "language": "انگلیسی", "title": "عنوان",
        "prerequisite_text": None, "sessions": 8, "price_irr": 0,
        "display_order": 1, "source_row_number": 1, "is_active": True,
        "raw_data": {"column_1": "بله"},
    }
    values = course_model_values(item, department_id=7)
    assert values["metadata_json"] == item["raw_data"]
    assert "raw_data" not in values
    assert values["department_id"] == 7


def test_import_functions_support_shared_outer_transaction():
    assert signature(import_courses).parameters["commit"].default is True
    assert signature(import_students).parameters["commit"].default is True


def test_student_source_identity_is_content_addressed_and_name_independent(tmp_path: Path):
    first = tmp_path / "students-a.xlsx"
    second = tmp_path / "renamed-copy.xlsx"
    first.write_bytes(b"synthetic workbook bytes")
    second.write_bytes(b"synthetic workbook bytes")
    assert _source_identity(first) == _source_identity(second)
    second.write_bytes(b"different workbook bytes")
    assert _source_identity(first) != _source_identity(second)


def test_department_slug_avoids_common_prefix_collisions():
    first = "دپارتمان-طولانی-مشترک-الف"
    second = "دپارتمان-طولانی-مشترک-ب"
    assert _department_slug(first) != _department_slug(second)
    assert len(_department_slug(first)) <= 140



def test_course_import_identity_guard_blocks_unrelated_rows():
    existing = SimpleNamespace(
        course_code="C01",
        title="Candokids",
    )
    source = {
        "course_code": "C01",
        "title": "Candokids",
        "department": "کودک",
    }
    assert course_identity_matches(existing, source, "کودک")
    assert not course_identity_matches(existing, source, "نوجوانان")
    changed_title = {**source, "title": "Unrelated course"}
    assert not course_identity_matches(existing, changed_title, "کودک")
