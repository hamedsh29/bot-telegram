# CANDO staff workstreams

Support and social-media responsibilities are independent capabilities. A single Telegram account may hold both without combining their task lists.

## Access management

All access commands are administrator-only:

- /support_grant <telegram_id>
- /support_revoke <telegram_id>
- /teacher_access <telegram_id> on|off
- /social_media_access <telegram_id> on|off

The user must have started the bot at least once before an access role can be assigned.

## Separate staff panels

- /support opens operational support work: absence follow-ups, read-only enrollment queue, and assigned support tasks.
- /social_media opens the independent social-media task panel.
- The same account can open both panels when both roles are enabled.

Support staff can record absence follow-up results. Enrollment approval/rejection remains administrator-only; the support enrollment list has no decision buttons.

## Task management

Administrators create tasks with:

/staff_task support <telegram_id> | <title> | <description>

or:

/staff_task social_media <telegram_id> | <title> | <description>

The assignee must have the matching role. Descriptions are limited to 2,500 characters to keep Telegram messages within safe bounds.

Administrators can inspect the separate queues:

- /staff_tasks support
- /staff_tasks social_media

The assigned staff member can:

- /task_start <task_id>
- /task_done <task_id> | <completion note>

Completion requires a result note. Every role change, task creation, and task status change is written to the audit log. Task notifications use the durable notification outbox.

## Database

Migration 0010_staff_task_streams adds the independent social-media capability and staff_tasks table. Row-level security is enabled on the new table. It follows migration 0009_teacher_course_assignments; neither migration should be applied to production until the change set is reviewed and approved for release.
