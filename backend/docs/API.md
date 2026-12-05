# Hugo Barbershop API (v1)

Base URL: `/api/v1/` — JSON; timestamps are ISO-8601 with timezone offset. Server timezone: `Asia/Tehran`.

## Authentication
- `POST auth/login/` — `{ "phone": "0912...", "password": "..." }` → access/refresh JWT.
- `POST auth/otp/request/` — `{ "phone": "09..." }`. SMS delivery adapter must be configured for production.
- `POST auth/otp/verify/` — `{ "phone": "...", "code": "123456" }` → JWT.
- `POST auth/refresh/` — `{ "refresh": "..." }`
- `GET auth/me/` — Bearer access token.

Phone numbers are normalized to `+989xxxxxxxxx`. Persian and Arabic numerals are accepted.

## Public data
- `GET services/` → active services with `id`, `name`, `description`, `price` (Rial), `duration_minutes`.
- `GET settings/public/` → salon name, timezone, booking/deposit modes.
- `GET availability/?date=2026-11-20&service_id=1` → available start/end intervals. Date parameter is Gregorian `YYYY-MM-DD`; frontend may display Jalali and convert the selected date before requesting.

## Appointments
- `POST appointments/` (authenticated): `{ "service_id": 1, "starts_at": "2026-11-20T14:00:00+03:30", "customer_note": "" }`
- `GET appointments/mine/` (authenticated): current customer's appointments.

Statuses: `pending`, `confirmed`, `rejected`, `cancelled`, `completed`, `no_show`.
Pending appointments reserve the interval, just like confirmed appointments.

## Manager endpoints
Manager dashboard, service management, schedule editing, appointment approval/rejection, payment receipts, notifications and audit endpoints are the next implementation phase. Do not expose Django admin as the public manager UI.
