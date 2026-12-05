
import re

DIGITS = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)


def normalize_iran_phone(value):
    value = str(value or "").translate(DIGITS).strip()
    value = re.sub(r"[\s\-]", "", value)

    if not re.fullmatch(r"09\d{9}", value):
        raise ValueError("شماره موبایل باید ۱۱ رقم و با 09 شروع شود.")

    return value
