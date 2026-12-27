from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import StudentProfile, User


def build_student_search_query(query: str, page: int = 1, page_size: int = 10):
    term = query.strip()
    if not term:
        raise ValueError("search query must not be empty")
    if len(term) > 80:
        raise ValueError("search query must be at most 80 characters")
    if page < 1 or page_size < 1 or page_size > 50:
        raise ValueError("page must be >= 1 and page_size must be between 1 and 50")

    # Escape SQL LIKE wildcards so user input is treated as literal search text.
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{escaped}%"
    return (
        select(StudentProfile, User.telegram_id)
        .join(User, StudentProfile.user_id == User.id)
        .where(or_(
            StudentProfile.full_name.ilike(pattern, escape="\\"),
            StudentProfile.mobile.ilike(pattern, escape="\\"),
            StudentProfile.national_code.ilike(pattern, escape="\\"),
        ))
        .order_by(StudentProfile.full_name.asc(), StudentProfile.id.asc())
        .limit(page_size)
        .offset((page - 1) * page_size)
    )


async def search_students(
    session: AsyncSession, query: str, page: int = 1, page_size: int = 10
):
    statement = build_student_search_query(query, page, page_size)
    rows = (await session.execute(statement)).all()
    term = query.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    pattern = f"%{term}%"
    total = await session.scalar(
        select(func.count(StudentProfile.id))
        .join(User, StudentProfile.user_id == User.id)
        .where(or_(
            StudentProfile.full_name.ilike(pattern, escape="\\"),
            StudentProfile.mobile.ilike(pattern, escape="\\"),
            StudentProfile.national_code.ilike(pattern, escape="\\"),
        ))
    )
    return rows, int(total or 0)
