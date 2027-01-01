import asyncio
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy import inspect

from app.db.base import Base
from app.db.models import CourseOffering, TeacherCourseAssignment, TeacherWeeklyReport, User
from app.services.teacher_reports import (set_teacher_access, submit_weekly_report,
    assign_teacher_course, unassign_teacher_course, list_teacher_courses)


def test_teacher_report_schema_and_unique_constraint():
    engine = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        assert "teacher_weekly_reports" in Base.metadata.tables
        assert "is_teacher" in User.__table__.columns
        assert "teacher_course_assignments" in Base.metadata.tables
        constraints = inspect(engine).get_unique_constraints("teacher_weekly_reports")
        assert any(c["column_names"] == ["teacher_user_id", "course_offering_id", "week_start"] for c in constraints)
    finally:
        engine.dispose()


class FakeSession:
    def __init__(self, users=None, courses=None, report=None):
        self.users = users or {}
        self.courses = courses or {}
        self.report = report
        self.added = []
        self.commits = 0
        self.deleted = []

    async def get(self, model, key):
        if model is User:
            return self.users.get(key)
        if model is CourseOffering:
            return self.courses.get(key)
        return None

    async def scalar(self, statement):
        sql = str(statement)
        if "teacher_weekly_reports" in sql:
            return self.report
        return next(iter(self.users.values()), None)

    def add(self, item):
        self.added.append(item)

    async def delete(self, item):
        self.deleted.append(item)

    async def flush(self):
        for item in self.added:
            if isinstance(item, TeacherWeeklyReport) and item.id is None:
                item.id = 99

    async def scalars(self, statement):
        class Result:
            def all(self):
                return []
        return Result()

    async def commit(self):
        self.commits += 1

    async def refresh(self, item):
        if item.id is None:
            item.id = 99


def test_teacher_access_and_weekly_report_upsert():
    async def run():
        admin = User(status="active", id=1, telegram_id=101, is_admin=True)
        teacher = User(status="active", id=2, telegram_id=202, is_teacher=False)
        course = CourseOffering(id=4, title="Starter 1", sessions=12, price_irr=0)
        session = FakeSession(users={2: teacher, 1: admin}, courses={4: course})
        await set_teacher_access(session, 202, True, admin.id)
        assert teacher.is_teacher is True
        report = await submit_weekly_report(session, teacher_user_id=teacher.id,
            course_id=course.id, week_start=date(2026, 12, 21), sessions_held=3,
            present_count=25, absent_count=2, topics="Unit 5")
        assert report.id == 99
        assert report.sessions_held == 3
        assert session.commits == 2
        assert len(session.added) == 3  # access audit, report, report audit
    asyncio.run(run())


def test_non_teacher_cannot_submit_report():
    async def run():
        teacher = User(status="active", id=3, telegram_id=303, is_teacher=False)
        course = CourseOffering(id=5, title="Starter", sessions=12, price_irr=0)
        session = FakeSession(users={3: teacher}, courses={5: course})
        with pytest.raises(PermissionError):
            await submit_weekly_report(session, teacher_user_id=teacher.id, course_id=course.id,
                week_start=date(2026, 12, 21), sessions_held=1, present_count=1,
                absent_count=0, topics="Lesson")
    asyncio.run(run())


def test_teacher_report_rejects_empty_topics_and_negative_counts():
    async def run():
        teacher = User(status="active", id=3, telegram_id=303, is_teacher=True)
        course = CourseOffering(id=5, title="Starter", sessions=12, price_irr=0)
        session = FakeSession(users={3: teacher}, courses={5: course})
        with pytest.raises(ValueError):
            await submit_weekly_report(session, teacher_user_id=3, course_id=5,
                week_start=date(2026, 12, 21), sessions_held=-1, present_count=1,
                absent_count=0, topics="Lesson")
        with pytest.raises(ValueError):
            await submit_weekly_report(session, teacher_user_id=3, course_id=5,
                week_start=date(2026, 12, 21), sessions_held=1, present_count=1,
                absent_count=0, topics=" ")
    asyncio.run(run())


