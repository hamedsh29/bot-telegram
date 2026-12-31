from pathlib import Path


def test_admin_dashboard_actions_are_admin_only_and_load_live_data():
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    start = source.index("async def admin_dashboard_action")
    end = source.index("\n@router.", start)
    handler = source[start:end]

    # Authorization must happen before any dashboard branch performs a query.
    assert handler.index("_admin_user(callback.from_user.id)") < handler.index('if action == "enrollments":')
    assert 'show_alert=True' in handler

    expected_live_actions = {
        '"management"': "get_management_summary",
        '"finance"': "get_finance_report",
        '"debtors"': "get_debtors_report",
        '"placement"': "list_placement_requests",
        '"teachers"': "list_weekly_reports",
        '"absence"': "list_pending_absence_followups",
        '"product_payments"': "list_pending_payments",
    }
    for action, service in expected_live_actions.items():
        assert f' action == {action}' in handler
        assert service in handler

    assert "CourseOffering.is_active.is_(True)" in handler
    assert "admin_dashboard:attendance" in Path("app/bot/keyboards.py").read_text(encoding="utf-8")


def test_dashboard_debtor_shortlist_uses_existing_paginated_command():
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    start = source.index("async def admin_dashboard_action")
    end = source.index("\n@router.", start)
    handler = source[start:end]
    assert 'lines.append("\\nبرای ادامه فهرست: /debtors 2")' in handler
    command_start = source.index("async def admin_debtors_report")
    command_end = source.index("\n@router.", command_start)
    command = source[command_start:command_end]
    assert "offset=(page - 1) * page_size" in command
    assert "page > report[\"total_pages\"]" in command



def test_support_enrollment_view_is_read_only_and_paginated():
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    start = source.index("async def support_dashboard_action")
    end = source.index("\n@router.", start)
    handler = source[start:end]
    assert "_send_pending_enrollments(callback.message, support_readonly=True)" in handler

    helper_start = source.index("async def _send_pending_enrollments")
    helper_end = source.index("\n@router.", helper_start)
    helper = source[helper_start:helper_end]
    assert "if support_readonly:" in helper
    assert "admin_enrollments_keyboard" in helper
    assert "فقط‌خواندنی" in helper
    assert "support_enrollments_page:" in source
    assert "await _support_user(callback.from_user.id)" in source


def test_staff_task_status_transitions_lock_the_task_row():
    import inspect
    from app.services import staff_tasks

    source = inspect.getsource(staff_tasks.update_staff_task_status)
    assert "select(StaffTask).where(StaffTask.id == task_id).with_for_update()" in source
    assert 'task.status not in {"open", "in_progress"}' in source
    assert "completion_note" in source
    assert 'action=f"staff_task_{status}"' in source


def test_student_national_code_is_database_unique_and_nullable():
    from app.db.models import StudentProfile

    index = next(
        item for item in StudentProfile.__table__.indexes
        if item.name == "uq_student_profiles_national_code_not_null"
    )
    assert index.unique is True
    assert "national_code" in {column.name for column in index.columns}
    assert index.dialect_options["postgresql"]["where"] is not None


def test_imported_student_linking_handles_concurrent_unique_conflicts():
    import inspect
    from app.services import imported_students

    source = inspect.getsource(imported_students.link_imported_student)
    assert "with_for_update()" in source
    assert "except IntegrityError as exc:" in source
    assert "await session.rollback()" in source
    assert "این کد ملی یا حساب کاربری هم‌زمان" in source


def test_student_national_code_unique_migration_has_duplicate_preflight():
    migration = Path(
        "alembic/versions/0012_unique_student_national_codes.py"
    ).read_text(encoding="utf-8")
    assert 'revision = "0012_student_national_code"' in migration
    assert 'down_revision = "0011_imported_student_links"' in migration
    assert "GROUP BY national_code HAVING COUNT(*) > 1" in migration
    assert "uq_student_profiles_national_code_not_null" in migration


def test_teacher_course_assignments_table_has_rls_migration():
    migration = Path(
        "alembic/versions/0013_teacher_assignment_rls.py"
    ).read_text(encoding="utf-8")
    assert 'revision = "0013_teacher_assignment_rls"' in migration
    assert 'down_revision = "0012_student_national_code"' in migration
    assert 'ALTER TABLE teacher_course_assignments ENABLE ROW LEVEL SECURITY' in migration


def test_product_payment_dashboard_uses_inline_review_buttons():
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    start = source.index('elif action == "product_payments":')
    end = source.index('elif action == "attendance":', start)
    dashboard = source[start:end]
    assert 'admin_payment_review:{payment.id}:verified' in dashboard
    assert 'admin_payment_review:{payment.id}:rejected' in dashboard
    assert "InlineKeyboardMarkup(inline_keyboard=buttons)" in dashboard
    assert "/payment_decide" not in dashboard


def test_inline_payment_review_requires_admin_and_rejection_reason():
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    start = source.index('@router.callback_query(F.data.startswith("admin_payment_review:"))')
    end = source.index('@router.message(Command("payment_decide"))', start)
    workflow = source[start:end]
    assert "await _admin_user(callback.from_user.id)" in workflow
    assert "await _admin_user(message.from_user.id)" in workflow
    assert "PaymentReviewStates.rejection_reason" in workflow
    assert 'decision="verified"' in workflow
    assert 'decision="rejected"' in workflow
    assert "rejection_reason=reason" in workflow
    assert "admin_payment_review_cancel" in workflow
