# CANDO legacy student import and account linking

## Separation of import data and live accounts

Legacy workbook rows are stored in `imported_students`. They are not automatically converted into `users` or `student_profiles`, and importing a workbook must never invent a Telegram ID.

The workbook remains the source of legacy fields. Fields that do not map to the current `StudentProfile` schema remain in the imported row's `raw_data` and other imported columns.

## Manager review

1. A manager runs `/imported_students [page]` to inspect unlinked rows.
2. The list shows the imported-row ID, source row number, name, whether a national code is present, and only the last four digits of the mobile number.
3. The manager independently confirms the learner's Telegram account. The learner must have started the bot so a `users` record exists.
4. Only after that verification, the manager runs `/imported_link <imported_student_id> <telegram_id>`.

## Linking safeguards

- Both the Telegram handler and service require administrator permission.
- The imported row and target Telegram user are locked during linking.
- A row already linked cannot be linked again.
- A Telegram user with an existing student profile or another imported-row link is rejected.
- Full name and student mobile must be present; mobile must normalize to the Iranian `09xxxxxxxxx` format.
- A present national code must contain ten digits. If it already exists on another student profile, linking stops for manual review.
- Shared mobile numbers are not used as identity keys because family members may share one number.
- The created profile is linked to the explicitly selected Telegram user. An audit event records source file/sheet/row and internal IDs without copying personal data.
- The imported row is retained; no imported workbook row is deleted or merged.

## Release and data safety

Migration `0011_imported_student_links` adds nullable link metadata only; it does not backfill or create student profiles. The manager commands become available only after this migration is deployed.

No workbook import, imported-row linking, or live student-profile creation is performed by this code change. Production migration and data operations remain separate release steps requiring explicit approval.
