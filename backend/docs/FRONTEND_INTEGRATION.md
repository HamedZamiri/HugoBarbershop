# Customer V3 frontend integration

The static customer frontend uses the Django REST API under `/api/v1/`.

## Authentication

- `POST /auth/login/` accepts `{phone, password, session_cookie: true}`.
- `POST /auth/otp/request/` accepts `{phone, purpose: "registration" | "password_reset"}`.
- Registration is finalized by `POST /auth/register/` with `{phone, code, first_name, last_name, password, session_cookie: true}`.
- Password reset is finalized by `POST /auth/password/reset/` with `{phone, code, new_password}`.
- Google sign-in uses `POST /auth/google/` with `{credential, session_cookie: true}`.
- `POST /auth/customer/refresh/` reads the HttpOnly refresh cookie and returns a short-lived access token.
- `POST /auth/customer/logout/` blacklists the refresh token and clears the cookie.
- `GET/PATCH /auth/me/` reads or updates `first_name` and `last_name`.

For customer browser sessions, refresh tokens are stored in an HttpOnly, SameSite=Strict cookie. Refresh/logout requests also validate the browser Origin against the same-origin host or `CORS_ALLOWED_ORIGINS`; add the exact production frontend origin to that setting when the API is hosted on a separate subdomain. The frontend keeps the access token in memory only and obtains a new access token from the refresh endpoint after a page load. Existing manager/barber clients retain the legacy JSON `refresh` response unless they request the customer cookie session.

## Booking

- `GET /services/` and `GET /barbers/` provide active choices.
- `GET /settings/public/` provides timezone, booking mode, deposit mode and gateway availability.
- `GET /availability/?date=YYYY-MM-DD&service_id=<id>&barber_id=<id>` returns live slots. The date is Gregorian and the returned timestamps are timezone-aware.
- `POST /appointments/` accepts `service_id`, `barber_id`, `starts_at`, `customer_note`, `payment_method` (`wallet` or `card_transfer`) and `payment_option` (`full` or `deposit`).
- `GET /appointments/mine/` returns the authenticated customer's bookings.
- `POST /appointments/<id>/cancel/` requests cancellation, subject to backend business rules.
- For card transfer, submit the receipt with multipart field `receipt` to `POST /appointments/<id>/payment/receipt/`.

The frontend intentionally does not offer gateway payment because `gateway_enabled` is false and the booking service rejects gateway payments. Wallet payment requires sufficient balance. Card-transfer bookings remain pending until the receipt is reviewed by staff.

## Wallet

- `GET /wallet/` returns balance and currency.
- `GET /wallet/transactions/` returns paginated transactions.
- `GET /wallet/topups/mine/` returns the customer's top-up requests.
- `POST /wallet/topups/` accepts multipart fields `amount` and `receipt` to request a card-transfer top-up.

## Local development

Serve `frontend/` from `http://localhost:5500` or `http://127.0.0.1:5500`, run Django on port 8000, and ensure the corresponding frontend origin is in `CORS_ALLOWED_ORIGINS`. `frontend/js/config.js` uses the same hostname as the frontend for the local API base.

Set `window.HUGO_CONFIG.googleClientId` in `frontend/js/config.js` and `GOOGLE_CLIENT_ID` in the backend environment to the same Google OAuth Web client ID to enable Google sign-in. Configure the authorized JavaScript origin in Google Cloud Console.

## Production blockers

The OTP endpoint deliberately returns HTTP 503 outside DEBUG until an approved SMS provider/template and production credentials are configured. Do not enable `OTP_DEBUG_SHOW_CODE` in production. The Google button remains hidden until a client ID is configured. Gateway payment remains unavailable until a real gateway integration is configured and tested.
