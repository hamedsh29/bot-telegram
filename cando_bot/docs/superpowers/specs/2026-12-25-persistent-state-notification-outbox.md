# Persistent conversation state and notification outbox

## Goal
Add durable primitives for multi-step Telegram conversations and reliable outbound notifications without claiming live Telegram delivery.

## Data model
- `conversation_states`: unique `(chat_id, user_id)`, state name, JSON data snapshot, updated timestamp.
- `notification_outbox`: unique idempotency key, recipient, message, due time, processing lease, attempts/max attempts, status, last error and sent timestamp.

## Services
- Conversation snapshot get/save/update/clear.
- Notification enqueue with dedupe, claim with `FOR UPDATE SKIP LOCKED`, finite lease, expired lease recovery, success/failure bookkeeping and bounded retries.

## Safety and delivery semantics
- No bot token or PII source workbook is bundled.
- Queue persistence does not send messages by itself.
- Delivery worker must send Telegram messages and mark sent only after Telegram confirms success.
- Worker crashes are recovered by lease expiry; exhausted attempts transition to failed.
- Exactly-once Telegram delivery cannot be guaranteed across a crash between Telegram acceptance and database acknowledgement; idempotency prevents duplicate enqueue, not every network-level duplicate.

## Explicitly deferred
- aiogram `BaseStorage` adapter integration, APScheduler worker startup and live Telegram/PostgreSQL end-to-end verification. Runtime lacks aiogram/asyncpg and no connected live bot environment is configured.
