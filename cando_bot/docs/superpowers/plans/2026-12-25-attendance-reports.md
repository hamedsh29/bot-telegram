# Attendance and Management Reports Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add audited attendance marking and useful admin reports using existing database models.

**Architecture:** Domain services own validation, writes, audit records, and aggregate queries. Telegram handlers remain thin and admin-only.

**Tech Stack:** Python 3.12+, SQLAlchemy 2 async, aiogram 3, pytest, SQLite test database.

**Spec:** `docs/superpowers/specs/2026-12-25-attendance-reports-design.md`

## Global Constraints
- All currency values are integer IRR.
- No paid service, new external service, or web dashboard.
- Keep CourseOffering separate from LearningProduct.
- Attendance uniqueness is per enrollment and session number.
- Only admins may mark attendance or read management reports.

## Review Focus
- Unknown enrollment ID must not create attendance.
- Pending/cancelled enrollment must not receive attendance.
- Session number zero/negative or above configured course sessions must be rejected.
- Re-marking a session must update one record, not duplicate it.
- Pending payments must not be treated as verified payments in finance reports.

---

### Task 1: Attendance domain service

**Files:**
- Create: `app/services/attendance.py`
- Test: `tests/test_attendance_service.py`

**Interfaces:**
- `mark_attendance(session, enrollment_id, session_number, attended, actor_user_id)` returns `(Attendance, previous_attended_or_none)`.
- `get_course_attendance_report(session, course_offering_id)` returns course identity, enrollment counts and per-student attendance totals.

- [x] Write tests for first mark, update existing mark, invalid enrollment status, invalid session number, and course aggregate counts.
- [x] Run focused tests and observe expected failures.
- [x] Implement service with AuditLog and transaction commit.
- [x] Run focused tests.

### Task 2: Management report service

**Files:**
- Create: `app/services/reports.py`
- Test: `tests/test_management_reports.py`

**Interfaces:**
- `get_management_summary(session)` returns integer counts for pending enrollments, open placement tests, unpaid invoice count/outstanding IRR, and pending payment count/amount IRR.

- [x] Write tests with literal expected counts and amounts, including pending vs verified payments.
- [x] Run focused tests and observe expected failures.
- [ ] Implement aggregate queries.
- [x] Run focused tests.

### Task 3: Telegram admin commands

**Files:**
- Modify: `app/bot/handlers.py`
- Test: static syntax/import-safe checks only while aiogram is unavailable.

- [x] Add `/attendance`, `/attendance_report`, and `/reports`, each guarded by `_admin_user`.
- [x] Run compileall and full test suite.
- [x] Update README with command syntax and limitations.

### Task 4: Package and verify

**Files:**
- Update: project ZIP.

- [x] Run full pytest suite and compileall.
- [x] Verify ZIP excludes `.env`, databases, source workbooks, and caches.
