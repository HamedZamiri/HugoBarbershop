from datetime import datetime, timedelta
from io import BytesIO

from PIL import Image, UnidentifiedImageError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.catalog.models import Service
from apps.scheduling.models import BusinessHours, BlockedPeriod
from .models import Appointment, BookingHold, BookingPaymentAttempt
from .serializers import (
    AppointmentCreateSerializer, AppointmentSerializer, AppointmentCancelSerializer,
    BookingReceiptSubmitSerializer, BookingPaymentAttemptSerializer, BookingPaymentReviewSerializer,
    ManagerAppointmentSerializer, ManagerAppointmentActionSerializer, ManagerCancellationReasonSerializer,
    ManualAppointmentCreateSerializer,
)
from .services import (
    create_appointment, ACTIVE_STATUSES, cancel_customer_appointment,
    cancel_manager_appointment, submit_booking_receipt, review_booking_payment,
    approve_appointment, reject_appointment, create_manual_appointment,
)
from .permissions import IsManager, IsCustomer, is_manager_user

class PublicBarberListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        from apps.accounts.models import User

        barbers = User.objects.filter(
            role=User.Role.BARBER,
            is_active=True,
        ).order_by("first_name", "last_name", "id")

        return Response([
            {
                "id": barber.pk,
                "name": barber.get_full_name().strip() or f"آرایشگر {barber.pk}",
                "image_url": request.build_absolute_uri(barber.profile_image.url) if barber.profile_image else None,
            }
            for barber in barbers
        ])

class AvailabilityView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        from django.db.models import Q
        from apps.accounts.models import User

        day = request.query_params.get("date")
        service_id = request.query_params.get("service_id")
        barber_id = request.query_params.get("barber_id")

        if not day or not service_id or not barber_id:
            return Response({"detail": "date, service_id and barber_id are required."}, status=400)

        try:
            date = datetime.strptime(day, "%Y-%m-%d").date()
            service = Service.objects.get(pk=service_id, is_active=True)
            barber = User.objects.get(pk=barber_id, role=User.Role.BARBER, is_active=True)
        except (ValueError, Service.DoesNotExist, User.DoesNotExist):
            return Response({"detail": "Invalid date, service or barber."}, status=400)

        weekday = date.weekday()
        hours = BusinessHours.objects.filter(weekday=weekday, is_open=True).first()
        if not hours or not hours.opens_at or not hours.closes_at:
            return Response({"date": day, "slots": []})

        tz = timezone.get_current_timezone()
        cursor = timezone.make_aware(datetime.combine(date, hours.opens_at), tz)
        closing = timezone.make_aware(datetime.combine(date, hours.closes_at), tz)

        busy = list(
            Appointment.objects.filter(
                Q(barber=barber) | Q(barber__isnull=True),
                status__in=ACTIVE_STATUSES,
                starts_at__lt=closing,
                ends_at__gt=cursor,
            ).values_list("starts_at", "ends_at")
        )
        busy += list(
            BookingHold.objects.filter(
                expires_at__gt=timezone.now(),
                starts_at__lt=closing,
                ends_at__gt=cursor,
            ).values_list("starts_at", "ends_at")
        )
        busy += list(
            BlockedPeriod.objects.filter(
                starts_at__lt=closing,
                ends_at__gt=cursor,
            ).values_list("starts_at", "ends_at")
        )

        slots, step = [], timedelta(minutes=15)
        duration = timedelta(minutes=service.duration_minutes)
        while cursor + duration <= closing:
            end = cursor + duration
            in_break = bool(
                hours.break_starts_at and hours.break_ends_at
                and cursor.time() < hours.break_ends_at
                and end.time() > hours.break_starts_at
            )
            available = not in_break and not any(
                start < end and finish > cursor for start, finish in busy
            )
            if available and cursor > timezone.now():
                slots.append({
                    "starts_at": cursor.isoformat(),
                    "ends_at": end.isoformat(),
                })
            cursor += step

        return Response({
            "date": day,
            "service_duration_minutes": service.duration_minutes,
            "slots": slots,
        })

class AppointmentCreateView(APIView):
    permission_classes = [IsAuthenticated, IsCustomer]
    def post(self, request):
        s = AppointmentCreateSerializer(data=request.data); s.is_valid(raise_exception=True)
        from apps.accounts.models import User
        try:
            service = Service.objects.get(pk=s.validated_data["service_id"], is_active=True)
            barber = User.objects.get(pk=s.validated_data["barber_id"], role=User.Role.BARBER, is_active=True)
            appointment = create_appointment(
                customer=request.user, service=service, barber=barber,
                starts_at=s.validated_data["starts_at"],
                customer_note=s.validated_data.get("customer_note", ""),
                payment_method=s.validated_data["payment_method"],
                payment_option=s.validated_data.get("payment_option", "full"),
            )
        except (Service.DoesNotExist, User.DoesNotExist):
            return Response({"detail": "خدمت انتخاب‌شده معتبر نیست."}, status=400)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=409)
        return Response(AppointmentSerializer(appointment).data, status=201)

