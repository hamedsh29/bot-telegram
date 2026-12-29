from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from app.services.excel_import import (
    import_courses,
    import_students,
    read_course_rows,
    read_student_rows,
    summarize_import,
)


async def apply_import(courses: Path, students: Path) -> None:
    # Database access is intentionally confined to the explicit --apply path.
    from app.db.session import SessionFactory, engine

    try:
        async with SessionFactory() as session:
            course_result = await import_courses(session, courses, commit=False)
            student_result = await import_students(session, students, commit=False)
            await session.commit()
        print(json.dumps({
            "mode": "apply",
            "course_import": course_result,
            "student_import": student_result,
        }, ensure_ascii=False, indent=2))
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Import CANDO source Excel workbooks safely")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dry-run", action="store_true", help="Preview only; never opens a database connection")
    mode.add_argument("--apply", action="store_true", help="Write rows to the configured database")
    parser.add_argument("--courses", required=True, type=Path, help="Path to the course workbook")
    parser.add_argument("--students", required=True, type=Path, help="Path to the student workbook")
    args = parser.parse_args()

    for label, path in (("courses", args.courses), ("students", args.students)):
        if not path.is_file():
            parser.error(f"{label} workbook does not exist: {path}")

    if args.dry_run:
        courses = read_course_rows(args.courses)
        students = read_student_rows(args.students)
        report = summarize_import(courses, students)
        report["mode"] = "dry-run"
        report["source_files"] = {
            "courses": args.courses.name,
            "students": args.students.name,
        }
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return

    asyncio.run(apply_import(args.courses, args.students))


if __name__ == "__main__":
    main()
