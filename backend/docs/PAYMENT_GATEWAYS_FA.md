# مستندات مدیریت درگاه‌های پرداخت

## ۱. وضعیت فعلی پروژه

زیرساخت اولیه مدیریت تنظیمات درگاه پرداخت پیاده‌سازی شده است.

قابلیت‌های موجود:
- ثبت درگاه جدید
- مشاهده فهرست درگاه‌ها
- ویرایش و حذف تنظیمات
- انتخاب محیط آزمایشی (Sandbox) یا عملیاتی (Production)
- تعیین درگاه پیش‌فرض و اولویت
- رمزنگاری اطلاعات محرمانه در بک‌اند
- محدودیت دسترسی مدیریت برای مدیر و Superuser

قابلیت‌های پیاده‌سازی‌نشده:
- اتصال به ارائه‌دهنده واقعی
- تست اتصال درگاه
- ایجاد درخواست پرداخت
- Callback و تأیید سمت سرور
- ثبت پرداخت آنلاین در دفتر تراکنش‌ها

**نکته:** در حال حاضر پرداخت آنلاین عملیاتی نیست و فعال‌سازی درگاه عمداً مسدود شده است.

## ۲. ساختار فایل‌های بک‌اند

| مسیر | کاربرد |
|---|---|
| `apps/core/models.py` | مدل PaymentGateway |
| `apps/core/payment_crypto.py` | رمزنگاری اطلاعات محرمانه |
| `apps/core/views.py` | API مدیریت درگاه |
| `config/urls.py` | مسیرهای API |
| `config/settings.py` | تنظیم کلید رمزنگاری |
| `apps/core/migrations/0003_paymentgateway.py` | Migration مدل درگاه |
| `.env` | نگهداری کلید رمزنگاری |

## ۳. مدل PaymentGateway

فیلدهای اصلی:

- `provider_code`: شناسه فنی ارائه‌دهنده
- `name`: نام نمایشی درگاه
- `environment`: محیط sandbox یا production
- `credentials_encrypted`: اطلاعات محرمانه رمزنگاری‌شده
- `enabled`: وضعیت فعال‌سازی
- `is_default`: تنظیم پیش‌فرض
- `priority`: اولویت مرتب‌سازی
- `created_at`: زمان ایجاد
- `updated_at`: زمان آخرین ویرایش

ترکیب `provider_code`، `name` و `environment` باید یکتا باشد.

## ۴. API مدیریت درگاه

تمام مسیرها زیر پیشوند `/api/v1` هستند و نیازمند احراز هویت و مجوز مدیر هستند.

### دریافت فهرست درگاه‌ها

`GET /api/v1/manager/payment-gateways/`

اطلاعات عمومی تنظیمات را برمی‌گرداند.

فیلدهای مهم:
- `credentials_configured`
- `enabled`
- `is_default`
- `priority`
- `adapter_available`

مقدار واقعی کلیدها و رمزها در پاسخ API نمایش داده نمی‌شود.

### ایجاد درگاه

`POST /api/v1/manager/payment-gateways/`

نمونه درخواست:

```json
{
  "provider_code": "example-provider",
  "name": "درگاه آزمایشی",
  "environment": "sandbox",
  "credentials": {
    "merchant_id": "TEST-MERCHANT",
    "api_key": "TEST-KEY"
  },
  "is_default": true,
  "priority": 100
}
```

اطلاعات `credentials` اختیاری است و قبل از ذخیره‌سازی رمزنگاری می‌شود.

ارسال `enabled: true` در نسخه فعلی با خطای ۴۰۰ رد می‌شود.

### ویرایش تنظیمات

`PATCH /api/v1/manager/payment-gateways/<id>/`

برای حفظ کلیدهای قبلی، فیلد `credentials` را ارسال نکنید.

برای جایگزینی اطلاعات محرمانه، شیء جدید `credentials` ارسال کنید.

تغییر محیط و مدیریت پیش‌فرض‌ها در یک تراکنش دیتابیس انجام می‌شود.

### حذف تنظیمات

`DELETE /api/v1/manager/payment-gateways/<id>/`

تنظیمات درگاه را حذف می‌کند.

## ۵. سطح دسترسی

دسترسی مجاز:
- مدیر
- Superuser

دسترسی غیرمجاز:
- آرایشگر
- مشتری
- کاربر احراز هویت‌نشده

کنترل دسترسی اصلی در بک‌اند انجام می‌شود. مخفی کردن تب در فرانت‌اند جایگزین مجوز بک‌اند نیست.

