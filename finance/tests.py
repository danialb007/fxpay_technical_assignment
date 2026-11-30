import json
from decimal import Decimal

from django.db import transaction
from django.test import TestCase
from django.utils import timezone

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


class TransferAPITestCase(TestCase):
    """Test transfers between users."""

    def setUp(self):
        """Set up test users and wallets."""
        self.sender = User.objects.create_user(
            username="sender", password="password", email="sender@example.com"
        )
        self.recipient = User.objects.create_user(
            username="recipient", password="password", email="recipient@example.com"
        )

        # Get JWT token for sender
        data = {"user_id": self.sender.id}
        login_response = self.client.post(
            "/api/v1/auth/login/",
            json.dumps(data),
            content_type="application/json",
        )
        self.assertEqual(login_response.status_code, 200)
        self.headers = {"Authorization": f"Bearer {login_response.data['access']}"}

        # Create wallets with initial balance
        self.sender_wallet = Wallet.objects.create(
            user=self.sender, currency="USD", available_balance=Decimal("200.00")
        )
        self.recipient_wallet = Wallet.objects.create(
            user=self.recipient, currency="USD", available_balance=Decimal("0.00")
        )

    def test_successful_transfer(self):
        """Test a successful internal transfer."""
        data = {
            "recipient_id": self.recipient.id,
            "amount": 50.00,
            "currency": "USD",
        }

        response = self.client.post(
            "/api/v1/transfers/",
            json.dumps(data),
            content_type="application/json",
            headers=self.headers,
        )

        self.assertEqual(response.status_code, 201)

        # Verify balances
        self.sender_wallet.refresh_from_db()
        self.recipient_wallet.refresh_from_db()
        self.assertEqual(self.sender_wallet.available_balance, Decimal("150.00"))
        self.assertEqual(self.recipient_wallet.available_balance, Decimal("50.00"))

        # Verify transactions
        transactions = Transaction.objects.filter(type=TransactionType.TRANSFER)
        self.assertEqual(transactions.count(), 2)
        self.assertEqual(transactions.filter(status=TransactionStatus.DONE).count(), 2)

    def test_insufficient_balance(self):
        """Test transfer with insufficient balance."""
        # Update sender wallet to have insufficient balance
        self.sender_wallet.available_balance = Decimal("10.00")
        self.sender_wallet.save()

        # Try to transfer more than available
        data = {
            "recipient_id": self.recipient.id,
            "amount": 50.00,
            "currency": "USD",
        }
        response = self.client.post(
            "/api/v1/transfers/",
            json.dumps(data),
            content_type="application/json",
            headers=self.headers,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Insufficient balance", response.data["error"])

        # Verify balances are unchanged
        self.sender_wallet.refresh_from_db()
        self.recipient_wallet.refresh_from_db()
        self.assertEqual(self.sender_wallet.available_balance, Decimal("10.00"))
        self.assertEqual(self.recipient_wallet.available_balance, Decimal("0.00"))

    def test_transfer_to_self(self):
        """Test that you cannot transfer to yourself."""
        data = {
            "recipient_id": self.sender.id,
            "amount": 50.00,
            "currency": "USD",
        }
        response = self.client.post(
            "/api/v1/transfers/",
            json.dumps(data),
            content_type="application/json",
            headers=self.headers,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Cannot transfer to yourself", response.data["error"])

    def test_transfer_idempotency(self):
        """Test that duplicate requests with same idempotency key don't execute twice."""
        # First request
        data1 = {
            "recipient_id": self.recipient.id,
            "amount": 50.00,
            "currency": "USD",
        }
        response1 = self.client.post(
            "/api/v1/transfers/",
            json.dumps(data1),
            content_type="application/json",
            headers=self.headers,
            HTTP_IDEMPOTENCY_KEY="unique-key-123",
        )

        self.assertEqual(response1.status_code, 201)
        balance_after_first = self.recipient_wallet.available_balance

        # Second request with same idempotency key
        data2 = {
            "recipient_id": self.recipient.id,
            "amount": 50.00,
            "currency": "USD",
        }
        response2 = self.client.post(
            "/api/v1/transfers/",
            json.dumps(data2),
            content_type="application/json",
            headers=self.headers,
            HTTP_IDEMPOTENCY_KEY="unique-key-123",
        )

        self.assertEqual(response2.status_code, 200)  # OK, not created again
        self.assertEqual(balance_after_first, self.recipient_wallet.available_balance)


class WithdrawalAPITestCase(TestCase):
    """Test withdrawal functionality."""

    def setUp(self):
        """Set up test user and wallet."""
        self.user = User.objects.create_user(
            username="user", password="password", email="user@example.com"
        )
        self.wallet = Wallet.objects.create(
            user=self.user, currency="USD", available_balance=Decimal("100.00")
        )

        # Get JWT token for user
        data = {"user_id": self.user.id}
        login_response = self.client.post(
            "/api/v1/auth/login/",
            json.dumps(data),
            content_type="application/json",
        )
        self.assertEqual(login_response.status_code, 200)
        self.headers = {"Authorization": f"Bearer {login_response.data['access']}"}

    def test_successful_withdrawal(self):
        """Test successful withdrawal."""
        response = self.client.post(
            "/api/v1/withdrawals/",
            json.dumps(
                {
                    "amount": 50.00,
                    "currency": "USD",
                    "account_number": "acc-123",
                }
            ),
            content_type="application/json",
            headers=self.headers,
        )

        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.data["status"], "pending")

        # Verify balance
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.available_balance, Decimal("50.00"))
        self.assertEqual(self.wallet.locked_balance, Decimal("50.00"))

        # Verify transaction is pending
        transactions = Transaction.objects.filter(
            type=TransactionType.WITHDRAWAL, status=TransactionStatus.PENDING
        )
        self.assertEqual(transactions.count(), 1)


