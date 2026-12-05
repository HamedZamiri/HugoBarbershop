from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import User


class CustomerEndpointRoleTests(APITestCase):
    def setUp(self):
        self.customer = User.objects.create_user(phone="09121110001", password="StrongPassword123!")
        self.barber = User.objects.create_user(
            phone="09121110002", password="StrongPassword123!", role=User.Role.BARBER
        )
        self.manager = User.objects.create_user(
            phone="09121110003", password="StrongPassword123!", role=User.Role.MANAGER
        )

    def authenticate_as(self, user):
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(user)}")

    def test_staff_cannot_create_customer_appointment(self):
        for staff in (self.barber, self.manager):
            with self.subTest(role=staff.role):
                self.authenticate_as(staff)
                response = self.client.post("/api/v1/appointments/", {}, format="json")
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_staff_cannot_read_customer_appointment_list(self):
        for staff in (self.barber, self.manager):
            with self.subTest(role=staff.role):
                self.authenticate_as(staff)
                response = self.client.get("/api/v1/appointments/mine/")
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_staff_cannot_use_customer_wallet_endpoints(self):
        for staff in (self.barber, self.manager):
            with self.subTest(role=staff.role):
                self.authenticate_as(staff)
                response = self.client.get("/api/v1/wallet/")
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_customer_can_read_own_appointments_and_wallet(self):
        self.authenticate_as(self.customer)
        appointments = self.client.get("/api/v1/appointments/mine/")
        wallet = self.client.get("/api/v1/wallet/")
        self.assertEqual(appointments.status_code, status.HTTP_200_OK)
        self.assertEqual(wallet.status_code, status.HTTP_200_OK)