## ۶. رمزنگاری اطلاعات محرمانه

کتابخانه مورد استفاده:

`cryptography`

الگوریتم:

`Fernet`

متغیر محیطی موردنیاز:

`PAYMENT_ENCRYPTION_KEY`

تولید کلید جدید:

```powershell
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

کلید تولیدشده باید در فایل `.env` بک‌اند قرار بگیرد:

```env
PAYMENT_ENCRYPTION_KEY=YOUR_GENERATED_KEY
```

نکات امنیتی:

1. کلید واقعی را در Git یا فرانت‌اند قرار ندهید.
2. فایل `.env` باید از Git مستثنا باشد.
3. از کلید در محل امن نسخه پشتیبان تهیه کنید.
4. کلید را بدون برنامه مهاجرت رمزنگاری تغییر ندهید.
5. با گم شدن کلید قبلی، اطلاعات قبلی قابل رمزگشایی نخواهند بود.
6. کلیدهای واقعی را در پیام‌ها یا محیط عمومی منتشر نکنید.

**کلید فعلی پروژه را بدون ضرورت تغییر ندهید.**

## ۷. معماری افزودن ارائه‌دهنده جدید

پس از انتخاب ارائه‌دهنده، یک آداپتور مستقل برای آن ساخته می‌شود.

مسئولیت‌های آداپتور:

- اعتبارسنجی تنظیمات
- تست اتصال
- ایجاد درخواست پرداخت
- مدیریت شناسه مرجع تراکنش
- اعتبارسنجی Callback سمت سرور
- استعلام وضعیت پرداخت از API رسمی
- مدیریت خطا و Timeout
- جلوگیری از ثبت چندباره پرداخت

نام کلاس‌ها و ساختار دقیق آداپتور پس از انتخاب ارائه‌دهنده تعیین خواهد شد.

در حال حاضر آداپتور اجرایی وجود ندارد.

## ۸. چرخه امن پرداخت در آینده

1. کاربر درخواست پرداخت ایجاد می‌کند.
2. بک‌اند مبلغ و مالکیت رزرو را اعتبارسنجی می‌کند.
3. بک‌اند درخواست را به ارائه‌دهنده ارسال می‌کند.
4. کاربر به صفحه پرداخت هدایت می‌شود.
5. ارائه‌دهنده Callback را به بک‌اند می‌فرستد.
6. بک‌اند امضا، مبلغ، شناسه و وضعیت را اعتبارسنجی می‌کند.
7. در صورت نیاز وضعیت از API رسمی استعلام می‌شود.
8. نتیجه به‌صورت اتمیک در سوابق مالی ثبت می‌شود.

**بازگشت مرورگر به صفحه موفقیت، مدرک پرداخت نیست.**

تأیید پرداخت فقط باید سمت سرور و پس از اعتبارسنجی معتبر انجام شود.

## ۹. تفکیک روش‌های پرداخت

روش‌های پرداخت باید مستقل باقی بمانند:

- رسید و انتقال کارت‌به‌کارت
- پرداخت آنلاین از طریق درگاه
- روش‌های پرداخت آینده

همه روش‌ها باید در نهایت به سوابق مالی و دفتر تراکنش مشترک متصل شوند.

بایگانی یا تغییر وضعیت رزرو نباید سوابق مالی را حذف کند.

## ۱۰. چک‌لیست انتشار عملیاتی

- [ ] انتخاب ارائه‌دهنده و بررسی مستندات رسمی
- [ ] پیاده‌سازی آداپتور اختصاصی
- [ ] تست اتصال در Sandbox
- [ ] پیاده‌سازی درخواست پرداخت
- [ ] پیاده‌سازی Callback امن
- [ ] استعلام سمت سرور
- [ ] اتصال به دفتر تراکنش مشترک
- [ ] جلوگیری از پرداخت تکراری
- [ ] تست موفقیت، شکست، لغو و Timeout
- [ ] تست سطح دسترسی نقش‌ها
- [ ] بررسی HTTPS و تنظیمات Production
- [ ] فعال‌سازی پس از تکمیل آزمون‌ها

## ۱۱. عیب‌یابی

**کلید رمزنگاری تعریف نشده است:**

مقدار `PAYMENT_ENCRYPTION_KEY` را در محیط اجرای Django بررسی کنید.

**کلید نامعتبر است:**

از کلید معتبر تولیدشده توسط Fernet استفاده کنید.

**رمزگشایی ناموفق است:**

مطمئن شوید همان کلیدی که اطلاعات با آن رمزنگاری شده، در محیط فعلی استفاده می‌شود.

**فعال‌سازی درگاه رد می‌شود:**

این رفتار عمدی است؛ آداپتور واقعی هنوز نصب و تأیید نشده است.

---

## وضعیت نهایی

زیرساخت مدیریت و ذخیره امن تنظیمات درگاه آماده توسعه مرحله بعد است.

اتصال پرداخت واقعی به انتخاب ارائه‌دهنده، پیاده‌سازی آداپتور و تکمیل آزمون‌های امنیتی وابسته است.



# ۱۲. نمونه کدهای توسعه و اتصال درگاه پرداخت

> **هشدار:** تمام کدهای این بخش الگوهای توسعه هستند. هیچ‌کدام به ارائه‌دهنده واقعی متصل نیستند و برای پرداخت عملیاتی آماده نیستند. پس از انتخاب ارائه‌دهنده باید درخواست‌ها، امضاها، پاسخ‌ها و روش تأیید دقیقاً مطابق مستندات رسمی آن پیاده‌سازی و آزمایش شوند.

## ۱۲.۱. ساختار پیشنهادی فایل‌های آداپتور

ساختار پیشنهادی برای مرحله توسعه:

```text
apps/
└── payments/
    ├── __init__.py
    ├── adapters/
    │   ├── __init__.py
    │   ├── base.py
    │   └── example.py
    ├── services.py
    ├── exceptions.py
    └── tests/
        ├── __init__.py
        └── test_adapters.py
