# Hugo Barbershop — Backend Phase 1

Django + DRF backend starter for the single-salon website.

## Run locally
1. Python 3.11+ recommended.
2. `python -m venv .venv` then activate it.
3. `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and configure PostgreSQL (SQLite fallback is only for local smoke testing).
5. `python manage.py makemigrations accounts catalog scheduling bookings core`
6. `python manage.py migrate`
7. `python manage.py createsuperuser` (use an Iranian mobile number).
8. `python manage.py runserver`

Create services, weekly business hours and a SiteSettings row in Django admin (admin registrations are added in the next phase; alternatively use Django shell for now).

## Important
This is phase 1 foundation, not yet production complete. SMS gateway, manager APIs, admin workflows, receipt upload/payment verification, rescheduling, reminders, audit logs, rate limiting and migration/import of real `hugo.db` records are phase 2/3 tasks. Do not deploy publicly until those are completed and security settings are reviewed.


## لغو نوبت (افزوده‌شده)
- مشتری می‌تواند نوبت خودش را تا حداقل ۳ ساعت پیش از شروع لغو کند (دقیقاً ۳ ساعت هم مجاز است).
- مدیر/آرایشگر از API مدیر یا Action پنل Django می‌تواند نوبت فعال را بدون محدودیت زمانی لغو کند.
- برای اعمال تغییرات دیتابیس فقط اجرا کنید: `python manage.py migrate`
- جزئیات API در `docs/CANCELLATION_API.md` است.
