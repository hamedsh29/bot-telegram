# CANDO finance workflows

All amounts are integer IRR. Course tuition invoices and independent CandoPack orders remain separate invoice sources.

## Course tuition

1. A learner submits a course registration request.
2. A manager confirms the enrollment through the admin enrollment review flow.
3. A manager issues the course invoice with `/course_invoice <enrollment_id>`.
4. The command is idempotent per enrollment: rerunning it returns the existing invoice instead of creating a duplicate.
5. The learner submits a transfer declaration with `/pay_invoice <invoice_number> <amount_irr> [tracking_code]` and may attach an image/PDF receipt.

Only confirmed/completed enrollments accept payment declarations. The invoice amount is snapshotted from the course price at issue time.

## Independent CandoPack orders

The learner creates an independent order with `/buy_pack <quantity>`. The order has its own invoice and does not create a course enrollment. Payment is submitted with the same `/pay_invoice` command.

## Manager payment review

- `/payments` lists pending payments for both course invoices and independent product orders.
- `/payment_decide <payment_id> verified` verifies a pending payment.
- `/payment_decide <payment_id> rejected [reason]` rejects it.
- Legacy aliases `/pack_payments` and `/pack_payment_decide` remain supported.
- `/payment_refund <payment_id> [reason]` records a full refund after the money has actually been returned outside the bot. It is manager-only, accepts only a verified payment, locks the payment and invoice, and writes an audit record. It does not initiate or transfer money. A refunded payment no longer reduces the invoice's outstanding balance in financial reports. If a product order was marked paid but has not been fulfilled, its status returns to awaiting payment when the remaining verified payments no longer cover the invoice; already fulfilled orders are not automatically reversed. Course enrollment status is unchanged.

Payment submission locks the invoice while checking the outstanding amount. Review serializes decisions on the invoice row and prevents verified totals from exceeding the invoice amount. Only verified payments reduce the outstanding balance; pending payments are shown separately.

## Scope and safety

- Payment review and course invoice issuance are manager-only at both handler and service boundaries.
- Payment receipts are stored as Telegram file identifiers; the bot does not process bank credentials.
- Course invoices are issued explicitly by a manager after enrollment confirmation; registration alone does not create an invoice or assert payment.
- This workflow records manual transfers and manager review; it is not an online payment gateway.
- No production migration or live financial data mutation is performed by this change set.
