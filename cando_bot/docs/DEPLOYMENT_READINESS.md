# آمادگی استقرار CANDO v6

## معماری اجرای صحیح

این نسخه با Telegram Long Polling اجرا می‌شود؛ پس باید به‌صورت یک فرایند Worker/Container همیشه‌فعال اجرا شود. سرویس وب رایگان Render که پس از بی‌درخواستی به خواب می‌رود، میزبان مناسبی برای اجرای دائمی این نسخه نیست. تغییر Start Command به‌تنهایی این محدودیت را برطرف نمی‌کند.

## فایل‌های آماده‌شده

- `requirements.txt`: وابستگی‌های زمان اجرا.
- `Dockerfile`: ساخت image با Python 3.12 و اجرای migration قبل از polling.
- `Procfile`: فرمان worker برای میزبان‌های پشتیبان فرایند دائمی.
- `docker-compose.yml`: اجرای محلی PostgreSQL و بات با restart policy و health check دیتابیس.

## راه‌اندازی محلی

1. `.env.example` را به `.env` کپی کنید.
2. توکن تازه را فقط در `.env` قرار دهید؛ توکن افشاشده قبلی باید در BotFather باطل شده باشد.
3. `docker compose up --build -d` را اجرا کنید.
4. گزارش اجرا: `docker compose logs -f bot`.

در Docker Compose، آدرس دیتابیس به‌صورت خودکار روی میزبان داخلی `db` تنظیم می‌شود. برای اجرای مستقیم روی سیستم میزبان (بدون کانتینر بات)، مقدار `localhost` در `.env.example` مناسب است.

## الزامات میزبان عملیاتی

- Worker یا container باید بدون sleep و به‌صورت پیوسته روشن بماند.
- PostgreSQL باید پایدار، قابل دسترس و دارای backup باشد.
- `BOT_TOKEN`, `DATABASE_URL`, `ADMIN_TELEGRAM_IDS`, `REQUIRED_CHANNEL_ID`, `REQUIRED_CHANNEL_URL` فقط در secret/environment میزبان تنظیم شوند.
- پس از تنظیم متغیرها، migration اجرا و سپس smoke test تلگرام انجام شود.
- قبل از واردسازی، از دیتابیس backup گرفته شود. فایل‌های Excel حاوی اطلاعات شخصی نباید در Git یا image قرار گیرند.

## وضعیت آزمون

آزمون‌های pytest و compileall محلی هستند و به‌تنهایی اتصال واقعی به Telegram یا PostgreSQL را اثبات نمی‌کنند. تست‌های وابسته به فایل‌های اصلی Excel در صورت نبود فایل منبع skip می‌شوند.
