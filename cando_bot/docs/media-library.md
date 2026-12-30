# CANDO media library

The bot stores Telegram `file_id` and `file_unique_id` metadata rather than binary media in PostgreSQL. Assets are reusable and can be attached independently to operational courses or brand-level products.

## Admin commands

- `/media_add course COURSE_ID [sample|cover|gallery|promo|lesson] [public|enrolled|paid]`
- `/media_add product PRODUCT_ID [sample|cover|gallery|promo|lesson] [public|enrolled|paid]`

After the command, send one photo, video, audio file, voice message, video note, or document. Add the title/description in the Telegram caption. The association order is appended automatically.

- `/media_list course COURSE_ID` or `/media_list product PRODUCT_ID`
- `/media_off course|product ASSOCIATION_ID` — soft-deactivates the association; it never deletes the asset or original Telegram file.

## Learner commands

- `/course_media COURSE_ID` and `/product_media PRODUCT_ID` deliver public sample assets.
- `/my_learning` delivers public resources plus resources unlocked by a confirmed/completed course enrollment or a paid/fulfilled independent product order. Course resources marked `paid` additionally require verified payments covering the course invoice.

## Access levels

- `public`: visible in sample previews.
- `enrolled`: available to learners with a confirmed/completed enrollment or a paid product order.
- `paid`: available after verified course invoice payment, or a paid/fulfilled product order.

The three new tables use PostgreSQL RLS. The bot accesses them server-side through its database connection; no permissive anon/authenticated policies are created. Historical associations are retained through soft deactivation.

CandoPack remains an independent product. Telegram delivery of a file does not replace the physical 32GB flash drive or promise permanent offline playback; product fulfillment remains a separate order/fulfillment process.


The admin dashboard includes a «مدیریت رسانه و محتوای آموزشی» shortcut that displays the command guide. Association IDs are scoped by target kind; always specify `course` or `product` when deactivating one.
