from datetime import datetime, timezone

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AbsenceFollowUp, Attendance, AuditLog, CourseOffering, Enrollment, StudentProfile, TeacherCourseAssignment, User
from app.services.notification_outbox import stage_notification


ACTIVE_ENROLLMENT_STATUSES = {"confirmed", "completed"}


def build_course_attendance_query(course_offering_id: int):
    if course_offering_id < 1:
        raise ValueError("course_offering_id must be positive")
    return (
        select(
            Enrollment.id.label("enrollment_id"),
            StudentProfile.full_name,
            StudentProfile.mobile,
            Enrollment.status.label("enrollment_status"),
            func.count(Attendance.id).label("recorded_sessions"),
            func.coalesce(func.sum(case((Attendance.attended.is_(True), 1), else_=0)), 0).label("present_count"),
            func.coalesce(func.sum(case((Attendance.attended.is_(False), 1), else_=0)), 0).label("absent_count"),
        )
        .join(StudentProfile, StudentProfile.id == Enrollment.student_id)
        .outerjoin(Attendance, Attendance.enrollment_id == Enrollment.id)
        .where(
            Enrollment.course_offering_id == course_offering_id,
            Enrollment.status.in_(ACTIVE_ENROLLMENT_STATUSES),
        )
        .group_by(Enrollment.id, StudentProfile.full_name, StudentProfile.mobile, Enrollment.status)
        .order_by(StudentProfile.full_name, Enrollment.id)
    )


async def mark_attendance(
    session: AsyncSession,
    enrollment_id: int,
    session_number: int,
    attended: bool,
    actor_user_id: int,
) -> tuple[Attendance, bool | None]:
    if enrollment_id < 1:
        raise ValueError("enrollment_id must be positive")
    if session_number < 1:
        raise ValueError("session number must be positive")
    if not isinstance(attended, bool):
        raise ValueError("attended must be a boolean")

    actor = await session.get(User, actor_user_id)
    if actor is None:
        raise PermissionError("حساب ثبت‌کننده حضور و غیاب معتبر نیست.")
    enrollment = await session.scalar(
        select(Enrollment).where(Enrollment.id == enrollment_id).with_for_update()
    )
    if enrollment is None:
        raise LookupError("Enrollment not found")
    if enrollment.status not in ACTIVE_ENROLLMENT_STATUSES:
        raise ValueError("attendance can only be recorded for confirmed or completed enrollments")

    course = await session.scalar(
        select(CourseOffering).where(CourseOffering.id == enrollment.course_offering_id)
    )
    if course is None:
        raise LookupError("Course offering not found")
    if course.sessions and session_number > course.sessions:
        raise ValueError(f"session number cannot exceed course sessions ({course.sessions})")
    if not actor.is_admin:
        if not actor.is_teacher:
            raise PermissionError("ثبت حضور و غیاب فقط برای مدیر یا مدرس مجاز است.")
        assignment = await session.scalar(select(TeacherCourseAssignment.id).where(
            TeacherCourseAssignment.teacher_user_id == actor_user_id,
            TeacherCourseAssignment.course_offering_id == course.id,
        ))
        if assignment is None:
            raise PermissionError("این دوره به حساب مدرس اختصاص داده نشده است.")

    record = await session.scalar(
        select(Attendance)
        .where(
            Attendance.enrollment_id == enrollment_id,
            Attendance.session_number == session_number,
        )
        .with_for_update()
    )
    previous = record.attended if record is not None else None
    if record is None:
        record = Attendance(
            enrollment_id=enrollment_id,
            session_number=session_number,
            attended=attended,
            marked_by_user_id=actor_user_id,
        )
        session.add(record)
        action = "attendance_marked"
    else:
        record.attended = attended
        record.marked_by_user_id = actor_user_id
        action = "attendance_updated"

    await session.flush()
    if not attended:
        followup = await session.scalar(select(AbsenceFollowUp).where(AbsenceFollowUp.attendance_id == record.id))
        should_notify_absence = False
        cycle_marker = "initial"
        if followup is None:
            followup = AbsenceFollowUp(attendance_id=record.id, status="pending")
            session.add(followup)
            await session.flush()
            should_notify_absence = True
        elif followup.status == "contacted":
            cycle_marker = followup.contacted_at.isoformat() if followup.contacted_at else "reopened"
            followup.status = "pending"
            followup.contact_note = None
            followup.contacted_by_user_id = None
            followup.contacted_at = None
            should_notify_absence = True
        if should_notify_absence:
            student = await session.get(StudentProfile, enrollment.student_id)
            recipient = None
            if student is not None and student.user_id is not None:
                recipient = await session.scalar(select(User.telegram_id).where(User.id == student.user_id))
            if recipient:
                stage_notification(
                    session,
                    dedupe_key=f"absence:{followup.id}:{cycle_marker}",
                    recipient_telegram_id=recipient,
                    message_text=(
                        f"غیبت شما در جلسهٔ {str(session_number).translate(str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹'))} "
                        f"دورهٔ «{course.title}» ثبت شد. در صورت نیاز، همکاران کندو برای پیگیری با شما تماس می‌گیرند."
                    ),
                )
    else:
        followup = await session.scalar(select(AbsenceFollowUp).where(AbsenceFollowUp.attendance_id == record.id))
        if followup is not None and followup.status == "pending":
            followup.status = "resolved"
            followup.contact_note = "وضعیت حضور اصلاح شد؛ پیگیری بسته شد."

    session.add(AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        entity_type="attendance",
        entity_id=f"{enrollment_id}:{session_number}",
        details_json={
            "enrollment_id": enrollment_id,
            "session_number": session_number,
            "previous_attended": previous,
            "attended": attended,
        },
    ))
    await session.commit()
    return record, previous


