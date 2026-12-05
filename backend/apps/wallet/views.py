from datetime import timedelta
from io import BytesIO

from PIL import Image, UnidentifiedImageError
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.pagination import PageNumberPagination

from apps.bookings.permissions import IsManager, IsCustomer, is_manager_user
from .models import Wallet, WalletTopUpRequest
from .serializers import (
    WalletTopUpRequestCreateSerializer,
    WalletTopUpRequestListSerializer,
    WalletTransactionSerializer,
    ManagerTopUpRequestSerializer,
    TopUpReviewSerializer,
)
from .services import approve_topup_request, reject_topup_request


class WalletSummaryView(APIView):
    permission_classes = [IsAuthenticated, IsCustomer]

    def get(self, request):
        wallet, _ = Wallet.objects.get_or_create(user=request.user)
        return Response({
            "balance": wallet.balance,
            "currency": "تومان",
        })


class WalletTransactionsView(APIView):
    permission_classes = [IsAuthenticated, IsCustomer]

    def get(self, request):
        wallet, _ = Wallet.objects.get_or_create(user=request.user)
        queryset = wallet.transactions.all().order_by("-created_at")
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            WalletTransactionSerializer(page, many=True).data
        )


class MyTopUpRequestsView(APIView):
    permission_classes = [IsAuthenticated, IsCustomer]

    def get(self, request):
        queryset = WalletTopUpRequest.objects.filter(user=request.user)
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            WalletTopUpRequestListSerializer(page, many=True).data
        )


class WalletTopUpRequestCreateView(APIView):
    permission_classes = [IsAuthenticated, IsCustomer]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        serializer = WalletTopUpRequestCreateSerializer(
            data=request.data, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({
            "detail": "درخواست شارژ با موفقیت ثبت شد و در انتظار بررسی است.",
            "request": serializer.data,
        }, status=status.HTTP_201_CREATED)


class WalletReceiptView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        queryset = WalletTopUpRequest.objects.all()
        if not is_manager_user(request.user):
            queryset = queryset.filter(user=request.user)
        topup = get_object_or_404(queryset, pk=pk)

        if not topup.receipt:
            raise Http404("رسید موجود نیست.")
        if topup.status in (WalletTopUpRequest.Status.APPROVED,
                            WalletTopUpRequest.Status.REJECTED):
            if not topup.reviewed_at or topup.reviewed_at <= timezone.now() - timedelta(days=7):
                raise Http404("مهلت نمایش رسید به پایان رسیده است.")

        try:
            with topup.receipt.open("rb") as f:
                content = f.read()
            image = Image.open(BytesIO(content))
            image_format = image.format
            image.verify()
        except (OSError, ValueError, UnidentifiedImageError, Image.DecompressionBombError):
            raise Http404("فایل رسید معتبر یا قابل دسترسی نیست.")

        content_type = {
            "JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"
        }.get(image_format)
        if not content_type:
            raise Http404("فرمت رسید پشتیبانی نمی‌شود.")

        response = FileResponse(BytesIO(content), content_type=content_type)
        response["Content-Disposition"] = "inline"
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response


class ManagerTopUpRequestsView(APIView):
    permission_classes = [IsAuthenticated, IsManager]

    def get(self, request):
        queryset = WalletTopUpRequest.objects.select_related(
            "user", "reviewed_by"
        ).all()
        status_filter = request.query_params.get("status")
        if status_filter in dict(WalletTopUpRequest.Status.choices):
            queryset = queryset.filter(status=status_filter)
        paginator = PageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            ManagerTopUpRequestSerializer(page, many=True).data
        )


class ManagerTopUpReviewView(APIView):
    permission_classes = [IsAuthenticated, IsManager]

    def post(self, request, pk):
        serializer = TopUpReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            if serializer.validated_data["action"] == "approve":
                topup = approve_topup_request(pk, request.user)
                message = "درخواست شارژ تأیید شد و موجودی کیف پول افزایش یافت."
            else:
                topup = reject_topup_request(
                    pk, request.user, serializer.validated_data["rejection_reason"]
                )
                message = "درخواست شارژ رد شد."
        except WalletTopUpRequest.DoesNotExist:
            return Response({"detail": "درخواست پیدا نشد."}, status=status.HTTP_404_NOT_FOUND)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            "detail": message,
            "request": ManagerTopUpRequestSerializer(topup).data,
        })
