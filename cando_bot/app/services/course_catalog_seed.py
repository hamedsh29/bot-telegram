from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import CourseOffering, Department

logger = logging.getLogger(__name__)
SEED_FILE = Path(__file__).resolve().parents[2] / "data" / "course_offerings_seed.json"


async def seed_course_offerings(session: AsyncSession) -> dict[str, int]:
    """Idempotently synchronize the approved, non-personal course catalog snapshot."""
    if not SEED_FILE.exists():
        raise FileNotFoundError(f"Course catalog seed file is missing: {SEED_FILE}")
    rows = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    inserted = updated = 0
    for row in rows:
        (source_row, code, price, sessions, prerequisite, title,
         department_name, language, display_order, is_active) = row
        department_name = (department_name or "سایر").strip()
        department = await session.scalar(
            select(Department).where(Department.name == department_name)
        )
        if department is None:
            slug = "dept-" + department_name.encode("utf-8").hex()[:32]
            department = Department(name=department_name, slug=slug)
            session.add(department)
            await session.flush()

        offering = await session.scalar(
            select(CourseOffering).where(CourseOffering.source_row_number == int(source_row))
        )
        values = {
            "course_code": code,
            "price_irr": int(price or 0),
            "sessions": int(sessions or 0),
            "prerequisite_text": None if prerequisite in (None, "-") else str(prerequisite),
            "title": title or "بدون عنوان",
            "department_id": department.id,
            "language": language or "انگلیسی",
            "display_order": int(display_order or 0),
            "is_active": bool(is_active),
            "title_normalized": " ".join((title or "").lower().split()),
            "metadata_json": {"source_file": "course_offerings_seed.json", "source_row_number": int(source_row)},
        }
        if offering is None:
            session.add(CourseOffering(source_row_number=int(source_row), **values))
            inserted += 1
        else:
            for key, value in values.items():
                setattr(offering, key, value)
            updated += 1

    await session.commit()
    result = {"total": len(rows), "inserted": inserted, "updated": updated}
    logger.info("Course catalog seed synchronized: %s", result)
    return result