async def get_course_attendance_report(session: AsyncSession, course_offering_id: int):
    if course_offering_id < 1:
        raise ValueError("course_offering_id must be positive")
    course = await session.scalar(
        select(CourseOffering).where(CourseOffering.id == course_offering_id)
    )
    if course is None:
        raise LookupError("Course offering not found")
    rows = (await session.execute(build_course_attendance_query(course_offering_id))).all()
    details = [
        {
            "enrollment_id": row.enrollment_id,
            "full_name": row.full_name,
            "mobile": row.mobile,
            "enrollment_status": row.enrollment_status,
            "recorded_sessions": int(row.recorded_sessions or 0),
            "present_count": int(row.present_count or 0),
            "absent_count": int(row.absent_count or 0),
        }
        for row in rows
    ]
    return {
        "course_id": course.id,
        "course_title": course.title,
        "course_sessions": course.sessions,
        "enrollment_count": len(details),
        "recorded_sessions": sum(item["recorded_sessions"] for item in details),
        "present_count": sum(item["present_count"] for item in details),
        "absent_count": sum(item["absent_count"] for item in details),
        "students": details,
    }


async def list_pending_absence_followups(session, limit: int = 50):
    stmt = (select(AbsenceFollowUp, Attendance.session_number, Enrollment.id,
                   StudentProfile.full_name, StudentProfile.mobile, CourseOffering.title, User.telegram_id)
            .join(Attendance, Attendance.id == AbsenceFollowUp.attendance_id)
            .join(Enrollment, Enrollment.id == Attendance.enrollment_id)
            .join(StudentProfile, StudentProfile.id == Enrollment.student_id)
            .join(CourseOffering, CourseOffering.id == Enrollment.course_offering_id)
            .outerjoin(User, User.id == StudentProfile.user_id)
            .where(AbsenceFollowUp.status == "pending")
            .order_by(AbsenceFollowUp.created_at.asc()).limit(max(1, min(limit, 100))))
    return (await session.execute(stmt)).all()


async def mark_absence_contacted(session, followup_id: int, actor_user_id: int, note: str):
    if followup_id < 1:
        raise ValueError("شناسه پیگیری نامعتبر است.")
    if not note.strip():
        raise ValueError("شرح تماس یا نتیجه پیگیری الزامی است.")
    actor = await session.get(User, actor_user_id)
    if actor is None or not (actor.is_admin or actor.is_support):
        raise PermissionError("ثبت نتیجه پیگیری فقط برای مدیر یا پشتیبان مجاز است.")
    case = await session.get(AbsenceFollowUp, followup_id)
    if case is None:
        raise LookupError("پرونده پیگیری پیدا نشد.")
    if case.status != "pending":
        raise ValueError("این پرونده قبلاً پیگیری شده است.")
    case.status = "contacted"
    case.contact_note = note.strip()
    case.contacted_by_user_id = actor_user_id
    case.contacted_at = datetime.now(timezone.utc)
    session.add(AuditLog(actor_user_id=actor_user_id, action="absence_followup_contacted",
        entity_type="absence_followup", entity_id=str(case.id),
        details_json={"attendance_id": case.attendance_id, "note": note.strip()}))
    await session.commit()
    return case
