from __future__ import annotations

from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
from typing import Any

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CourseOffering, Department, ImportedStudent, ImportBatch


def _source_identity(path: str | Path) -> str:
    """Content-addressed identity: renaming the same workbook does not duplicate rows."""
    digest = sha256(Path(path).read_bytes()).hexdigest()
    return f"sha256:{digest}"


def _department_slug(name: str) -> str:
    """Stable slug that cannot collide merely because names share a long prefix."""
    digest = sha256(name.encode("utf-8")).hexdigest()[:32]
    return f"dept-{digest}"


def _clean(value: Any) -> str | None:
    if value is None:
        return None
    value = str(value).strip()
    return value if value else None


def _integer(value: Any, default: int = 0) -> int:
    if value is None or str(value).strip() == "":
        return default
    try:
        numeric = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Expected a whole-number Excel value") from exc
    if not numeric.is_integer():
        raise ValueError("Expected a whole-number Excel value")
    return int(numeric)


def read_course_rows(path: str | Path) -> list[dict[str, Any]]:
    """Read the headerless 10-column course sheet; blank rows are ignored."""
    wb = load_workbook(path, data_only=True, read_only=True)
    try:
        if "Page1" not in wb.sheetnames:
            raise ValueError("Workbook must contain a Page1 sheet")
        ws = wb["Page1"]
        result: list[dict[str, Any]] = []
        for row_no, row in enumerate(ws.iter_rows(values_only=True), start=1):
            cells = list(row) + [None] * max(0, 10 - len(row))
            if not any(v is not None and str(v).strip() for v in cells[:10]):
                continue
            result.append({
                "source_row_number": row_no,
                "active_source": _clean(cells[0]),
                "course_code": _clean(cells[2]),
                "price_irr": _integer(cells[3]),
                "sessions": _integer(cells[4]),
                "prerequisite_text": (
                    None if _clean(cells[5]) in {"-", "—", "–"} else _clean(cells[5])
                ),
                "title": _clean(cells[6]) or "بدون عنوان",
                "department": _clean(cells[7]) or "سایر",
                "language": _clean(cells[8]) or "انگلیسی",
                "display_order": _integer(cells[9]),
                "is_active": (_clean(cells[0]) or "").lower() in {"بله", "yes", "true", "1"},
                "raw_data": {f"column_{i+1}": _clean(cells[i]) for i in range(10) if cells[i] is not None},
            })
        return result
    finally:
        wb.close()


def read_student_rows(path: str | Path) -> list[dict[str, Any]]:
    """Read the 36-column legacy student sheet; preserve every source cell."""
    wb = load_workbook(path, data_only=True, read_only=True)
    try:
        if "Page1" not in wb.sheetnames:
            raise ValueError("Workbook must contain a Page1 sheet")
        ws = wb["Page1"]
        result: list[dict[str, Any]] = []
        for row_no, row in enumerate(ws.iter_rows(values_only=True), start=1):
            cells = list(row) + [None] * max(0, 36 - len(row))
            if not any(v is not None and str(v).strip() for v in cells):
                continue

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
        return result
    finally:
        wb.close()


