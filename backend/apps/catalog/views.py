from rest_framework import generics
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.bookings.permissions import IsManager
from .models import Service
from .serializers import ServiceSerializer, ManagerServiceSerializer


class ServiceListView(ListAPIView):
    serializer_class = ServiceSerializer
    permission_classes = [AllowAny]
    queryset = Service.objects.filter(is_active=True)


class ManagerServiceListCreateView(generics.ListCreateAPIView):
    permission_classes = [IsManager]
    serializer_class = ManagerServiceSerializer
    queryset = Service.objects.all()


class ManagerServiceDetailView(APIView):
    permission_classes = [IsManager]

    def patch(self, request, pk):
        service = generics.get_object_or_404(Service, pk=pk)
        serializer = ManagerServiceSerializer(
            service,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    def delete(self, request, pk):
        service = generics.get_object_or_404(Service, pk=pk)
        service.is_active = False
        service.save(update_fields=["is_active", "updated_at"])
        return Response(
            {"detail": "خدمت با موفقیت غیرفعال شد."},
            status=200,
        )