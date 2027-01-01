from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import AuditLog, StaffTask, User
from app.services.notification_outbox import stage_notification


TASK_CATEGORIES = {"support", "social_media"}
TASK_STATUSES = {"open", "in_progress", "completed", "cancelled"}


async def set_social_media_access(
    session: AsyncSession, *, telegram_id: int, enabled: bool, actor_user_id: int
) -> User:
    actor = await session.get(User, actor_user_id)
    if actor is None or actor.status != "active" or not actor.is_admin:
        raise PermissionError("فقط مدیر می‌تواند دسترسی شبکه‌های اجتماعی را تغییر دهد.")
    user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
    if user is None:
        raise LookupError("ابتدا کاربر باید یک‌بار /start را اجرا کند.")
    user.is_social_media = enabled
    session.add(AuditLog(
        actor_user_id=actor_user_id,
        action="social_media_access_updated",
        entity_type="user",
        entity_id=str(user.id),
        details_json={"telegram_id": telegram_id, "is_social_media": enabled},
    ))
    await session.commit()
    return user


async def create_staff_task(
    session: AsyncSession, *, category: str, assigned_telegram_id: int,
    title: str, description: str, actor_user_id: int,
    due_at: datetime | None = None,
) -> StaffTask:
    if category not in TASK_CATEGORIES:
        raise ValueError("دسته وظیفه باید support یا social_media باشد.")
    title, description = title.strip(), description.strip()
    if not title or len(title) > 200 or not description or len(description) > 2500:
        raise ValueError("عنوان و شرح وظیفه الزامی است؛ عنوان حداکثر ۲۰۰ و شرح حداکثر ۲۵۰۰ نویسه باشد.")
    actor = await session.get(User, actor_user_id)
    if actor is None or actor.status != "active" or not actor.is_admin:
        raise PermissionError("فقط مدیر می‌تواند وظیفه ایجاد کند.")
    assignee = await session.scalar(select(User).where(User.telegram_id == assigned_telegram_id))
    if assignee is None or assignee.status != "active":
        raise LookupError("کاربر مسئول پیدا نشد؛ ابتدا باید /start را اجرا کند.")
    allowed = assignee.is_support if category == "support" else assignee.is_social_media
    if not allowed:
        raise PermissionError("این کاربر برای این دسته وظیفه دسترسی ندارد.")
    task = StaffTask(
        category=category, title=title, description=description,
        assigned_to_user_id=assignee.id, created_by_user_id=actor_user_id,
        due_at=due_at, status="open",
    )
    session.add(task)
    await session.flush()
    session.add(AuditLog(
        actor_user_id=actor_user_id, action="staff_task_created",
        entity_type="staff_task", entity_id=str(task.id),
        details_json={"category": category, "assigned_to_user_id": assignee.id},
    ))
    stage_notification(
        session,
        dedupe_key=f"staff-task-created:{task.id}:{assignee.id}",
        recipient_telegram_id=assignee.telegram_id,
        message_text=f"وظیفه جدید در بخش {'پشتیبانی' if category == 'support' else 'شبکه‌های اجتماعی'} برای شما ثبت شد.\nشناسه: #{task.id}\nعنوان: {title}",
    )
    await session.commit()
    await session.refresh(task)
    return task


async def list_staff_tasks(
    session: AsyncSession, *, user_id: int, category: str, limit: int = 20
) -> list[StaffTask]:
    if category not in TASK_CATEGORIES:
        raise ValueError("دسته وظیفه نامعتبر است.")
    if limit < 1 or limit > 50:
        raise ValueError("limit باید بین ۱ تا ۵۰ باشد.")
    user = await session.get(User, user_id)
    allowed = user is not None and (
        user.status == "active" and (user.is_admin or (user.is_support if category == "support" else user.is_social_media))
    )
    if not allowed:
        raise PermissionError("به این بخش وظایف دسترسی ندارید.")
    statement = (
        select(StaffTask)
        .where(
            StaffTask.category == category,
            StaffTask.assigned_to_user_id == user_id,
            StaffTask.status.in_({"open", "in_progress"}),
        )
        .order_by(StaffTask.due_at.asc().nulls_last(), StaffTask.created_at.asc(), StaffTask.id.asc())
        .limit(limit)
    )
    return list((await session.scalars(statement)).all())


async def update_staff_task_status(
    session: AsyncSession, *, task_id: int, actor_user_id: int,
    status: str, completion_note: str | None = None,
) -> StaffTask:
    if status not in {"in_progress", "completed"}:
        raise ValueError("وضعیت مجاز: in_progress یا completed.")
    actor = await session.get(User, actor_user_id)
    if actor is None or actor.status != "active":
        raise PermissionError("کاربر مجاز پیدا نشد.")
    task = await session.scalar(
        select(StaffTask).where(StaffTask.id == task_id).with_for_update()
    )
    if task is None:
        raise LookupError("وظیفه پیدا نشد.")
    if actor.id != task.assigned_to_user_id and not actor.is_admin:
        raise PermissionError("فقط مسئول وظیفه یا مدیر می‌تواند وضعیت آن را تغییر دهد.")
    if actor.id == task.assigned_to_user_id:
        allowed = actor.is_support if task.category == "support" else actor.is_social_media
        if not allowed:
            raise PermissionError("دسترسی این دسته وظیفه از حساب شما لغو شده است.")
    if task.status not in {"open", "in_progress"}:
        raise ValueError("این وظیفه دیگر فعال نیست.")
    note = (completion_note or "").strip()
    if status == "completed" and not note:
        raise ValueError("برای تکمیل وظیفه، نتیجه یا توضیح کوتاه الزامی است.")
    task.status = status
    if status == "completed":
        task.completion_note = note
        task.completed_at = datetime.now(timezone.utc)
    session.add(AuditLog(
        actor_user_id=actor_user_id, action=f"staff_task_{status}",
        entity_type="staff_task", entity_id=str(task.id),
        details_json={"category": task.category},
    ))
    if status == "completed":
        admins = (await session.scalars(select(User).where(
            User.is_admin.is_(True), User.telegram_id.is_not(None)
        ))).all()
        for admin in admins:
            stage_notification(
                session,
                dedupe_key=f"staff-task-completed:{task.id}:{admin.id}",
                recipient_telegram_id=admin.telegram_id,
                message_text=f"وظیفه #{task.id} در بخش {'پشتیبانی' if task.category == 'support' else 'شبکه‌های اجتماعی'} تکمیل شد.\nعنوان: {task.title}",
            )
    await session.commit()
    return task



async def list_all_staff_tasks(
    session: AsyncSession, *, actor_user_id: int, category: str, limit: int = 50
):
    if category not in TASK_CATEGORIES:
        raise ValueError("دسته وظیفه باید support یا social_media باشد.")
    actor = await session.get(User, actor_user_id)
    if actor is None or actor.status != "active" or not actor.is_admin:
        raise PermissionError("فقط مدیر می‌تواند فهرست وظایف کارکنان را مشاهده کند.")
    statement = (
        select(StaffTask, User.telegram_id)
        .join(User, User.id == StaffTask.assigned_to_user_id)
        .where(StaffTask.category == category)
        .order_by(StaffTask.created_at.desc(), StaffTask.id.desc())
        .limit(max(1, min(limit, 100)))
    )
    return (await session.execute(statement)).all()
