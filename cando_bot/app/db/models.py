from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, Date, DateTime, Enum, ForeignKey, Index, Integer,
    JSON, Numeric, String, Text, UniqueConstraint, func, text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class UserStatus(StrEnum):
    ACTIVE = "active"
    BLOCKED = "blocked"
    PENDING = "pending"


class EnrollmentStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


class OrderStatus(StrEnum):
    DRAFT = "draft"
    AWAITING_PAYMENT = "awaiting_payment"
    PAID = "paid"
    CANCELLED = "cancelled"
    FULFILLED = "fulfilled"


class PaymentStatus(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"
    REFUNDED = "refunded"


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, index=True)
    username: Mapped[str | None] = mapped_column(String(100))
    first_name: Mapped[str | None] = mapped_column(String(150))
    last_name: Mapped[str | None] = mapped_column(String(150))
    status: Mapped[str] = mapped_column(String(20), default=UserStatus.ACTIVE.value)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_teacher: Mapped[bool] = mapped_column(Boolean, default=False)
    is_support: Mapped[bool] = mapped_column(Boolean, default=False)
    is_social_media: Mapped[bool] = mapped_column(Boolean, default=False)
    channel_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    student: Mapped[StudentProfile | None] = relationship(back_populates="user", uselist=False)


class StudentProfile(Base):
    __tablename__ = "student_profiles"
    __table_args__ = (
        Index(
            "uq_student_profiles_national_code_not_null",
            "national_code",
            unique=True,
            postgresql_where=text("national_code IS NOT NULL"),
            sqlite_where=text("national_code IS NOT NULL"),
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)
    full_name: Mapped[str] = mapped_column(String(250))
    national_code: Mapped[str | None] = mapped_column(String(20), index=True)
    national_code_type: Mapped[str | None] = mapped_column(String(30))
    mobile: Mapped[str] = mapped_column(String(20), index=True)
    father_mobile: Mapped[str | None] = mapped_column(String(20))
    birth_date: Mapped[str | None] = mapped_column(String(20))
    age: Mapped[int | None] = mapped_column(Integer)
    guardian_name: Mapped[str | None] = mapped_column(String(250))
    notes: Mapped[str | None] = mapped_column(Text)
    user: Mapped[User] = relationship(back_populates="student")


class Department(Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    slug: Mapped[str] = mapped_column(String(140), unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class LearningProduct(Base):
    """Brand-level catalog item (e.g. CandoKids, CandoPro1, CandoPack)."""
    __tablename__ = "learning_products"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(180))
    product_type: Mapped[str] = mapped_column(String(30), default="course")  # course/product/service
    description: Mapped[str | None] = mapped_column(Text)
    age_min: Mapped[int | None] = mapped_column(Integer)
    age_max: Mapped[int | None] = mapped_column(Integer)
    is_independent_sale: Mapped[bool] = mapped_column(Boolean, default=False)
    default_price_irr: Mapped[int | None] = mapped_column(BigInteger)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class CourseOffering(Base):
    """Operational course/level/term rows; kept separate from brand catalog."""
    __tablename__ = "course_offerings"
    __table_args__ = (
        CheckConstraint("sessions >= 0", name="ck_course_sessions_nonnegative"),
        CheckConstraint("price_irr >= 0", name="ck_course_price_nonnegative"),
        UniqueConstraint("source_row_number", name="uq_course_source_row"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    course_code: Mapped[str | None] = mapped_column(String(60), index=True)
    language: Mapped[str] = mapped_column(String(50), default="English")
    department_id: Mapped[int | None] = mapped_column(ForeignKey("departments.id"))
    title: Mapped[str] = mapped_column(String(200), index=True)
    title_normalized: Mapped[str | None] = mapped_column(String(200), index=True)
    prerequisite_text: Mapped[str | None] = mapped_column(String(250))
    sessions: Mapped[int] = mapped_column(Integer, default=0)
    price_irr: Mapped[int] = mapped_column(BigInteger, default=0)
    display_order: Mapped[int] = mapped_column(Integer, default=0)
    source_row_number: Mapped[int | None] = mapped_column(Integer)
    learning_product_id: Mapped[int | None] = mapped_column(ForeignKey("learning_products.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSON, default=dict)


class Enrollment(Base):
    __tablename__ = "enrollments"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student_profiles.id"))
    course_offering_id: Mapped[int] = mapped_column(ForeignKey("course_offerings.id"))
    status: Mapped[str] = mapped_column(String(30), default=EnrollmentStatus.PENDING.value)
    registered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    follow_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    notes: Mapped[str | None] = mapped_column(Text)


class ProductOrder(Base):
    """Independent product checkout; never implicitly creates a course enrollment."""
    __tablename__ = "product_orders"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_number: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(30), default=OrderStatus.DRAFT.value)
    subtotal_irr: Mapped[int] = mapped_column(BigInteger, default=0)
    discount_irr: Mapped[int] = mapped_column(BigInteger, default=0)
    total_irr: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    items: Mapped[list[ProductOrderItem]] = relationship(back_populates="order", cascade="all, delete-orphan")


class ProductOrderItem(Base):
    __tablename__ = "product_order_items"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("product_orders.id", ondelete="CASCADE"))
    learning_product_id: Mapped[int] = mapped_column(ForeignKey("learning_products.id"))
    quantity: Mapped[int] = mapped_column(Integer, default=1)
    unit_price_irr: Mapped[int] = mapped_column(BigInteger)
    line_total_irr: Mapped[int] = mapped_column(BigInteger)
    order: Mapped[ProductOrder] = relationship(back_populates="items")


class Invoice(Base):
    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_number: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    enrollment_id: Mapped[int | None] = mapped_column(ForeignKey("enrollments.id"), unique=True)
    product_order_id: Mapped[int | None] = mapped_column(ForeignKey("product_orders.id"), unique=True)
    amount_irr: Mapped[int] = mapped_column(BigInteger)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("(enrollment_id IS NOT NULL) != (product_order_id IS NOT NULL)", name="ck_invoice_exactly_one_source"),)


class Payment(Base):
    __tablename__ = "payments"
    __table_args__ = (
        CheckConstraint("amount_irr > 0", name="ck_payment_amount_positive"),
        CheckConstraint(
            "status IN ('pending', 'verified', 'rejected', 'refunded')",
            name="ck_payment_status_valid",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"))
    amount_irr: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(20), default=PaymentStatus.PENDING.value)
    method: Mapped[str | None] = mapped_column(String(40))
    tracking_code: Mapped[str | None] = mapped_column(String(100))
    receipt_file_id: Mapped[str | None] = mapped_column(String(250))
    verified_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PlacementTest(Base):
    __tablename__ = "placement_tests"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("student_profiles.id"))
    status: Mapped[str] = mapped_column(String(30), default="requested")
    score: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    recommended_level: Mapped[str | None] = mapped_column(String(120))
    examiner_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Attendance(Base):
    __tablename__ = "attendance"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(ForeignKey("enrollments.id"))
    session_number: Mapped[int] = mapped_column(Integer)
    attended: Mapped[bool] = mapped_column(Boolean, default=False)
    marked_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    marked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("enrollment_id", "session_number", name="uq_attendance_enrollment_session"),)


class ImportBatch(Base):
    __tablename__ = "import_batches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    file_name: Mapped[str] = mapped_column(String(250))
    import_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    rows_total: Mapped[int] = mapped_column(Integer, default=0)
    rows_success: Mapped[int] = mapped_column(Integer, default=0)
    rows_failed: Mapped[int] = mapped_column(Integer, default=0)
    errors_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    actor_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(100))
    entity_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str | None] = mapped_column(String(80))
    details_json: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CenterProfile(Base):
    __tablename__ = "center_profile"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(100), unique=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ImportedStudent(Base):
    """Legacy student record imported from the center's source workbook.

    Kept separate from Telegram accounts: importing a learner must not invent a
    Telegram ID or force an account to exist.
    """
    __tablename__ = "imported_students"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_file: Mapped[str] = mapped_column(String(250))
    source_sheet: Mapped[str] = mapped_column(String(100), default="Page1")
    source_row_number: Mapped[int] = mapped_column(Integer)
    full_name: Mapped[str | None] = mapped_column(String(250), index=True)
    first_name: Mapped[str | None] = mapped_column(String(120))
    last_name: Mapped[str | None] = mapped_column(String(150))
    father_name: Mapped[str | None] = mapped_column(String(150))
    national_code: Mapped[str | None] = mapped_column(String(30), index=True)
    alternate_code: Mapped[str | None] = mapped_column(String(30))
    student_mobile: Mapped[str | None] = mapped_column(String(30), index=True)
    father_mobile: Mapped[str | None] = mapped_column(String(30))
    landline_phone: Mapped[str | None] = mapped_column(String(30))
    gender: Mapped[str | None] = mapped_column(String(20))
    birth_date: Mapped[str | None] = mapped_column(String(20))
    join_date: Mapped[str | None] = mapped_column(String(30))
    last_login: Mapped[str | None] = mapped_column(String(40))
    language: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(Text)
    birth_place: Mapped[str | None] = mapped_column(String(120))
    city: Mapped[str | None] = mapped_column(String(100))
    province: Mapped[str | None] = mapped_column(String(100))
    education_level: Mapped[str | None] = mapped_column(String(120))
    field_of_study: Mapped[str | None] = mapped_column(String(150))
    occupation: Mapped[str | None] = mapped_column(String(150))
    registration_source: Mapped[str | None] = mapped_column(String(100))
    raw_data: Mapped[dict] = mapped_column(JSON, default=dict)
    linked_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), unique=True, index=True)
    linked_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    __table_args__ = (UniqueConstraint("source_file", "source_sheet", "source_row_number", name="uq_imported_student_source_row"),)


