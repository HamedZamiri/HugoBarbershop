# Business rules and implementation notes

- Single salon deployment; one primary manager/barber workflow.
- Appointment intervals use each service's `duration_minutes`, not fixed slot IDs.
- A booking is accepted only if the full interval is free.
- `pending` and `confirmed` appointments reserve time.
- Temporary booking holds are expired and cleaned when booking checks run; scheduled cleanup should be added in deployment.
- `BOOKING_MODE=approval` means manager approval; `instant` confirms immediately.
- Deposit behavior is configurable. Default is disabled until the owner chooses a policy. Payment and appointment states must remain separate.
- Times are timezone-aware; configure `Asia/Tehran`. Store timestamps with timezone support. Convert dates for display in the frontend (Jalali calendar).
- Customer mobile format is validated as Iranian mobile and normalized to `+98`.
- PostgreSQL is required for production concurrency guarantees. The initial service uses a transaction-scoped PostgreSQL advisory lock per calendar day.
- Reschedule cutoff defaults to 3 hours as a configurable policy, but the rescheduling endpoint is not part of phase 1.
