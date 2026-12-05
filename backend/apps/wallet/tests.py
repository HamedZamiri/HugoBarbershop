
from datetime import timedelta
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from apps.accounts.models import User
from apps.wallet.models import Wallet, WalletTopUpRequest, WalletTransaction
from apps.wallet.services import approve_topup_request, reject_topup_request


class WalletTopUpReviewTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            phone="09121110001", password="StrongPassword123!"
        )
        self.reviewer = User.objects.create_user(
            phone="09121110002",
            password="StrongPassword123!",
            role=User.Role.BARBER,
        )

    def make_topup(self):
        return WalletTopUpRequest.objects.create(
            user=self.customer,
            amount=125000,
            payment_method=WalletTopUpRequest.PaymentMethod.CARD_TRANSFER,
            receipt="wallet/receipts/test-receipt.png",
        )

    def test_approval_credits_wallet_once(self):
        topup = self.make_topup()
        approve_topup_request(topup.pk, self.reviewer)

        wallet = Wallet.objects.get(user=self.customer)
        self.assertEqual(wallet.balance, 125000)
        self.assertEqual(
            WalletTransaction.objects.filter(top_up_request=topup).count(),
            1,
        )

        with self.assertRaisesMessage(ValueError, "قبلاً بررسی شده"):
            approve_topup_request(topup.pk, self.reviewer)

        wallet.refresh_from_db()
        self.assertEqual(wallet.balance, 125000)

    def test_rejection_requires_reason_and_does_not_credit_wallet(self):
        topup = self.make_topup()

        with self.assertRaisesMessage(ValueError, "دلیل رد درخواست الزامی"):
            reject_topup_request(topup.pk, self.reviewer, "")

        reject_topup_request(topup.pk, self.reviewer, "رسید خوانا نیست")

        wallet = Wallet.objects.filter(user=self.customer).first()
        self.assertIsNone(wallet)

        topup.refresh_from_db()
        self.assertEqual(topup.status, WalletTopUpRequest.Status.REJECTED)
        self.assertEqual(topup.rejection_reason, "رسید خوانا نیست")


class WalletReceiptCleanupTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            phone="09121110003",
            password="StrongPassword123!",
        )

    def create_topup(self, status, reviewed_at, receipt_name):
        return WalletTopUpRequest.objects.create(
            user=self.customer,
            amount=125000,
            payment_method=WalletTopUpRequest.PaymentMethod.CARD_TRANSFER,
            status=status,
            reviewed_at=reviewed_at,
            receipt=receipt_name,
        )

    def test_cleanup_deletes_only_reviewed_receipts_older_than_seven_days(self):
        now = timezone.now()

        old_receipt = self.create_topup(
            WalletTopUpRequest.Status.APPROVED,
            now - timedelta(days=8),
            "wallet/receipts/old-test.jpg",
        )

        recent_receipt = self.create_topup(
            WalletTopUpRequest.Status.REJECTED,
            now - timedelta(days=3),
            "wallet/receipts/recent-test.jpg",
        )

        pending_receipt = self.create_topup(
            WalletTopUpRequest.Status.PENDING,
            None,
            "wallet/receipts/pending-test.jpg",
        )

        storage = WalletTopUpRequest._meta.get_field("receipt").storage

        with patch.object(storage, "delete") as mocked_delete:
            call_command("delete_expired_receipts")

        old_receipt.refresh_from_db()
        recent_receipt.refresh_from_db()
        pending_receipt.refresh_from_db()

        self.assertFalse(old_receipt.receipt)

        self.assertEqual(
            recent_receipt.receipt.name,
            "wallet/receipts/recent-test.jpg",
        )

        self.assertEqual(
            pending_receipt.receipt.name,
            "wallet/receipts/pending-test.jpg",
        )

        mocked_delete.assert_called_once_with(
            "wallet/receipts/old-test.jpg"
        )
