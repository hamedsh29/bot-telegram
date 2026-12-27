# Implementation plan

- [x] Add persistent conversation snapshot and notification outbox models.
- [x] Add Alembic migration `0005_state_outbox`.
- [x] Implement conversation snapshot service.
- [x] Implement notification enqueue, leasing, retry and completion services.
- [x] Add schema and service contract tests.
- [x] Update README with scope and integration limitations.
- [ ] Integrate an aiogram BaseStorage adapter after validating the installed aiogram 3.x API in the target runtime.
- [ ] Add a supervised scheduler/worker and connect it to Telegram Bot API.
- [ ] Run migrations and concurrency/retry tests against the actual PostgreSQL deployment.
- [ ] Run Telegram end-to-end tests using a newly rotated token stored only in deployment secrets.
