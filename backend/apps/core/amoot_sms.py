
import requests
import ssl
from requests.adapters import HTTPAdapter


class _AmootTLS12Adapter(HTTPAdapter):
    def __init__(self, *args, **kwargs):
        self._ssl_context = ssl.create_default_context()
        self._ssl_context.maximum_version = ssl.TLSVersion.TLSv1_2
        super().__init__(*args, **kwargs)

    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        pool_kwargs["ssl_context"] = self._ssl_context
        return super().init_poolmanager(
            connections, maxsize, block, **pool_kwargs
        )


def _amoot_post(url, **kwargs):
    with requests.Session() as session:
        session.mount("https://", _AmootTLS12Adapter())
        return session.post(url, **kwargs)


AMOOT_REST_BASE = "https://portal.amootsms.com/rest"


class AmootSMSAPIError(Exception):
    def __init__(self, message, diagnostic_code="PROVIDER_ERROR"):
        super().__init__(message)
        self.diagnostic_code = diagnostic_code


def account_status(token):
    if not token:
        raise AmootSMSAPIError("Amoot API token is missing.")

    try:
        response = _amoot_post(
            f"{AMOOT_REST_BASE}/AccountStatus",
            data={},
            headers={"Authorization": token},
            timeout=(5, 20),
            allow_redirects=False,
        )
        if response.is_redirect:
            raise AmootSMSAPIError(
                "Amoot API returned an unexpected redirect."
            )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise AmootSMSAPIError(
            "Could not communicate with Amoot SMS."
        ) from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise AmootSMSAPIError(
            "Amoot returned an invalid response."
        ) from exc

    if not isinstance(payload, dict):
        raise AmootSMSAPIError(
            "Amoot returned an unexpected response format."
        )

    expected_fields = {"AccountName", "RemaindCredit", "ListLineNumbers"}
    if not expected_fields.intersection(payload):
        raise AmootSMSAPIError(
            "Amoot did not return valid account information."
        )

    return payload


def send_simple(token, mobile, message):
    import re
    from datetime import datetime
    from zoneinfo import ZoneInfo

    if not token:
        raise AmootSMSAPIError("Amoot API token is missing.")
    if not re.fullmatch(r"09\d{9}", mobile or ""):
        raise AmootSMSAPIError("Invalid recipient mobile number.")
    if not message or len(message) > 500:
        raise AmootSMSAPIError("Invalid SMS message.")

    send_time = datetime.now(
        ZoneInfo("Asia/Tehran")
    ).isoformat(timespec="seconds")

    try:
        response = _amoot_post(
            f"{AMOOT_REST_BASE}/SendSimple",
            data={
                "SendDateTime": send_time,
                "SMSMessageText": message,
                "LineNumber": "public",
                "Mobiles": mobile,
            },
            headers={"Authorization": token},
            timeout=(5, 25),
            allow_redirects=False,
        )
        if response.is_redirect:
            raise AmootSMSAPIError(
                "Amoot API returned an unexpected redirect.",
                "UNEXPECTED_REDIRECT",
            )
        response.raise_for_status()
    except requests.HTTPError as exc:
        http_status = (
            exc.response.status_code if exc.response is not None else 0
        )
        raise AmootSMSAPIError(
            "Amoot rejected the SMS request.",
            f"HTTP_{http_status}",
        ) from exc
    except requests.RequestException as exc:
        raise AmootSMSAPIError(
            "Could not send SMS through Amoot.",
            "NETWORK_ERROR",
        ) from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise AmootSMSAPIError(
            "Amoot returned an invalid send response.",
            "INVALID_JSON",
        ) from exc

    if not isinstance(payload, dict):
        raise AmootSMSAPIError(
            "Amoot returned an unexpected send response.",
            "INVALID_RESPONSE",
        )

    if payload.get("Status") == "FromDateTimeIsAfterThanToDateTime":
        raise AmootSMSAPIError(
            "SMS sending is outside the provider's allowed time window.",
            "OUTSIDE_ALLOWED_SEND_HOURS",
        )

    if "Data" not in payload:
        raise AmootSMSAPIError(
            "Amoot response has no Data field.",
            "MISSING_DATA",
        )

    results = payload["Data"]
    if not isinstance(results, list):
        raise AmootSMSAPIError(
            "Amoot Data field is not a list.",
            "DATA_NOT_LIST",
        )
    if not results:
        raise AmootSMSAPIError(
            "Amoot returned an empty Data list.",
            "EMPTY_DATA",
        )
    if not isinstance(results[0], dict):
        raise AmootSMSAPIError(
            "Amoot first result is not an object.",
            "RESULT_NOT_OBJECT",
        )

    result = results[0]
    if not all(
        key in result for key in ("Status", "MessageID", "Mobile")
    ):
        raise AmootSMSAPIError(
            "Amoot returned an incomplete SMS result.",
            "INCOMPLETE_RESULT",
        )

    return result


def _delivery_request(token, endpoint, data):
    if not token:
        raise AmootSMSAPIError("Amoot API token is missing.")

    try:
        response = _amoot_post(
            f"{AMOOT_REST_BASE}/{endpoint}",
            data=data,
            headers={"Authorization": token},
            timeout=(5, 25),
            allow_redirects=False,
        )
        if response.is_redirect:
            raise AmootSMSAPIError(
                "Amoot API returned an unexpected redirect.",
                "UNEXPECTED_REDIRECT",
            )
        response.raise_for_status()
    except requests.HTTPError as exc:
        http_status = (
            exc.response.status_code if exc.response is not None else 0
        )
        raise AmootSMSAPIError(
            "Amoot rejected the delivery report request.",
            f"HTTP_{http_status}",
        ) from exc
    except requests.RequestException as exc:
        raise AmootSMSAPIError(
            "Could not retrieve the SMS delivery report.",
            "NETWORK_ERROR",
        ) from exc

    try:
        payload = response.json()
    except ValueError as exc:
        raise AmootSMSAPIError(
            "Amoot returned an invalid delivery response.",
            "INVALID_JSON",
        ) from exc

    if not isinstance(payload, (dict, list)):
        raise AmootSMSAPIError(
            "Amoot returned an unexpected delivery response.",
            "INVALID_RESPONSE",
        )

    return payload


def _validate_message_id(message_id):
    if isinstance(message_id, bool):
        raise AmootSMSAPIError(
            "Invalid SMS message ID.", "INVALID_MESSAGE_ID"
        )

    try:
        value = int(message_id)
    except (TypeError, ValueError):
        raise AmootSMSAPIError(
            "Invalid SMS message ID.", "INVALID_MESSAGE_ID"
        )

    if (
        str(value) != str(message_id).strip()
        or value <= 0
        or value > 9223372036854775807
    ):
        raise AmootSMSAPIError(
            "Invalid SMS message ID.", "INVALID_MESSAGE_ID"
        )

    return value


def get_delivery(token, message_id):
    message_id = _validate_message_id(message_id)
    return _delivery_request(
        token,
        "GetDelivery",
        {"MessageID": str(message_id)},
    )


def get_deliveries(token, message_ids):
    if not isinstance(message_ids, (list, tuple)) or not message_ids:
        raise AmootSMSAPIError(
            "At least one SMS message ID is required.",
            "INVALID_MESSAGE_IDS",
        )

    validated_ids = [
        _validate_message_id(item) for item in message_ids
    ]

    return _delivery_request(
        token,
        "GetDeliveries",
        {"ListMessageID": ",".join(
            str(item) for item in validated_ids
        )},
    )
