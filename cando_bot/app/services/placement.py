"""Placement-test request and examiner decision workflows."""
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, PlacementTest, StudentProfile, User
from app.services.notification_outbox import stage_notification


async def request_placement_test(session: AsyncSession, student_id: int) -> PlacementTest:
    profile = await session.scalar(select(StudentProfile).where(StudentProfile.id == student_id))
    if profile is None:
        raise LookupError("Student profile not found")
    active = await session.scalar(select(PlacementTest.id).where(
        PlacementTest.student_id == student_id,
        PlacementTest.status.in_(["requested", "scheduled", "in_progress"]),
    ))
    if active:
        raise ValueError("An active placement-test request already exists")
    item = PlacementTest(student_id=student_id, status="requested")
    session.add(item)
    await session.commit()
    return item


async def list_placement_requests(session: AsyncSession, page: int = 1, page_size: int = 10):
    if page < 1 or not 1 <= page_size <= 50:
        raise ValueError("Invalid pagination")
    statement = (
        select(PlacementTest, StudentProfile.full_name, StudentProfile.mobile, User.telegram_id)
        .join(StudentProfile, PlacementTest.student_id == StudentProfile.id)
        .join(User, StudentProfile.user_id == User.id)
        .where(PlacementTest.status.in_(["requested", "scheduled", "in_progress"]))
        .order_by(PlacementTest.created_at.asc(), PlacementTest.id.asc())
        .limit(page_size).offset((page - 1) * page_size)
    )
    rows = (await session.execute(statement)).all()
    total = await session.scalar(select(func.count(PlacementTest.id)).where(
        PlacementTest.status.in_(["requested", "scheduled", "in_progress"])
    ))
    return rows, int(total or 0)


async def decide_placement_test(
    session: AsyncSession, test_id: int, *, status: str, actor_user_id: int,
    score=None, recommended_level: str | None = None, notes: str | None = None,
) -> PlacementTest:
    if status not in {"scheduled", "in_progress", "completed", "cancelled"}:
        raise ValueError("Unsupported placement-test status")
    actor = await session.get(User, actor_user_id)
    if actor is None or not actor.is_admin:
        raise PermissionError("تغییر نتیجه یا وضعیت تعیین سطح فقط برای مدیر مجاز است.")
    item = await session.scalar(select(PlacementTest).where(
        PlacementTest.id == test_id
    ).with_for_update())
    if item is None:
        raise LookupError("Placement-test request not found")
    if item.status in {"completed", "cancelled"}:
        raise ValueError("Placement-test request is already closed")
    if status == "completed" and (score is None or not recommended_level):
        raise ValueError("A completed test requires score and recommended level")
    if score is not None and not 0 <= float(score) <= 100:
        raise ValueError("score must be between 0 and 100")
    if recommended_level is not None and len(recommended_level.strip()) > 100:
        raise ValueError("recommended_level must be at most 100 characters")
    if notes is not None and len(notes.strip()) > 2000:
        raise ValueError("notes must be at most 2000 characters")
    old_status = item.status
    item.status = status
    item.score = score
    item.recommended_level = recommended_level
    item.examiner_user_id = actor_user_id
    item.notes = notes
    session.add(AuditLog(
        actor_user_id=actor_user_id, action="placement_test_updated",
        entity_type="placement_test", entity_id=str(item.id),
        details_json={"previous_status": old_status, "new_status": status,
                      "score": float(score) if score is not None else None,
                      "recommended_level": recommended_level},
    ))
    telegram_id = await session.scalar(
        select(User.telegram_id).join(StudentProfile, StudentProfile.user_id == User.id)
        .where(StudentProfile.id == item.student_id)
    )
    if telegram_id:
        if status == "completed":
            notice = (f"آزمون تعیین سطح شما بررسی شد.\nنمره: {score} از ۱۰۰\n"
                      f"سطح پیشنهادی: {recommended_level}\n"
                      "برای مشاهده و انتخاب دوره‌های متناسب، وارد منوی «🎓 دوره‌های پیشنهادی من» شوید.")
        else:
            labels = {"scheduled": "زمان‌بندی شد", "in_progress": "در حال برگزاری است",
                      "cancelled": "لغو شد"}
            notice = f"وضعیت درخواست تعیین سطح شماره {item.id}: {labels.get(status, status)}"
        stage_notification(
            session, dedupe_key=f"placement:{item.id}:{status}:{score}:{recommended_level or ''}",
            recipient_telegram_id=int(telegram_id), message_text=notice,
        )
    await session.commit()
    return item
