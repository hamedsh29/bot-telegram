from __future__ import annotations

from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CourseOffering, Department, ImportedStudent, ImportBatch

COURSE_FILE = "AcPYZ2Kt.xlsx"
STUDENT_FILE = "ssZxplkT.xlsx"


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value if value else None


def _integer(value: Any, default: int = 0) -> int:
    if value is None or str(value).strip() == "":
        return default
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def read_course_rows(path: str | Path) -> list[dict[str, Any]]:
    """Read the headerless 10-column course sheet; blank rows are ignored."""
    wb = load_workbook(path, data_only=True, read_only=True)
    ws = wb["Page1"]
    result: list[dict[str, Any]] = []
    for row_no, row in enumerate(ws.iter_rows(values_only=True), start=1):
        cells = list(row) + [None] * max(0, 10 - len(row))
        if not any(v is not None and str(v).strip() for v in cells[:10]):
            continue
        # Source mapping is based on the actual workbook layout, not guessed headers.
        result.append({
            "source_row_number": row_no,
            "active_source": _clean(cells[0]),
            "course_code": _clean(cells[2]),
            "price_irr": _integer(cells[3]),
            "sessions": _integer(cells[4]),
            "prerequisite_text": _clean(cells[5]),
            "title": _clean(cells[6]) or "بدون عنوان",
            "department": _clean(cells[7]) or "سایر",
            "language": _clean(cells[8]) or "انگلیسی",
            "display_order": _integer(cells[9]),
            "is_active": (_clean(cells[0]) or "").lower() in {"بله", "yes", "true", "1"},
            "raw_data": {f"column_{i+1}": _clean(cells[i]) for i in range(10) if cells[i] is not None},
        })
    wb.close()
    return result


def read_student_rows(path: str | Path) -> list[dict[str, Any]]:
    """Read the 36-column legacy student sheet; preserve every source cell."""
    wb = load_workbook(path, data_only=True, read_only=True)
    ws = wb["Page1"]
    result: list[dict[str, Any]] = []
    for row_no, row in enumerate(ws.iter_rows(values_only=True), start=1):
        cells = list(row) + [None] * max(0, 36 - len(row))
        if not any(v is not None and str(v).strip() for v in cells):
            continue
        # Source columns are one-based. Unknown/blank columns remain in raw_data.
        def c(n: int) -> str | None:
            return _clean(cells[n - 1])
        first_name, last_name = c(33), c(32)
        result.append({
            "source_row_number": row_no,
            "language": c(7),
            "address": c(9),
            "birth_place": c(21),
            "city": c(11),
            "province": c(12),
            "student_mobile": c(13),
            "father_mobile": c(14),
            "field_of_study": c(18),
            "education_level": c(19),
            "registration_source": c(22),
            "join_date": c(23),
            "last_login": c(24),
            "birth_date": c(25),
            "gender": c(26),
            "landline_phone": c(27),
            "guardian_mobile_alt": c(28),
            "father_name": c(29),
            "last_name": last_name,
            "first_name": first_name,
            "full_name": " ".join(x for x in (first_name, last_name) if x) or None,
            "national_code": c(34),
            "alternate_code": c(35),
            "raw_data": {f"column_{i+1}": _clean(v) for i, v in enumerate(cells) if v is not None},
        })
    wb.close()
    return result


def course_model_values(item: dict[str, Any], department_id: int) -> dict[str, Any]:
    """Translate parsed source fields to the actual SQLAlchemy model attributes."""
    values = {k: item[k] for k in (
        "course_code", "language", "title", "prerequisite_text", "sessions",
        "price_irr", "display_order", "source_row_number", "is_active",
    )}
    values["department_id"] = department_id
    values["title_normalized"] = " ".join(item["title"].lower().split())
    values["metadata_json"] = item["raw_data"]
    return values


async def import_courses(session: AsyncSession, path: str | Path, filename: str = COURSE_FILE) -> dict[str, int]:
    rows = read_course_rows(path)
    batch = ImportBatch(file_name=filename, import_type="courses", status="processing", rows_total=len(rows))
    session.add(batch)
    await session.flush()
    inserted = 0
    errors: list[dict[str, Any]] = []
    for item in rows:
        try:
            dept = await session.scalar(select(Department).where(Department.name == item["department"]))
            if dept is None:
                slug = "dept-" + item["department"].encode("utf-8").hex()[:32]
                dept = Department(name=item["department"], slug=slug)
                session.add(dept)
                await session.flush()
            existing = await session.scalar(select(CourseOffering).where(CourseOffering.source_row_number == item["source_row_number"]))
            values = course_model_values(item, dept.id)
            if existing:
                for key, value in values.items():
                    setattr(existing, key, value)
            else:
                session.add(CourseOffering(**values))
            inserted += 1
        except Exception as exc:  # row-level reporting; transaction remains inspectable
            errors.append({"row": item["source_row_number"], "error": str(exc)[:300]})
    batch.rows_success = inserted - len(errors)
    batch.rows_failed = len(errors)
    batch.status = "completed" if not errors else "completed_with_errors"
    batch.errors_json = errors
    await session.commit()
    return {"total": len(rows), "success": batch.rows_success, "failed": batch.rows_failed}


async def import_students(session: AsyncSession, path: str | Path, filename: str = STUDENT_FILE) -> dict[str, int]:
    rows = read_student_rows(path)
    batch = ImportBatch(file_name=filename, import_type="students", status="processing", rows_total=len(rows))
    session.add(batch)
    await session.flush()
    inserted = 0
    errors: list[dict[str, Any]] = []
    for item in rows:
        try:
            existing = await session.scalar(select(ImportedStudent).where(
                ImportedStudent.source_file == filename,
                ImportedStudent.source_sheet == "Page1",
                ImportedStudent.source_row_number == item["source_row_number"],
            ))
            values = {k: item.get(k) for k in (
                "full_name", "first_name", "last_name", "father_name", "national_code", "alternate_code",
                "student_mobile", "father_mobile", "landline_phone", "gender", "birth_date", "join_date",
                "last_login", "language", "address", "birth_place", "city", "province", "education_level", "field_of_study",
                "occupation", "registration_source", "raw_data",
            )}
            if existing:
                for key, value in values.items():
                    setattr(existing, key, value)
            else:
                session.add(ImportedStudent(source_file=filename, source_sheet="Page1", source_row_number=item["source_row_number"], **values))
            inserted += 1
        except Exception as exc:
            errors.append({"row": item["source_row_number"], "error": str(exc)[:300]})
    batch.rows_success = inserted - len(errors)
    batch.rows_failed = len(errors)
    batch.status = "completed" if not errors else "completed_with_errors"
    batch.errors_json = errors
    await session.commit()
    return {"total": len(rows), "success": batch.rows_success, "failed": batch.rows_failed}