class MyAppointmentsView(APIView):
    permission_classes = [IsAuthenticated, IsCustomer]
    def get(self, request):
        qs = Appointment.objects.select_related("barber", "service").filter(customer=request.user)
        return Response(AppointmentSerializer(qs, many=True).data)

class CustomerCancelAppointmentView(APIView):
    permission_classes = [IsAuthenticated, IsCustomer]
    def post(self, request, pk):
        try:
            appointment = cancel_customer_appointment(appointment_id=pk, customer=request.user)
        except LookupError as exc:
            return Response({"detail": str(exc)}, status=404)
        except PermissionError as exc:
            return Response({"detail": str(exc)}, status=403)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=409)
        return Response(AppointmentSerializer(appointment).data)

class ManagerCancelAppointmentView(APIView):
    permission_classes = [IsManager]
    def post(self, request, pk):
        serializer = AppointmentCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            appointment = cancel_manager_appointment(
                appointment_id=pk, manager=request.user,
                reason=serializer.validated_data.get("reason", ""),
            )
        except LookupError as exc:
            return Response({"detail": str(exc)}, status=404)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=409)
        return Response(AppointmentSerializer(appointment).data)



class ManagerAppointmentsView(APIView):
    permission_classes = [IsManager]

    def get(self, request):
        queryset = Appointment.objects.select_related("customer", "service", "barber").prefetch_related("payment_attempts").all()
        status_filter = request.query_params.get("status")
        payment_filter = request.query_params.get("payment_status")
        search = (request.query_params.get("search") or "").strip()
        if status_filter in dict(Appointment.Status.choices):
            queryset = queryset.filter(status=status_filter)
        if payment_filter in dict(Appointment.PaymentStatus.choices):
            queryset = queryset.filter(payment_status=payment_filter)
        if search:
            from django.db.models import Q
            search_query = (
                Q(customer__phone__icontains=search)
                | Q(customer__first_name__icontains=search)
                | Q(customer__last_name__icontains=search)
                | Q(service_name_snapshot__icontains=search)
            )
            if search.isdigit():
                search_query |= Q(pk=int(search))
            queryset = queryset.filter(search_query)
        return Response(ManagerAppointmentSerializer(queryset, many=True).data)



class ProfileStatsView(APIView):
    permission_classes = [IsManager]

    def get(self, request):
        from django.db.models import Sum, F
        from apps.accounts.models import User

        is_manager = request.user.is_superuser or request.user.role == User.Role.MANAGER
        appointments = Appointment.objects.all()

        if not is_manager:
            appointments = appointments.filter(barber=request.user)

        paid = appointments.filter(
            payment_status__in=[
                Appointment.PaymentStatus.PAID,
                Appointment.PaymentStatus.REFUNDED,
            ]
        )


        data = {
            "total_appointments": appointments.count(),
            "completed_appointments": appointments.filter(
                status=Appointment.Status.COMPLETED
            ).count(),
            "customer_count": appointments.values("customer_id").distinct().count(),
            "net_revenue": paid.aggregate(
                total=Sum(F("amount_paid") - F("amount_refunded"))
            )["total"] or 0,
            "recent_appointments": ManagerAppointmentSerializer(
                appointments.select_related("customer", "service", "barber")
                .order_by("-created_at")[:5],
                many=True,
            ).data,
        }

        if is_manager:
            data["active_barbers"] = User.objects.filter(
                role=User.Role.BARBER, is_active=True
            ).count()

        return Response(data)

