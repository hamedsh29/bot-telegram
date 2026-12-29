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
    """Idempotently load the approved, non-personal course catalog snapshot."""
    if not SEED_FILE.exists():
        raise FileNotFoundError(f"Course catalog seed file is missing: {SEED_FILE}")
    rows = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    inserted = updated = 0
    for item in rows:
        department_name = (item.get("department") or "سایر").strip()
        department = await session.scalar(
            select(Department).where(Department.name == department_name)
        )
        if department is None:
            slug = "dept-" + department_name.encode("utf-8").hex()[:32]
            department = Department(name=department_name, slug=slug)
            session.add(department)
            await session.flush()

        source_row = int(item["source_row_number"])
        offering = await session.scalar(
            select(CourseOffering).where(
                CourseOffering.source_row_number == source_row
            )
        )
        values = {
            "course_code": item.get("course_code"),
            "language": item.get("language") or "انگلیسی",
            "department_id": department.id,
            "title": item.get("title") or "بدون عنوان",
            "title_normalized": " ".join((item.get("title") or "").lower().split()),
            "prerequisite_text": item.get("prerequisite_text"),
            "sessions": int(item.get("sessions") or 0),
            "price_irr": int(item.get("price_irr") or 0),
            "display_order": int(item.get("display_order") or 0),
            "is_active": bool(item.get("is_active", False)),
            "metadata_json": item.get("raw_data") or {},
        }
        if offering is None:
            session.add(CourseOffering(source_row_number=source_row, **values))
            inserted += 1
        else:
            for key, value in values.items():
                setattr(offering, key, value)
            updated += 1

    await session.commit()
    result = {"total": len(rows), "inserted": inserted, "updated": updated}
    logger.info("Course catalog seed synchronized: %s", result)
    return result