def summarize_import(course_rows: list[dict[str, Any]], student_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Return a privacy-safe preview; never include names, IDs, or phone values."""
    codes = Counter(row["national_code"] for row in student_rows if row.get("national_code"))
    mobiles = Counter(row["student_mobile"] for row in student_rows if row.get("student_mobile"))
    duplicate_code_rows = [
        row["source_row_number"] for row in student_rows
        if row.get("national_code") and codes[row["national_code"]] > 1
    ]
    duplicate_mobile_rows = [
        row["source_row_number"] for row in student_rows
        if row.get("student_mobile") and mobiles[row["student_mobile"]] > 1
    ]
    return {
        "courses": {
            "rows": len(course_rows),
            "zero_price_rows": sum(row["price_irr"] == 0 for row in course_rows),
            "invalid_or_missing_title_rows": [
                row["source_row_number"] for row in course_rows
                if not row.get("title") or row["title"] == "بدون عنوان"
            ],
        },
        "students": {
            "rows": len(student_rows),
            "missing_name_rows": [row["source_row_number"] for row in student_rows if not row.get("full_name")],
            "missing_national_code_rows": [row["source_row_number"] for row in student_rows if not row.get("national_code")],
            "missing_student_mobile_rows": [row["source_row_number"] for row in student_rows if not row.get("student_mobile")],
            "missing_father_mobile_rows": [row["source_row_number"] for row in student_rows if not row.get("father_mobile")],
            "missing_birth_date_rows": [row["source_row_number"] for row in student_rows if not row.get("birth_date")],
            "invalid_national_code_format_rows": [
                row["source_row_number"] for row in student_rows
                if row.get("national_code") and not re.fullmatch(r"\d{10}", row["national_code"])
            ],
            "invalid_student_mobile_format_rows": [
                row["source_row_number"] for row in student_rows
                if row.get("student_mobile") and not re.fullmatch(r"09\d{9}", row["student_mobile"])
            ],
            "invalid_father_mobile_format_rows": [
                row["source_row_number"] for row in student_rows
                if row.get("father_mobile") and not re.fullmatch(r"09\d{9}", row["father_mobile"])
            ],
            "duplicate_national_code_rows": duplicate_code_rows,
            "duplicate_student_mobile_rows": duplicate_mobile_rows,
        },
        "policy": {
            "duplicate_national_codes": "flag_for_manual_review; do_not_merge_or_delete",
            "duplicate_mobile_numbers": "warning_only; do_not_merge_or_delete",
            "source_rows": "preserve_all_nonempty_rows",
        },
    }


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


def course_identity_matches(
    existing: CourseOffering, item: dict[str, Any], existing_department_name: str | None
) -> bool:
    """Only update a row when its stable business identity matches the source row."""
    return (
        existing.course_code == item["course_code"]
        and existing.title == item["title"]
        and existing_department_name == item["department"]
    )


async def import_courses(
    session: AsyncSession, path: str | Path, filename: str | None = None, *, commit: bool = True
) -> dict[str, int]:
    source_name = filename or Path(path).name
    rows = read_course_rows(path)

    # Fail closed before creating a batch or writing anything: source_row_number
    # alone is not a safe identity across different workbooks.
    for item in rows:
        result = await session.execute(
            select(CourseOffering, Department.name)
            .outerjoin(Department, CourseOffering.department_id == Department.id)
            .where(CourseOffering.source_row_number == item["source_row_number"])
        )
        match = result.first()
        if match is not None:
            existing, existing_department_name = match
            if not course_identity_matches(existing, item, existing_department_name):
                raise ValueError(
                    "Course source identity mismatch at row "
                    f"{item['source_row_number']}; refusing to overwrite an existing course."
                )

    batch = ImportBatch(file_name=source_name, import_type="courses", status="processing", rows_total=len(rows))
    session.add(batch)
    await session.flush()
    succeeded = 0
    errors: list[dict[str, Any]] = []
    for item in rows:
        try:
            async with session.begin_nested():
                dept = await session.scalar(select(Department).where(Department.name == item["department"]))
                if dept is None:
                    dept = Department(name=item["department"], slug=_department_slug(item["department"]))
                    session.add(dept)
                    await session.flush()
                existing = await session.scalar(
                    select(CourseOffering).where(CourseOffering.source_row_number == item["source_row_number"])
                )
                values = course_model_values(item, dept.id)
                if existing:
                    for key, value in values.items():
                        setattr(existing, key, value)
                else:
                    session.add(CourseOffering(**values))
                await session.flush()
            succeeded += 1
        except Exception as exc:
            errors.append({"row": item["source_row_number"], "error_type": type(exc).__name__})
    batch.rows_success = succeeded
    batch.rows_failed = len(errors)
    batch.status = "completed" if not errors else "completed_with_errors"
    batch.errors_json = errors
    if commit:
        await session.commit()
    return {"total": len(rows), "success": succeeded, "failed": len(errors)}


async def import_students(
    session: AsyncSession, path: str | Path, filename: str | None = None, *, commit: bool = True
) -> dict[str, int]:
    display_name = filename or Path(path).name
    source_name = _source_identity(path)
    rows = read_student_rows(path)
    batch = ImportBatch(file_name=display_name, import_type="students", status="processing", rows_total=len(rows))
    session.add(batch)
    await session.flush()
    succeeded = 0
    errors: list[dict[str, Any]] = []
    for item in rows:
        try:
            async with session.begin_nested():
                existing = await session.scalar(select(ImportedStudent).where(
                    ImportedStudent.source_file == source_name,
                    ImportedStudent.source_sheet == "Page1",
                    ImportedStudent.source_row_number == item["source_row_number"],
                ))
                values = {k: item.get(k) for k in (
                    "full_name", "first_name", "last_name", "father_name", "national_code", "alternate_code",
                    "student_mobile", "father_mobile", "landline_phone", "gender", "birth_date", "join_date",
                    "last_login", "language", "address", "birth_place", "city", "province", "education_level",
                    "field_of_study", "occupation", "registration_source", "raw_data",
                )}
                if existing:
                    for key, value in values.items():
                        setattr(existing, key, value)
                else:
                    session.add(ImportedStudent(
                        source_file=source_name, source_sheet="Page1",
                        source_row_number=item["source_row_number"], **values
                    ))
                await session.flush()
            succeeded += 1
        except Exception as exc:
            errors.append({"row": item["source_row_number"], "error_type": type(exc).__name__})
    batch.rows_success = succeeded
    batch.rows_failed = len(errors)
    batch.status = "completed" if not errors else "completed_with_errors"
    batch.errors_json = errors
    if commit:
        await session.commit()
    return {"total": len(rows), "success": succeeded, "failed": len(errors)}