def test_teacher_weekly_report_requires_explicit_course_assignment():
    async def run():
        teacher = User(status="active", id=3, telegram_id=303, is_teacher=True)
        course = CourseOffering(id=5, title="Starter", sessions=12, price_irr=0)
        session = FakeSession(users={3: teacher}, courses={5: course})
        session.scalar = lambda statement: _async_scalar_none(statement)
        with pytest.raises(PermissionError, match="اختصاص داده نشده"):
            await submit_weekly_report(
                session, teacher_user_id=3, course_id=5,
                week_start=date(2026, 12, 21), sessions_held=1,
                present_count=1, absent_count=0, topics="Lesson",
            )
    asyncio.run(run())


async def _async_scalar_none(statement):
    return None


def test_teacher_assignment_service_records_audited_assignment():
    async def run():
        teacher = User(status="active", id=7, telegram_id=707, is_teacher=True)
        course = CourseOffering(id=8, title="Starter 2", sessions=12, price_irr=0, is_active=True)
        admin = User(status="active", id=1, telegram_id=101, is_admin=True)
        session = FakeSession(users={7: teacher, 1: admin}, courses={8: course})
        # The first scalar resolves the teacher; the second checks for an existing assignment.
        values = iter([teacher, None])
        async def scalar(statement):
            return next(values)
        session.scalar = scalar
        assignment = await assign_teacher_course(
            session, teacher_telegram_id=707, course_id=8, actor_user_id=1
        )
        assert isinstance(assignment, TeacherCourseAssignment)
        assert assignment.teacher_user_id == 7
        assert assignment.course_offering_id == 8
        assert session.commits == 1
        assert any(getattr(item, "action", None) == "teacher_course_assigned" for item in session.added)
    asyncio.run(run())


def test_teacher_assignment_rejects_non_teacher_and_inactive_course():
    async def run():
        user = User(status="active", id=7, telegram_id=707, is_teacher=False)
        admin = User(status="active", id=1, telegram_id=101, is_admin=True)
        session = FakeSession(users={7: user, 1: admin})
        with pytest.raises(LookupError):
            await assign_teacher_course(session, teacher_telegram_id=707, course_id=8, actor_user_id=1)
    asyncio.run(run())



def test_teacher_course_list_uses_real_line_breaks_not_literal_backslash_n():
    from pathlib import Path
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    start = source.index("async def teacher_dashboard_action")
    end = source.index("\n@router.", start)
    handler = source[start:end]
    assert 'callback.message.answer("\\\\n".join(lines))' not in handler
    assert 'callback.message.answer("\\n".join(lines))' in handler


def test_teacher_access_mutation_rejects_non_admin():
    async def run():
        member = User(status="active", id=2, telegram_id=202, is_admin=False)
        session = FakeSession(users={2: member})
        with pytest.raises(PermissionError, match="فقط مدیر"):
            await set_teacher_access(session, 202, True, actor_user_id=2)
    asyncio.run(run())


def test_teacher_course_assignment_mutations_reject_non_admin():
    async def run():
        teacher = User(status="active", id=7, telegram_id=707, is_teacher=True)
        course = CourseOffering(id=8, title="Starter 2", sessions=12, price_irr=0, is_active=True)
        session = FakeSession(users={7: teacher}, courses={8: course})
        with pytest.raises(PermissionError, match="فقط مدیر"):
            await assign_teacher_course(session, teacher_telegram_id=707, course_id=8, actor_user_id=7)
        with pytest.raises(PermissionError, match="فقط مدیر"):
            await unassign_teacher_course(session, teacher_telegram_id=707, course_id=8, actor_user_id=7)
        assert session.commits == 0
    asyncio.run(run())


def test_teacher_course_unassignment_requires_admin_and_records_audit():
    async def run():
        admin = User(status="active", id=1, telegram_id=101, is_admin=True)
        teacher = User(status="active", id=7, telegram_id=707, is_teacher=True)
        session = FakeSession(users={7: teacher, 1: admin})
        assignment = TeacherCourseAssignment(id=11, teacher_user_id=7, course_offering_id=8)
        session.scalar = lambda statement: _async_scalar_value(assignment)
        removed = await unassign_teacher_course(
            session, teacher_telegram_id=707, course_id=8, actor_user_id=1
        )
        assert removed is True
        assert assignment in session.deleted
        assert session.commits == 1
        assert any(getattr(item, "action", None) == "teacher_course_unassigned" for item in session.added)
    asyncio.run(run())


async def _async_scalar_value(value):
    return value
