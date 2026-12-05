from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.bookings.permissions import IsManager
from .models import BusinessHours, BlockedPeriod
from .serializers import BusinessHoursSerializer, BlockedPeriodSerializer


class ManagerBusinessHoursView(APIView):
    permission_classes = [IsManager]

    def get(self, request):
        hours = BusinessHours.objects.order_by("weekday")
        return Response(BusinessHoursSerializer(hours, many=True).data)

    def patch(self, request):
        if not isinstance(request.data, list):
            return Response(
                {"detail": "اطلاعات باید به‌صورت آرایه‌ای از روزها ارسال شود."},
                status=400,
            )

        seen_weekdays = set()
        pending = []

        for item in request.data:
            if not isinstance(item, dict):
                return Response(
                    {"detail": "اطلاعات هر روز باید یک شیء معتبر باشد."},
                    status=400,
                )

            weekday = item.get("weekday")

            if (
                not isinstance(weekday, int)
                or isinstance(weekday, bool)
                or not 0 <= weekday <= 6
            ):
                return Response(
                    {"detail": "شماره روز هفته باید بین صفر تا شش باشد."},
                    status=400,
                )

            if weekday in seen_weekdays:
                return Response(
                    {"detail": "هر روز هفته فقط یک‌بار قابل ارسال است."},
                    status=400,
                )

            seen_weekdays.add(weekday)

            instance = get_object_or_404(BusinessHours, weekday=weekday)
            serializer = BusinessHoursSerializer(
                instance,
                data=item,
                partial=True,
            )
            serializer.is_valid(raise_exception=True)
            pending.append(serializer)

        with transaction.atomic():
            updated = [serializer.save() for serializer in pending]

        return Response(
            BusinessHoursSerializer(
                sorted(updated, key=lambda day: day.weekday),
                many=True,
            ).data
        )


class ManagerBlockedPeriodListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsManager]
    serializer_class = BlockedPeriodSerializer
    queryset = BlockedPeriod.objects.select_related("created_by").all()


class ManagerBlockedPeriodDetailView(APIView):
    permission_classes = [IsManager]

    def patch(self, request, pk):
        period = get_object_or_404(BlockedPeriod, pk=pk)
        serializer = BlockedPeriodSerializer(
            period,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, pk):
        period = get_object_or_404(BlockedPeriod, pk=pk)
        period.delete()
        return Response(
            {"detail": "بازه مسدودشده با موفقیت حذف شد."},
            status=200,
        )
