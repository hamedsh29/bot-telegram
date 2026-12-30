from app.services.admin_enrollments import build_pending_enrollments_query


def test_pending_enrollment_query_joins_student_course_and_user_and_orders_oldest_first():
    statement = build_pending_enrollments_query(page=2, page_size=5)
    compiled = str(statement.compile(compile_kwargs={"literal_binds": True}))

    assert "enrollments" in compiled
    assert "student_profiles" in compiled
    assert "course_offerings" in compiled
    assert "users" in compiled
    assert "enrollments.status = 'pending'" in compiled
    assert "LIMIT 5 OFFSET 5" in compiled
    assert "enrollments.registered_at" in compiled


def test_pending_enrollment_query_rejects_invalid_pagination():
    import pytest

    with pytest.raises(ValueError):
        build_pending_enrollments_query(page=0, page_size=5)
    with pytest.raises(ValueError):
        build_pending_enrollments_query(page=1, page_size=0)


def test_enrollment_decision_rejects_non_admin_before_mutation():
    import asyncio
    import pytest
    from types import SimpleNamespace
    from app.services.admin_enrollments import decide_enrollment

    class FakeSession:
        committed = False
        async def get(self, model, key):
            return SimpleNamespace(id=key, is_admin=False)
        async def scalar(self, statement):
            raise AssertionError("Enrollment must not be queried for unauthorized actor")

    session = FakeSession()
    with pytest.raises(PermissionError, match="فقط مدیر"):
        asyncio.run(decide_enrollment(session, 10, "confirmed", 22))
    assert session.committed is False
