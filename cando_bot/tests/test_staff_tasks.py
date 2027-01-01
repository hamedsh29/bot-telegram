import asyncio
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, inspect

from app.db.base import Base
from app.db.models import AuditLog, StaffTask, User
from app.services.staff_tasks import (
    create_staff_task, list_staff_tasks, list_all_staff_tasks, set_social_media_access,
    update_staff_task_status,
)


class FakeSession:
    def __init__(self, users=None, tasks=None):
        self.users = users or {}
        self.tasks = tasks or {}
        self.added = []
        self.commits = 0

    async def get(self, model, key):
        if model is User:
            return self.users.get(key)
        if model is StaffTask:
            return self.tasks.get(key)
        return None

    async def scalar(self, statement):
        entity = statement.column_descriptions[0].get("entity")
        if entity is StaffTask:
            return next(iter(self.tasks.values()), None)
        if entity is User:
            return next((u for u in self.users.values() if u.telegram_id == 909), None)
        return None

    async def scalars(self, statement):
        class Result:
            def all(self):
                return []
        return Result()

    def add(self, item):
        self.added.append(item)

    async def flush(self):
        for item in self.added:
            if isinstance(item, StaffTask) and item.id is None:
                item.id = 41

    async def commit(self):
        self.commits += 1

    async def refresh(self, item):
        return None


def test_staff_task_schema_has_independent_categories_and_role():
    engine = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(engine)
        assert "is_support" in User.__table__.columns
        assert "is_social_media" in User.__table__.columns
        assert "staff_tasks" in Base.metadata.tables
        constraints = inspect(engine).get_check_constraints("staff_tasks")
        assert any("support" in (c.get("sqltext") or "") and "social_media" in (c.get("sqltext") or "") for c in constraints)
    finally:
        engine.dispose()


def test_social_media_access_does_not_grant_support_access():
    async def run():
        admin = User(status="active", id=1, telegram_id=101, is_admin=True)
        member = User(status="active", id=2, telegram_id=909, is_support=False, is_social_media=False)
        session = FakeSession(users={1: admin, 2: member})
        await set_social_media_access(session, telegram_id=909, enabled=True, actor_user_id=1)
        assert member.is_social_media is True
        assert member.is_support is False
        assert any(getattr(x, "action", None) == "social_media_access_updated" for x in session.added)
        assert session.commits == 1
    asyncio.run(run())


def test_social_media_access_rejects_non_admin():
    async def run():
        member = User(status="active", id=2, telegram_id=909, is_support=True, is_admin=False)
        session = FakeSession(users={2: member})
        with pytest.raises(PermissionError):
            await set_social_media_access(session, telegram_id=909, enabled=True, actor_user_id=2)
    asyncio.run(run())


def test_task_creation_checks_category_specific_role():
    async def run():
        admin = User(status="active", id=1, telegram_id=101, is_admin=True)
        support_only = User(status="active", id=2, telegram_id=909, is_support=True, is_social_media=False)
        session = FakeSession(users={1: admin, 2: support_only})
        with pytest.raises(PermissionError):
            await create_staff_task(
                session, category="social_media", assigned_telegram_id=909,
                title="پست هفتگی", description="آماده‌سازی متن و تصویر",
                actor_user_id=1,
            )
    asyncio.run(run())


def test_task_status_requires_assignee_role_and_completion_note():
    async def run():
        member = User(status="active", id=2, telegram_id=909, is_support=True, is_social_media=False)
        task = StaffTask(
            id=41, category="support", title="پیگیری تماس", description="تماس با زبان‌آموز",
            status="open", assigned_to_user_id=2, created_by_user_id=1,
        )
        session = FakeSession(users={2: member}, tasks={41: task})
        with pytest.raises(ValueError):
            await update_staff_task_status(
                session, task_id=41, actor_user_id=2, status="completed"
            )
        await update_staff_task_status(
            session, task_id=41, actor_user_id=2, status="completed",
            completion_note="تماس انجام شد و نتیجه ثبت شد.",
        )
        assert task.status == "completed"
        assert task.completed_at is not None
        assert session.commits == 1
    asyncio.run(run())


def test_support_and_social_media_have_separate_entry_points_and_task_filters():
    from pathlib import Path
    handlers = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    keyboards = Path("app/bot/keyboards.py").read_text(encoding="utf-8")
    assert '@router.message(Command("support"))' in handlers
    assert '@router.message(Command("social_media"))' in handlers
    assert 'callback_data="support_dashboard:tasks"' in keyboards
    assert 'callback_data="social_media_dashboard:tasks"' in keyboards
    assert '_send_staff_tasks(callback.message, (await _current_user_id(callback.from_user.id)), "support")' in handlers
    assert '_send_staff_tasks(callback.message, user.id, "social_media")' in handlers
    assert '@router.message(Command("social_media_access"))' in handlers
    assert '@router.message(Command("staff_task"))' in handlers


def test_support_only_user_cannot_be_assigned_social_media_task():
    async def run():
        admin = User(status="active", id=1, telegram_id=101, is_admin=True)
        support_only = User(status="active", id=2, telegram_id=909, is_support=True, is_social_media=False)
        session = FakeSession(users={1: admin, 2: support_only})
        with pytest.raises(PermissionError):
            await create_staff_task(
                session, category="social_media", assigned_telegram_id=909,
                title="برنامه محتوا", description="تهیه محتوای هفته",
                actor_user_id=1,
            )
    asyncio.run(run())


def test_staff_task_migration_enables_row_level_security():
    from pathlib import Path
    migration = Path("alembic/versions/0010_staff_task_streams.py").read_text(encoding="utf-8")
    assert 'ALTER TABLE staff_tasks ENABLE ROW LEVEL SECURITY' in migration
    assert 'down_revision = "0009_teacher_course_assignments"' in migration


def test_admin_task_overview_rejects_non_admin():
    async def run():
        member = User(status="active", id=2, telegram_id=909, is_support=True, is_admin=False)
        session = FakeSession(users={2: member})
        with pytest.raises(PermissionError):
            await list_all_staff_tasks(
                session, actor_user_id=2, category="support"
            )
    asyncio.run(run())


def test_staff_task_description_has_telegram_safe_length_limit():
    async def run():
        admin = User(status="active", id=1, telegram_id=101, is_admin=True)
        session = FakeSession(users={1: admin})
        with pytest.raises(ValueError):
            await create_staff_task(
                session, category="support", assigned_telegram_id=909,
                title="شرح طولانی", description="x" * 2501, actor_user_id=1,
            )
    asyncio.run(run())


def test_admin_can_inspect_both_task_categories_separately():
    from pathlib import Path
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    assert '@router.message(Command("staff_tasks"))' in source
    assert 'parts[1] not in {"support", "social_media"}' in source
    assert "list_all_staff_tasks(" in source
