from __future__ import annotations

from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, CourseOffering, TeacherCourseAssignment, TeacherWeeklyReport, User
from app.services.notification_outbox import stage_notification


async def set_teacher_access(session: AsyncSession, telegram_id: int, enabled: bool, actor_user_id: int) -> User:
    actor = await session.get(User, actor_user_id)
    if actor is None or actor.status != "active" or not actor.is_admin:
        raise PermissionError("فقط مدیر می‌تواند دسترسی مدرس را تغییر دهد.")
    user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
    if user is None:
        raise LookupError("ابتدا کاربر باید یک‌بار بات را با /start فعال کند.")
    user.is_teacher = enabled
    session.add(AuditLog(actor_user_id=actor_user_id, action="teacher_access_updated",
                         entity_type="user", entity_id=str(user.id),
                         details_json={"telegram_id": telegram_id, "is_teacher": enabled}))
    await session.commit()
    return user


async def list_teacher_courses(session: AsyncSession, teacher_user_id: int):
    statement = (
        select(CourseOffering)
        .join(TeacherCourseAssignment, TeacherCourseAssignment.course_offering_id == CourseOffering.id)
        .where(
            TeacherCourseAssignment.teacher_user_id == teacher_user_id,
            CourseOffering.is_active.is_(True),
        )
        .order_by(CourseOffering.title, CourseOffering.id)
    )
    return list((await session.scalars(statement)).all())


async def assign_teacher_course(
    session: AsyncSession, *, teacher_telegram_id: int, course_id: int, actor_user_id: int
) -> TeacherCourseAssignment:
    actor = await session.get(User, actor_user_id)
    if actor is None or actor.status != "active" or not actor.is_admin:
        raise PermissionError("فقط مدیر می‌تواند دوره را به مدرس اختصاص دهد.")
    teacher = await session.scalar(select(User).where(User.telegram_id == teacher_telegram_id))
    if teacher is None or teacher.status != "active" or not teacher.is_teacher:
        raise LookupError("حساب مدرس فعال با این شناسه تلگرام پیدا نشد.")
    course = await session.get(CourseOffering, course_id)
    if course is None or not course.is_active:
        raise LookupError("دوره فعال با این شناسه پیدا نشد.")
    assignment = await session.scalar(select(TeacherCourseAssignment).where(
        TeacherCourseAssignment.teacher_user_id == teacher.id,
        TeacherCourseAssignment.course_offering_id == course.id,
    ))
    if assignment is not None:
        return assignment
    assignment = TeacherCourseAssignment(
        teacher_user_id=teacher.id,
        course_offering_id=course.id,
        assigned_by_user_id=actor_user_id,
    )
    session.add(assignment)
    session.add(AuditLog(
        actor_user_id=actor_user_id,
        action="teacher_course_assigned",
        entity_type="teacher_course_assignment",
        details_json={"teacher_user_id": teacher.id, "course_offering_id": course.id},
    ))
    await session.commit()
    return assignment


async def unassign_teacher_course(
    session: AsyncSession, *, teacher_telegram_id: int, course_id: int, actor_user_id: int
) -> bool:
    actor = await session.get(User, actor_user_id)
    if actor is None or actor.status != "active" or not actor.is_admin:
        raise PermissionError("فقط مدیر می‌تواند تخصیص دوره را لغو کند.")
    teacher = await session.scalar(select(User).where(User.telegram_id == teacher_telegram_id))
    if teacher is None:
        raise LookupError("حساب مدرس پیدا نشد.")
    assignment = await session.scalar(select(TeacherCourseAssignment).where(
        TeacherCourseAssignment.teacher_user_id == teacher.id,
        TeacherCourseAssignment.course_offering_id == course_id,
    ))
    if assignment is None:
        return False
    await session.delete(assignment)
    session.add(AuditLog(
        actor_user_id=actor_user_id,
        action="teacher_course_unassigned",
        entity_type="teacher_course_assignment",
        details_json={"teacher_user_id": teacher.id, "course_offering_id": course_id},
    ))
    await session.commit()
    return True


async def submit_weekly_report(
    session: AsyncSession, *, teacher_user_id: int, course_id: int, week_start: date,
    sessions_held: int, present_count: int, absent_count: int, topics: str, issues: str = "",
) -> TeacherWeeklyReport:
    teacher = await session.get(User, teacher_user_id)
    if teacher is None or teacher.status != "active" or not teacher.is_teacher:
        raise PermissionError("ثبت گزارش هفتگی فقط برای حساب‌های دارای دسترسی مدرس مجاز است.")
    course = await session.get(CourseOffering, course_id)
    if course is None:
        raise LookupError("دوره موردنظر پیدا نشد.")
    assignment = await session.scalar(select(TeacherCourseAssignment.id).where(
        TeacherCourseAssignment.teacher_user_id == teacher_user_id,
        TeacherCourseAssignment.course_offering_id == course_id,
    ))
    if assignment is None:
        raise PermissionError("این دوره به حساب مدرس اختصاص داده نشده است؛ با مدیر کندو هماهنگ کنید.")
    if sessions_held < 0 or present_count < 0 or absent_count < 0:
        raise ValueError("تعداد جلسات و حضور و غیاب نمی‌تواند منفی باشد.")
    if present_count + absent_count < 0:
        raise ValueError("مقادیر حضور و غیاب نامعتبر است.")
    if not topics.strip():
        raise ValueError("شرح مباحث تدریس‌شده الزامی است.")
    report = await session.scalar(select(TeacherWeeklyReport).where(
        TeacherWeeklyReport.teacher_user_id == teacher_user_id,
        TeacherWeeklyReport.course_offering_id == course_id,
        TeacherWeeklyReport.week_start == week_start,
    ))
    if report is None:
        report = TeacherWeeklyReport(teacher_user_id=teacher_user_id,
            course_offering_id=course_id, week_start=week_start)
        session.add(report)
    report.sessions_held = sessions_held
    report.present_count = present_count
    report.absent_count = absent_count
    report.topics = topics.strip()
    report.issues = issues.strip() or None
    await session.flush()
    session.add(AuditLog(actor_user_id=teacher_user_id, action="teacher_weekly_report_submitted",
        entity_type="teacher_weekly_report", details_json={"course_id": course_id,
        "week_start": week_start.isoformat()}))
    admins = (await session.scalars(select(User).where(
        User.is_admin.is_(True), User.telegram_id.is_not(None)
    ))).all()
    teacher_name = teacher.first_name or teacher.username or f"مدرس #{teacher.id}"
    for admin in admins:
        stage_notification(
            session,
            dedupe_key=f"teacher-report:{report.id}:{admin.id}",
            recipient_telegram_id=admin.telegram_id,
            message_text=(
                f"گزارش هفتگی مدرس ثبت شد.\nمدرس: {teacher_name}\n"
                f"دوره: {course.title}\nهفتهٔ آغازشده از: {week_start.isoformat()}"
            ),
        )
    await session.commit()
    await session.refresh(report)
    return report


async def list_weekly_reports(session: AsyncSession, limit: int = 30):
    stmt = (select(TeacherWeeklyReport, User.telegram_id, CourseOffering.title)
            .join(User, User.id == TeacherWeeklyReport.teacher_user_id)
            .join(CourseOffering, CourseOffering.id == TeacherWeeklyReport.course_offering_id)
            .order_by(TeacherWeeklyReport.week_start.desc(), TeacherWeeklyReport.created_at.desc())
            .limit(max(1, min(limit, 100))))
    return (await session.execute(stmt)).all()
