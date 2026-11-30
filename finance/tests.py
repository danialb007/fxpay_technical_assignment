import json
from decimal import Decimal

from django.test import TestCase

from authentication.models import User
from finance.utils import generate_signature

from .models import LedgerEntry, Transaction, TransactionStatus, TransactionType, Wallet


class DepositAPITestCase(TestCase):
    """Test cases for the deposit webhook API."""

    def setUp(self):
        """Set up test user and wallet."""
        self.user = User.objects.create_user(
            username="testuser", email="test@example.com", password="testpass123"
        )
        self.wallet = Wallet.objects.create(
            user=self.user, currency="USD", available_balance=100.00
        )
        # URL structure: api/v1/webhooks/deposit/
        self.url = "/api/v1/webhooks/deposit/"

    def test_successful_deposit(self):
        """Test a successful deposit with valid signature."""
        data = {
            "user_id": self.user.id,
            "amount": 50.00,
            "currency": "USD",
            "external_id": "deposit_123",
        }
        signature = generate_signature(data)

        response = self.client.post(
            self.url,
            data=json.dumps(data),
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE=signature,
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["type"], TransactionType.DEPOSIT)
        self.assertEqual(response.data["status"], TransactionStatus.DONE)
        self.assertEqual(response.data["amount"], "50.00")
        self.assertEqual(response.data["currency"], "USD")
        self.assertEqual(response.data["external_id"], "deposit_123")
        self.assertIsNotNone(response.data["processed_at"])

        # Verify wallet balance increased
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.available_balance, 150.00)

        # Verify transaction was created
        self.assertEqual(Transaction.objects.count(), 1)
        transaction = Transaction.objects.first()
        self.assertEqual(transaction.type, TransactionType.DEPOSIT)
        self.assertEqual(transaction.status, TransactionStatus.DONE)

        # Verify ledger entry was created
        self.assertEqual(LedgerEntry.objects.count(), 1)
        ledger_entry = LedgerEntry.objects.first()
        self.assertEqual(ledger_entry.wallet, self.wallet)
        self.assertEqual(ledger_entry.amount, 50.00)
        self.assertEqual(ledger_entry.type, "credit")
        self.assertEqual(ledger_entry.balance_after, 150.00)

    def test_deposit_missing_signature(self):
        """Test deposit without signature header."""
        data = {
            "user_id": self.user.id,
            "amount": 50.00,
            "currency": "USD",
            "external_id": "deposit_456",
        }

        response = self.client.post(
            self.url,
            data=json.dumps(data),
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["error"], "Missing signature")

    def test_deposit_invalid_signature(self):
        """Test deposit with invalid signature."""
        data = {
            "user_id": self.user.id,
            "amount": 50.00,
            "currency": "USD",
            "external_id": "deposit_789",
        }
        invalid_signature = "invalid_signature_here"

        response = self.client.post(
            self.url,
            data=json.dumps(data),
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE=invalid_signature,
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["error"], "Invalid signature")

    def test_deposit_invalid_user_id(self):
        """Test deposit with non-existent user."""
        data = {
            "user_id": 99999,  # Non-existent user
            "amount": 50.00,
            "currency": "USD",
            "external_id": "deposit_999",
        }
        signature = generate_signature(data)

        response = self.client.post(
            self.url,
            data=json.dumps(data),
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE=signature,
        )

        # This should fail validation (user not found)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.data["error"], "User not found")

    def test_deposit_idempotency_same_external_id(self):
        """Test that same external_id returns existing transaction (idempotency)."""
        data = {
            "user_id": self.user.id,
            "amount": 100.00,
            "currency": "USD",
            "external_id": "deposit_idempotent",
        }
        signature = generate_signature(data)

        # First request
        response1 = self.client.post(
            self.url,
            data=json.dumps(data),
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE=signature,
        )

        self.assertEqual(response1.status_code, 201)

        # Second request with same external_id
        response2 = self.client.post(
            self.url,
            data=json.dumps(data),
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE=signature,
        )

        self.assertEqual(response2.status_code, 200)
        self.assertEqual(response2.data["type"], TransactionType.DEPOSIT)
        self.assertEqual(response2.data["status"], TransactionStatus.DONE)

        # Verify only one transaction was created
        self.assertEqual(
            Transaction.objects.filter(external_id="deposit_idempotent").count(), 1
        )

        # Verify only one ledger entry was created
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_deposit_idempotency_in_progress(self):
        """Test that duplicate external_id returns conflict if transaction is in progress."""
        data = {
            "user_id": self.user.id,
            "amount": 100.00,
            "currency": "USD",
            "external_id": "deposit_in_progress",
        }
        signature = generate_signature(data)

        # First request - create a transaction but leave it pending
        wallet = Wallet.objects.from_user(user_id=self.user.id, currency="USD")
        transaction = Transaction.objects.create(
            type=TransactionType.DEPOSIT,
            status=TransactionStatus.PENDING,
            amount=Decimal("100.00"),
            currency="USD",
            external_id="deposit_in_progress",
        )
        ledger_entry = LedgerEntry.objects.create(
            wallet=wallet,
            transaction=transaction,
            amount=Decimal("100.00"),
            type="credit",
            balance_after=wallet.available_balance + Decimal("100.00"),
        )

        # Second request - should return conflict
        response = self.client.post(
            self.url,
            data=json.dumps(data),
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE=signature,
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["error"], "Deposit already in progress")

    def test_deposit_negative_amount(self):
        """Test deposit with negative amount."""
        data = {
            "user_id": self.user.id,
            "amount": -50.00,
            "currency": "USD",
            "external_id": "deposit_negative",
        }
        signature = generate_signature(data)

        response = self.client.post(
            self.url,
            data=json.dumps(data),
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE=signature,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.data)

    def test_deposit_zero_amount(self):
        """Test deposit with zero amount."""
        data = {
            "user_id": self.user.id,
            "amount": 0.00,
            "currency": "USD",
            "external_id": "deposit_zero",
        }
        signature = generate_signature(data)

        response = self.client.post(
            self.url,
            data=json.dumps(data),
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE=signature,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.data)

    def test_deposit_different_currency(self):
        """Test deposit in different currency."""
        user2 = User.objects.create_user(
            username="testuser2", email="test2@example.com", password="testpass123"
        )
        wallet_eur = Wallet.objects.create(
            user=user2, currency="EUR", available_balance=100.00
        )

        data = {
            "user_id": user2.id,
            "amount": 75.50,
            "currency": "EUR",
            "external_id": "deposit_eur",
        }
        signature = generate_signature(data)

        response = self.client.post(
            self.url,
            data=json.dumps(data),
            content_type="application/json",
            HTTP_X_PAYMENT_SIGNATURE=signature,
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["currency"], "EUR")

        wallet_eur.refresh_from_db()
        self.assertEqual(wallet_eur.available_balance, 175.50)