```

این ساختار پیشنهادی است و هنوز در پروژه ایجاد نشده است.

## ۱۲.۲. قرارداد پایه آداپتور

فایل پیشنهادی: `apps/payments/adapters/base.py`

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass
class PaymentRequestResult:
    success: bool
    payment_url: Optional[str] = None
    authority: Optional[str] = None
    error: Optional[str] = None


@dataclass
class PaymentVerifyResult:
    success: bool
    reference_id: Optional[str] = None
    amount: Optional[int] = None
    error: Optional[str] = None


class BasePaymentGateway(ABC):

    def __init__(self, credentials, environment):
        self.credentials = credentials
        self.environment = environment

    @abstractmethod
    def test_connection(self):
        pass

    @abstractmethod
    def create_payment(
        self,
        amount,
        callback_url,
        description,
        idempotency_key,
    ):
        pass

    @abstractmethod
    def verify_payment(
        self,
        authority,
        expected_amount,
    ):
        pass
```

تمام ارائه‌دهندگان باید این قرارداد را پیاده‌سازی کنند.

## ۱۲.۳. نمونه آداپتور فرضی

فایل پیشنهادی: `apps/payments/adapters/example.py`

```python
from .base import (
    BasePaymentGateway,
    PaymentRequestResult,
    PaymentVerifyResult,
)


class ExamplePaymentGateway(BasePaymentGateway):

    def test_connection(self):
        # فقط بررسی وجود تنظیمات؛ اتصال واقعی نیست.
        return bool(
            self.credentials.get("merchant_id")
            and self.credentials.get("api_key")
        )

    def create_payment(
        self,
        amount,
        callback_url,
        description,
        idempotency_key,
    ):
        if amount <= 0:
            return PaymentRequestResult(
                success=False,
                error="Invalid payment amount",
            )

        # این قسمت باید با API رسمی ارائه‌دهنده جایگزین شود.
        raise NotImplementedError(
            "Example adapter cannot create real payments."
        )

    def verify_payment(self, authority, expected_amount):
        # تأیید واقعی پرداخت پیاده‌سازی نشده است.
        raise NotImplementedError(
            "Example adapter cannot verify real payments."
        )
```

این آداپتور عمداً پرداخت واقعی ایجاد یا تأیید نمی‌کند.

## ۱۲.۴. استفاده از اطلاعات محرمانه رمزنگاری‌شده

در پروژه فعلی تابع‌های زیر موجود هستند:

```python
from apps.core.payment_crypto import (
    encrypt_credentials,
    decrypt_credentials,
)
```

نمونه ذخیره‌سازی:

```python
credentials = {
    "merchant_id": "TEST-MERCHANT",
    "api_key": "TEST-KEY",
}

encrypted = encrypt_credentials(credentials)

# فقط مقدار رمزنگاری‌شده ذخیره می‌شود.
gateway.credentials_encrypted = encrypted
gateway.save()
```

نمونه بازیابی سمت سرور:

