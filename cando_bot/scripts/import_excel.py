from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from app.db.session import SessionFactory, engine
from app.services.excel_import import import_courses, import_students


async def main() -> None:
    parser = argparse.ArgumentParser(description="Import CANDO source Excel workbooks")
    parser.add_argument("--courses", required=True, help="Path to AcPYZ2Kt.xlsx")
    parser.add_argument("--students", required=True, help="Path to ssZxplkT.xlsx")
    args = parser.parse_args()
    async with SessionFactory() as session:
        course_result = await import_courses(session, Path(args.courses))
        student_result = await import_students(session, Path(args.students))
    print("Course import:", course_result)
    print("Student import:", student_result)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
