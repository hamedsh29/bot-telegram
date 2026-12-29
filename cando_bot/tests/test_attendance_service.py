import asyncio
from types import SimpleNamespace
import pytest
from app.db.models import Attendance, AuditLog, CourseOffering, Enrollment
from app.services.attendance import mark_attendance, build_course_attendance_query


class FakeSession:
    def __init__(self, enrollment=None, attendance=None, course=None, student=None, recipient=None, actor=None, teacher_assignment=None):
        self.enrollment = enrollment
        self.attendance = attendance
        self.course = course
        self.student = student
        self.recipient = recipient
        self.actor = actor or SimpleNamespace(id=2, is_admin=True, is_teacher=False)
        self.teacher_assignment = teacher_assignment
        self.added = []
        self.committed = False
        self._scalar_calls = 0

    async def scalar(self, statement):
        if "teacher_course_assignments" in str(statement):
            return self.teacher_assignment
        self._scalar_calls += 1
        values = (self.enrollment, self.course, self.attendance, None, self.recipient)
        return values[self._scalar_calls - 1] if self._scalar_calls <= len(values) else None

    def add(self, item):
        self.added.append(item)

    async def flush(self):
        return None

    async def get(self, model, key):
        from app.db.models import StudentProfile, User
        if model is StudentProfile:
            return self.student
        if model is User:
            return self.actor
        return None

    async def commit(self):
        self.committed = True


def _fixtures(status="confirmed", sessions=12, attendance=None):
    enrollment = SimpleNamespace(id=9, student_id=7, course_offering_id=4, status=status)
    course = SimpleNamespace(id=4, title="Starter", sessions=sessions)
    return enrollment, course, attendance


def test_first_attendance_mark_creates_one_audited_record():
    enrollment, course, existing = _fixtures()
    session = FakeSession(enrollment, existing, course)
    record, previous = asyncio.run(mark_attendance(session, 9, 3, True, 2))
    assert previous is None
    assert isinstance(record, Attendance)
    assert record.enrollment_id == 9
    assert record.session_number == 3
    assert record.attended is True
    assert any(isinstance(item, AuditLog) and item.action == "attendance_marked" for item in session.added)
    assert session.committed is True


def test_re_marking_session_updates_existing_record_without_duplicate():
    enrollment, course, existing = _fixtures(attendance=SimpleNamespace(
        id=11, enrollment_id=9, session_number=3, attended=False, marked_by_user_id=None
    ))
    session = FakeSession(enrollment, existing, course)
    record, previous = asyncio.run(mark_attendance(session, 9, 3, True, 2))
    assert record is existing
    assert previous is False
    assert record.attended is True
    assert record.marked_by_user_id == 2
    assert not any(isinstance(item, Attendance) for item in session.added)
    assert any(isinstance(item, AuditLog) and item.action == "attendance_updated" for item in session.added)


@pytest.mark.parametrize("status", ["pending", "cancelled"])
def test_attendance_rejects_non_active_enrollment(status):
    enrollment, course, existing = _fixtures(status=status)
    session = FakeSession(enrollment, existing, course)
    with pytest.raises(ValueError, match="confirmed or completed"):
        asyncio.run(mark_attendance(session, 9, 1, True, 2))
    assert session.committed is False


@pytest.mark.parametrize("session_number", [0, -1, 13])
def test_attendance_rejects_invalid_session_number(session_number):
    enrollment, course, existing = _fixtures(sessions=12)
    session = FakeSession(enrollment, existing, course)
    with pytest.raises(ValueError, match="session number"):
        asyncio.run(mark_attendance(session, 9, session_number, True, 2))
    assert session.committed is False


def test_attendance_report_query_groups_by_enrollment_and_counts_statuses():
    statement = build_course_attendance_query(4)
    compiled = str(statement.compile(compile_kwargs={"literal_binds": True}))
    assert "attendance" in compiled
    assert "enrollments" in compiled
    assert "student_profiles" in compiled
    assert "enrollments.course_offering_id = 4" in compiled


def test_attendance_rejects_unknown_enrollment():
    session = FakeSession(None, None, None)
    with pytest.raises(LookupError, match="Enrollment not found"):
        asyncio.run(mark_attendance(session, 404, 1, True, 2))
    assert session.committed is False


def test_attendance_query_rejects_invalid_course_id():
    with pytest.raises(ValueError, match="positive"):
        build_course_attendance_query(0)


def test_absence_mark_creates_followup_case():
    from app.db.models import AbsenceFollowUp
    enrollment, course, existing = _fixtures()
    session = FakeSession(enrollment, existing, course)
    record, previous = asyncio.run(mark_attendance(session, 9, 3, False, 2))
    assert record.attended is False
    assert previous is None
    cases = [item for item in session.added if isinstance(item, AbsenceFollowUp)]
    assert len(cases) == 1
    assert cases[0].status == "pending"



def test_absence_mark_stages_student_notification_in_same_transaction():
    from types import SimpleNamespace
    from app.db.models import NotificationOutbox
    enrollment, course, existing = _fixtures()
    student = SimpleNamespace(id=7, user_id=8)
    session = FakeSession(enrollment, existing, course, student=student, recipient=707)
    asyncio.run(mark_attendance(session, 9, 3, False, 2))
    notices = [item for item in session.added if isinstance(item, NotificationOutbox)]
    assert len(notices) == 1
    assert notices[0].recipient_telegram_id == 707
    assert "جلسهٔ ۳" in notices[0].message_text
    assert session.committed is True

def test_attendance_schema_includes_absence_followup_table():
    from app.db.base import Base
    from app.db import models  # noqa: F401
    assert "absence_followups" in Base.metadata.tables
    table = Base.metadata.tables["absence_followups"]
    assert "attendance_id" in table.c
    assert "contact_note" in table.c


def test_attendance_rejects_user_without_admin_or_assigned_teacher_role():
    enrollment, course, existing = _fixtures()
    actor = SimpleNamespace(id=2, is_admin=False, is_teacher=False)
    session = FakeSession(enrollment, existing, course, actor=actor)
    with pytest.raises(PermissionError, match="مدیر یا مدرس"):
        asyncio.run(mark_attendance(session, 9, 1, True, 2))
    assert session.committed is False


def test_teacher_can_mark_attendance_only_for_assigned_course():
    enrollment, course, existing = _fixtures()
    actor = SimpleNamespace(id=2, is_admin=False, is_teacher=True)
    session = FakeSession(enrollment, existing, course, actor=actor, teacher_assignment=None)
    with pytest.raises(PermissionError, match="اختصاص داده نشده"):
        asyncio.run(mark_attendance(session, 9, 1, True, 2))
    assert session.committed is False


def test_assigned_teacher_can_mark_attendance():
    enrollment, course, existing = _fixtures()
    actor = SimpleNamespace(id=2, is_admin=False, is_teacher=True)
    session = FakeSession(enrollment, existing, course, actor=actor, teacher_assignment=99)
    record, previous = asyncio.run(mark_attendance(session, 9, 1, True, 2))
    assert record.attended is True
    assert previous is None
    assert session.committed is True
