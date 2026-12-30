import inspect
from pathlib import Path

from app.services import imported_students


def test_imported_student_linking_is_admin_only_and_explicit():
    source = inspect.getsource(imported_students.link_imported_student)
    assert "actor is None or not actor.is_admin" in source
    assert "imported_student_id" in source
    assert "telegram_id == telegram_id" in source
    assert ".with_for_update()" in source
    assert "StudentProfile(" in source
    assert 'action="imported_student_linked"' in source
    assert "linked_user_id" in source


def test_imported_student_linking_blocks_existing_profiles_and_identity_conflicts():
    source = inspect.getsource(imported_students.link_imported_student)
    assert "از قبل پرونده زبان‌آموز دارد" in source
    assert "کد ملی از قبل در پرونده" in source
    assert 're.fullmatch(r"09\\d{9}", mobile)' in source
    assert 're.fullmatch(r"\\d{10}", national_code)' in source
    # Mobile duplicates are intentionally not treated as identity matches; families may share a phone.
    assert "StudentProfile.mobile ==" not in source


def test_imported_student_queue_is_paginated_and_only_lists_unlinked_rows():
    source = inspect.getsource(imported_students.list_unlinked_imported_students)
    assert "ImportedStudent.linked_user_id.is_(None)" in source
    assert ".limit(page_size)" in source
    assert ".offset((page - 1) * page_size)" in source


def test_admin_commands_expose_review_and_manual_linking():
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    assert 'Command("imported_students")' in source
    assert 'Command("imported_link")' in source
    assert "list_unlinked_imported_students(" in source
    assert "link_imported_student(" in source
    assert "شماره همراه فقط چهار رقم آخر نمایش داده می‌شود" in source


def test_imported_student_link_migration_tracks_actor_and_target_without_backfill():
    migration = Path("alembic/versions/0011_imported_student_links.py").read_text(encoding="utf-8")
    model = Path("app/db/models.py").read_text(encoding="utf-8")
    assert 'revision = "0011_imported_student_links"' in migration
    assert 'down_revision = "0010_staff_task_streams"' in migration
    assert 'sa.Column("linked_user_id"' in migration
    assert 'sa.Column("linked_by_user_id"' in migration
    assert 'sa.Column("linked_at"' in migration
    assert "unique=True" in migration
    assert "linked_user_id: Mapped[int | None]" in model