```python
from apps.core.models import PaymentGateway
from apps.core.payment_crypto import decrypt_credentials


gateway = PaymentGateway.objects.get(pk=gateway_id)

credentials = decrypt_credentials(
    gateway.credentials_encrypted
)

# اطلاعات فقط در بک‌اند استفاده شوند.
```

قواعد امنیتی:

- اطلاعات محرمانه هرگز به مرورگر ارسال نشوند.
- اطلاعات محرمانه در Log ثبت نشوند.
- کلید رمزنگاری از `.env` خوانده شود.
- اطلاعات رمزگشایی‌شده فقط در حافظه مورد استفاده قرار بگیرند.
- در صورت خطای رمزگشایی، پرداخت متوقف شود.
- رمزنگاری جایگزین HTTPS و کنترل دسترسی نیست.

## ۱۲.۵. ساخت آداپتور بر اساس تنظیمات درگاه

نمونه Factory پیشنهادی:

```python
from apps.core.models import PaymentGateway
from apps.core.payment_crypto import decrypt_credentials

from .adapters.example import ExamplePaymentGateway


ADAPTERS = {
    # فقط پس از پیاده‌سازی و تأیید آداپتور واقعی
    # نام ارائه‌دهنده به این فهرست اضافه شود.
}


def get_payment_adapter(gateway_id):

    gateway = PaymentGateway.objects.get(
        pk=gateway_id,
        enabled=True,
    )

    adapter_class = ADAPTERS.get(
        gateway.provider_code
    )

    if adapter_class is None:
        raise ValueError(
            "Payment gateway adapter is unavailable."
        )

    credentials = decrypt_credentials(
        gateway.credentials_encrypted
    )

    return adapter_class(
        credentials=credentials,
        environment=gateway.environment,
    )
```

تا قبل از ثبت آداپتور واقعی در `ADAPTERS`، هیچ درگاهی قابل استفاده نخواهد بود.

## ۱۲.۶. نمونه سرویس ایجاد درخواست پرداخت

این بخش باید در آینده در سرویس بک‌اند پیاده‌سازی شود.

نمونه منطق:

```python
from django.db import transaction


def initiate_payment(
    booking,
    gateway,
    idempotency_key,
):
    if not gateway.enabled:
        raise ValueError("Gateway is disabled.")

    if booking is None:
        raise ValueError("Booking not found.")

    if booking.total_amount <= 0:
        raise ValueError("Invalid payment amount.")

    # بررسی مجوز کاربر و وضعیت رزرو باید قبل از این مرحله انجام شود.

    adapter = get_payment_adapter(gateway.pk)

    result = adapter.create_payment(
        amount=booking.total_amount,
        callback_url="https://YOUR-DOMAIN/api/v1/payments/callback/",
        description=f"Booking #{booking.pk}",
        idempotency_key=idempotency_key,
    )

    if not result.success or not result.payment_url:
        raise ValueError("Payment request failed.")

    # ذخیره شناسه درخواست و اطلاعات مرجع باید
    # در مدل تراکنش مستقل و داخل تراکنش دیتابیس انجام شود.

    return result.payment_url
```

نکات مهم:

- مبلغ باید از دیتابیس و محاسبات معتبر بک‌اند گرفته شود.
- مبلغ ارسالی مرورگر قابل اعتماد نیست.
- مالکیت رزرو باید بررسی شود.
- شناسه درخواست پرداخت باید یکتا باشد.
- درخواست پرداخت باید قبل از هدایت کاربر ثبت شود.
- Callback باید به یک تراکنش مشخص و رزرو معتبر متصل باشد.

این نمونه به مدل تراکنش آینده وابسته است و مستقیماً قابل اجرا نیست.

## ۱۲.۷. نمونه اعتبارسنجی Callback

Callback نباید صرفاً بر اساس پارامتر موفقیت مرورگر تأیید شود.

نمونه منطق پیشنهادی:

```python
def handle_payment_callback(
    transaction_record,
    authority,
):
    if transaction_record.status == "paid":
        return transaction_record

    gateway = transaction_record.gateway

    adapter = get_payment_adapter(gateway.pk)

    result = adapter.verify_payment(
        authority=authority,
        expected_amount=transaction_record.amount,
    )

    if not result.success:
        raise ValueError("Payment verification failed.")

    if result.amount != transaction_record.amount:
        raise ValueError("Payment amount mismatch.")

    if not result.reference_id:
        raise ValueError("Missing payment reference.")

    return mark_transaction_as_paid(
        transaction_record,
        result.reference_id,
    )
```

