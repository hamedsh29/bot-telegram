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