class TeacherCourseAssignment(Base):
    """Explicit course access for teachers; prevents reports on unassigned courses."""
    __tablename__ = "teacher_course_assignments"
    __table_args__ = (
        UniqueConstraint("teacher_user_id", "course_offering_id", name="uq_teacher_course_assignment"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    teacher_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    course_offering_id: Mapped[int] = mapped_column(ForeignKey("course_offerings.id", ondelete="CASCADE"), index=True)
    assigned_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TeacherWeeklyReport(Base):
    __tablename__ = "teacher_weekly_reports"
    __table_args__ = (
        UniqueConstraint("teacher_user_id", "course_offering_id", "week_start", name="uq_teacher_course_week_report"),
        CheckConstraint("sessions_held >= 0 AND present_count >= 0 AND absent_count >= 0", name="ck_teacher_report_counts_nonnegative"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    teacher_user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    course_offering_id: Mapped[int] = mapped_column(ForeignKey("course_offerings.id"))
    week_start: Mapped[date] = mapped_column(Date)
    sessions_held: Mapped[int] = mapped_column(Integer, default=0)
    present_count: Mapped[int] = mapped_column(Integer, default=0)
    absent_count: Mapped[int] = mapped_column(Integer, default=0)
    topics: Mapped[str] = mapped_column(Text)
    issues: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class AbsenceFollowUp(Base):
    """Tracks support-team contact after an absence; one case per attendance row."""
    __tablename__ = "absence_followups"
    __table_args__ = (UniqueConstraint("attendance_id", name="uq_absence_followup_attendance"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    attendance_id: Mapped[int] = mapped_column(ForeignKey("attendance.id", ondelete="CASCADE"))
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending/contacted/resolved
    contact_note: Mapped[str | None] = mapped_column(Text)
    contacted_by_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ConversationState(Base):
    """Persistent FSM snapshot keyed by Telegram chat and user IDs."""
    __tablename__ = "conversation_states"
    __table_args__ = (UniqueConstraint("bot_id", "chat_id", "thread_id", "business_connection_id", "user_id", "destiny", name="uq_conversation_scope"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bot_id: Mapped[int] = mapped_column(BigInteger, default=0)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    thread_id: Mapped[int] = mapped_column(BigInteger, default=0)
    business_connection_id: Mapped[str] = mapped_column(String(128), default="")
    user_id: Mapped[int] = mapped_column(BigInteger, index=True)
    destiny: Mapped[str] = mapped_column(String(64), default="default")
    state: Mapped[str | None] = mapped_column(String(200))
    data_json: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class NotificationOutbox(Base):
    """Durable, retryable outbound notification queue for Telegram delivery."""
    __tablename__ = "notification_outbox"
    __table_args__ = (
        UniqueConstraint("dedupe_key", name="uq_notification_dedupe_key"),
        CheckConstraint("attempts >= 0", name="ck_notification_attempts_nonnegative"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dedupe_key: Mapped[str] = mapped_column(String(180), nullable=False)
    recipient_telegram_id: Mapped[int] = mapped_column(BigInteger, index=True)
    message_text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class StaffTask(Base):
    """Separate operational support duties from social-media work, even for one assignee."""
    __tablename__ = "staff_tasks"
    __table_args__ = (
        CheckConstraint("category IN ('support', 'social_media')", name="ck_staff_task_category"),
        CheckConstraint("status IN ('open', 'in_progress', 'completed', 'cancelled')", name="ck_staff_task_status"),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="open", index=True)
    assigned_to_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_by_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completion_note: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