تابع `mark_transaction_as_paid` یک تابع پیشنهادی است و هنوز در پروژه پیاده‌سازی نشده است.

در پیاده‌سازی واقعی باید موارد زیر نیز بررسی شوند:

1. تطبیق شناسه مرجع با تراکنش ثبت‌شده.
2. تطبیق مبلغ با مبلغ مورد انتظار.
3. تطبیق واحد پول.
4. بررسی وضعیت نهایی پرداخت از API رسمی.
5. بررسی اعتبار امضا یا توکن Callback در صورت نیاز ارائه‌دهنده.
6. جلوگیری از تأیید دوباره تراکنش.
7. ثبت نتیجه و سوابق مالی در یک تراکنش دیتابیس.

## ۱۲.۸. جلوگیری از ثبت دوباره پرداخت

برای جلوگیری از ثبت چندباره پرداخت، باید روی مدل تراکنش محدودیت یکتا تعریف شود.

نمونه پیشنهادی:

```python
class PaymentTransaction(models.Model):

    gateway = models.ForeignKey(
        "core.PaymentGateway",
        on_delete=models.PROTECT,
    )

    idempotency_key = models.CharField(
        max_length=100,
        unique=True,
    )

    provider_reference = models.CharField(
        max_length=150,
        null=True,
        blank=True,
    )

    amount = models.PositiveBigIntegerField()

    status = models.CharField(
        max_length=30,
        default="pending",
    )

    created_at = models.DateTimeField(
        auto_now_add=True,
    )
```

این مدل صرفاً نمونه است و هنوز در پروژه وجود ندارد. طراحی نهایی باید با مدل‌های مالی و سوابق پرداخت فعلی هماهنگ شود.

برای تأیید پرداخت نیز باید از قفل رکورد و تراکنش دیتابیس استفاده شود:

```python
from django.db import transaction
from django.db.models import F


@transaction.atomic
def confirm_payment(transaction_id, reference_id):

    payment = (
        PaymentTransaction.objects
        .select_for_update()
        .get(pk=transaction_id)
    )

    if payment.status == "paid":
        return payment

    payment.status = "paid"
    payment.provider_reference = reference_id

    payment.save(
        update_fields=[
            "status",
            "provider_reference",
        ]
    )

    return payment
```

این نمونه فقط بخشی از فرآیند است. تأیید سمت سرور و اعتبارسنجی پاسخ ارائه‌دهنده باید پیش از فراخوانی آن انجام شده باشد.

## ۱۲.۹. آزمون‌های ضروری

پس از پیاده‌سازی آداپتور واقعی، حداقل موارد زیر تست شوند:

- [ ] تنظیمات ناقص ارائه‌دهنده
- [ ] کلید محرمانه نامعتبر
- [ ] خطای اتصال به ارائه‌دهنده
- [ ] Timeout هنگام ایجاد درخواست
- [ ] درخواست پرداخت موفق
- [ ] درخواست پرداخت ناموفق
- [ ] Callback نامعتبر
- [ ] Callback تکراری
- [ ] مبلغ متفاوت از مبلغ رزرو
- [ ] شناسه مرجع تکراری
- [ ] تأیید هم‌زمان یک تراکنش
- [ ] تلاش آرایشگر برای مدیریت درگاه
- [ ] تلاش مشتری برای دسترسی به API مدیریت
- [ ] عدم نمایش اطلاعات محرمانه در پاسخ API
- [ ] عدم ثبت کلیدها در Log
- [ ] عدم حذف سوابق مالی با حذف یا بایگانی رزرو

## ۱۲.۱۰. نکته نهایی برای توسعه‌دهنده

نمونه‌های این فصل برای مشخص کردن معماری مورد انتظار نوشته شده‌اند.

هنگام انتخاب ارائه‌دهنده واقعی:

1. مستندات رسمی API بررسی شود.
2. قرارداد آداپتور با نیازهای ارائه‌دهنده تطبیق داده شود.
3. مدل تراکنش با ساختار حسابداری فعلی پروژه هماهنگ شود.
4. Callback و تأیید سمت سرور پیاده‌سازی شود.
5. تست‌های امنیتی و مالی انجام شود.
6. فقط پس از تأیید نهایی، امکان فعال‌سازی درگاه فراهم شود.

**هیچ نمونه فرضی نباید به‌عنوان پرداخت واقعی یا تأییدشده در محیط Production استفاده شود.**