class ConcurrencyTestCase(TestCase):
    """Test transfer balance consistency and negative balance prevention."""

    def setUp(self):
        self.sender = User.objects.create_user(
            username="sender",
            password="password",
            email="sender@example.com",
        )
        self.recipient = User.objects.create_user(
            username="recipient",
            password="password",
            email="recipient@example.com",
        )

        self.sender_wallet = Wallet.objects.create(
            user=self.sender,
            currency="USD",
            available_balance=Decimal("100.00"),
        )
        self.recipient_wallet = Wallet.objects.create(
            user=self.recipient,
            currency="USD",
            available_balance=Decimal("0.00"),
        )

    def test_concurrent_transfers_no_negative_balance(self):
        """
        Simulate multiple transfers inside one atomic operation.

        This verifies that balances never become negative and that
        debit/credit transactions and ledger entries are consistent.
        """
        transfer_amount = Decimal("10.00")
        number_of_transfers = 10

        with transaction.atomic():
            # Lock wallets in a consistent order to avoid deadlocks.
            wallets = {}

            for user_id in sorted([self.sender.id, self.recipient.id]):
                wallets[user_id] = Wallet.objects.from_user(
                    user_id=user_id,
                    currency="USD",
                    use_lock=True,
                )

            # Restore the correct sender/recipient roles after sorting.
            sender_wallet = wallets[self.sender.id]
            recipient_wallet = wallets[self.recipient.id]

            for i in range(number_of_transfers):
                sender_wallet.refresh_from_db()

                self.assertGreaterEqual(
                    sender_wallet.available_balance,
                    transfer_amount,
                )

                # Create the primary (debit) transaction.
                debit_transaction = Transaction.objects.create(
                    type=TransactionType.TRANSFER,
                    status=TransactionStatus.PENDING,
                    amount=transfer_amount,
                    currency="USD",
                    external_id=f"concurrent_{i}_{self.sender.id}",
                )

                # Create the related credit transaction.
                # It must NOT reuse the debit transaction's external_id.
                credit_transaction = Transaction.objects.create(
                    type=TransactionType.TRANSFER,
                    status=TransactionStatus.PENDING,
                    amount=transfer_amount,
                    currency="USD",
                    external_id=None,
                    related_transaction_id=debit_transaction,
                )

                # Record debit ledger entry.
                balance_after_debit = sender_wallet.available_balance - transfer_amount

                LedgerEntry.objects.create(
                    wallet=sender_wallet,
                    transaction=debit_transaction,
                    amount=-transfer_amount,
                    type="debit",
                    balance_after=balance_after_debit,
                )

                # Record credit ledger entry.
                balance_after_credit = (
                    recipient_wallet.available_balance + transfer_amount
                )

                LedgerEntry.objects.create(
                    wallet=recipient_wallet,
                    transaction=credit_transaction,
                    amount=transfer_amount,
                    type="credit",
                    balance_after=balance_after_credit,
                )

                # Update wallet balances.
                sender_wallet.deduct_funds(transfer_amount)
                recipient_wallet.credit_funds(transfer_amount)

                # Mark both transactions as completed.
                processed_at = timezone.now()

                debit_transaction.status = TransactionStatus.DONE
                debit_transaction.processed_at = processed_at
                debit_transaction.save(update_fields=["status", "processed_at"])

                credit_transaction.status = TransactionStatus.DONE
                credit_transaction.processed_at = processed_at
                credit_transaction.save(update_fields=["status", "processed_at"])

        # Verify final wallet balances.
        self.sender_wallet.refresh_from_db()
        self.recipient_wallet.refresh_from_db()

        self.assertEqual(
            self.sender_wallet.available_balance,
            Decimal("0.00"),
        )
        self.assertEqual(
            self.recipient_wallet.available_balance,
            Decimal("100.00"),
        )

        # Verify all 10 debit and 10 credit transactions completed.
        transactions = Transaction.objects.filter(
            type=TransactionType.TRANSFER,
            status=TransactionStatus.DONE,
        )

        self.assertEqual(transactions.count(), 20)

        # Verify ledger entries.
        ledger_entries = LedgerEntry.objects.filter(
            transaction__type=TransactionType.TRANSFER,
        )

        self.assertEqual(ledger_entries.count(), 20)

        # Verify no wallet has a negative balance.
        self.assertGreaterEqual(
            self.sender_wallet.available_balance,
            Decimal("0.00"),
        )
        self.assertGreaterEqual(
            self.recipient_wallet.available_balance,
            Decimal("0.00"),
        )