class ManagerCancellationReasonView(APIView):
    permission_classes = [IsManager]

    def patch(self, request, pk):
        appointment = get_object_or_404(Appointment, pk=pk)
        if appointment.status != Appointment.Status.CANCELLED:
            return Response({"detail": "فقط دلیل نوبت لغوشده قابل ویرایش است."}, status=409)
        serializer = ManagerCancellationReasonSerializer(
            appointment, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(ManagerAppointmentSerializer(appointment).data)

class ManagerManualAppointmentCreateView(APIView):
    permission_classes = [IsManager]

    def post(self, request):
        serializer = ManualAppointmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        from apps.accounts.models import User

        customer = User.objects.filter(
            pk=data["customer_id"],
            role=User.Role.CUSTOMER,
            is_active=True,
        ).first()

        if customer is None:
            return Response(
                {"detail": "مشتری فعال موردنظر پیدا نشد."},
                status=404,
            )

        service = Service.objects.filter(
            pk=data["service_id"],
            is_active=True,
        ).first()

        if service is None:
            return Response(
                {"detail": "خدمت فعال موردنظر پیدا نشد."},
                status=404,
            )

        try:
            appointment = create_manual_appointment(
                customer=customer,
                service=service,
                starts_at=data["starts_at"],
                created_by=request.user,
                payment_method=data["payment_method"],
                customer_note=data.get("customer_note", ""),
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=409)

        appointment = Appointment.objects.select_related(
            "customer", "service"
        ).prefetch_related("payment_attempts").get(pk=appointment.pk)

        return Response(
            ManagerAppointmentSerializer(appointment).data,
            status=201,
        )


class ManagerAppointmentActionView(APIView):
    permission_classes = [IsManager]

    def post(self, request, pk):
        serializer = ManagerAppointmentActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = serializer.validated_data["action"]
        reason = serializer.validated_data.get("reason", "")
        try:
            if action == "approve":
                appointment = approve_appointment(appointment_id=pk, manager=request.user)
            elif action == "reject":
                appointment = reject_appointment(appointment_id=pk, manager=request.user, reason=reason)
            else:
                appointment = cancel_manager_appointment(appointment_id=pk, manager=request.user, reason=reason)
        except Appointment.DoesNotExist:
            return Response({"detail": "نوبت موردنظر پیدا نشد."}, status=404)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=409)
        appointment = Appointment.objects.select_related("customer", "service", "barber").prefetch_related("payment_attempts").get(pk=appointment.pk)
        return Response(ManagerAppointmentSerializer(appointment).data)

class BookingReceiptSubmitView(APIView):
    permission_classes = [IsAuthenticated, IsCustomer]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request, pk):
        serializer = BookingReceiptSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            attempt = submit_booking_receipt(
                appointment_id=pk, customer=request.user,
                receipt=serializer.validated_data["receipt"],
            )
        except LookupError as exc:
            return Response({"detail": str(exc)}, status=404)
        except TimeoutError as exc:
            return Response({"detail": str(exc)}, status=409)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=409)
        return Response({
            "detail": "رسید پرداخت با موفقیت ثبت شد و در انتظار بررسی مدیر است.",
            "attempt": BookingPaymentAttemptSerializer(attempt).data,
        }, status=201)


class BookingPaymentReceiptView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        queryset = BookingPaymentAttempt.objects.select_related("appointment", "appointment__customer")
        if not is_manager_user(request.user):
            queryset = queryset.filter(appointment__customer=request.user)
        attempt = get_object_or_404(queryset, pk=pk)
        if not attempt.receipt:
            raise Http404("رسید موجود نیست.")
        if attempt.status in (BookingPaymentAttempt.Status.APPROVED, BookingPaymentAttempt.Status.REJECTED):
            if not attempt.reviewed_at or attempt.reviewed_at <= timezone.now() - timedelta(days=7):
                raise Http404("مهلت نمایش رسید به پایان رسیده است.")
        try:
            with attempt.receipt.open("rb") as f:
                content = f.read()
            image = Image.open(BytesIO(content))
            image_format = image.format
            image.verify()
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
            raise Http404("فایل رسید معتبر یا قابل دسترسی نیست.")
        content_type = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}.get(image_format)
        if not content_type:
            raise Http404("فرمت رسید پشتیبانی نمی‌شود.")
        response = FileResponse(BytesIO(content), content_type=content_type)
        response["Content-Disposition"] = "inline"
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class ManagerBookingPaymentsView(APIView):
    permission_classes = [IsManager]

    def get(self, request):
        queryset = BookingPaymentAttempt.objects.select_related(
            "appointment", "appointment__customer", "reviewed_by"
        ).all()
        status_filter = request.query_params.get("status")
        if status_filter in dict(BookingPaymentAttempt.Status.choices):
            queryset = queryset.filter(status=status_filter)
        return Response(BookingPaymentAttemptSerializer(queryset, many=True).data)


class ManagerBookingPaymentReviewView(APIView):
    permission_classes = [IsManager]

    def post(self, request, pk):
        serializer = BookingPaymentReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            attempt = review_booking_payment(
                attempt_id=pk, reviewer=request.user,
                action=serializer.validated_data["action"],
                rejection_reason=serializer.validated_data.get("rejection_reason", ""),
            )
        except BookingPaymentAttempt.DoesNotExist:
            return Response({"detail": "رسید پرداخت پیدا نشد."}, status=404)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=409)
        return Response({
            "detail": "رسید تأیید شد؛ پرداخت نوبت ثبت شد." if attempt.status == BookingPaymentAttempt.Status.APPROVED else "رسید رد شد.",
            "attempt": BookingPaymentAttemptSerializer(attempt).data,
        })
