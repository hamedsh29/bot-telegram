from pathlib import Path


def test_teacher_roster_and_attendance_lists_are_paginated():
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    roster = source[source.index('async def teacher_course_roster'):source.index('@router.callback_query(F.data.startswith("teacher_att_course:"))')]
    attendance = source[source.index('async def teacher_attendance_session'):source.index('@router.callback_query(F.data.startswith("teacher_att_mark:"))')]

    assert 'page_size = 20' in roster
    assert 'teacher_roster:{course_id}:{page + 1}' in roster
    assert 'teacher_roster:{course_id}:{page - 1}' in roster
    assert 'page_size = 20' in attendance
    assert 'teacher_att_session:{course_id}:{session_no}:{page + 1}' in attendance
    assert 'teacher_att_session:{course_id}:{session_no}:{page - 1}' in attendance
    assert 'report["students"][:45]' not in attendance


def test_teacher_pagination_rechecks_assigned_course_access():
    source = Path("app/bot/handlers.py").read_text(encoding="utf-8")
    roster = source[source.index('async def teacher_course_roster'):source.index('@router.callback_query(F.data.startswith("teacher_att_course:"))')]
    attendance = source[source.index('async def teacher_attendance_session'):source.index('@router.callback_query(F.data.startswith("teacher_att_mark:"))')]

    assert "list_teacher_courses(session, teacher.id)" in roster
    assert "list_teacher_courses(session, teacher.id)" in attendance
    assert "teacher.is_teacher" in roster
    assert "teacher.is_teacher" in attendance
