import asyncio
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy import inspect

from app.db.base import Base
from app.db.models import CourseOffering, TeacherWeeklyReport, User
from app.services.teacher_reports import set_teacher_access, submit_weekly_report


def test_teacher_report_schema_and_unique_constraint():
    engine = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        assert "teacher_weekly_reports" in Base.metadata.tables
        assert "is_teacher" in User.__table__.columns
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
        admin = User(id=1, telegram_id=101, is_admin=True)
        teacher = User(id=2, telegram_id=202, is_teacher=False)
        course = CourseOffering(id=4, title="Starter 1", sessions=12, price_irr=0)
        session = FakeSession(users={2: teacher}, courses={4: course})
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
        teacher = User(id=3, telegram_id=303, is_teacher=False)
        course = CourseOffering(id=5, title="Starter", sessions=12, price_irr=0)
        session = FakeSession(users={3: teacher}, courses={5: course})
        with pytest.raises(PermissionError):
            await submit_weekly_report(session, teacher_user_id=teacher.id, course_id=course.id,
                week_start=date(2026, 12, 21), sessions_held=1, present_count=1,
                absent_count=0, topics="Lesson")
    asyncio.run(run())


def test_teacher_report_rejects_empty_topics_and_negative_counts():
    async def run():
        teacher = User(id=3, telegram_id=303, is_teacher=True)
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
