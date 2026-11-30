from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from authentication.models import User
from finance.utils import generate_signature

from .models import LedgerEntry, Transaction, TransactionStatus, TransactionType, Wallet
from .serializers import (
    DepositRequestSerializer,
    LedgerEntrySerializer,
    TransactionSerializer,
    TransferRequestSerializer,
)


class TransactionView(viewsets.ViewSet):
    """ViewSet for viewing transaction history and ledger entries."""

    permission_classes = [permissions.IsAuthenticated]

    def list(self, request):
        """List all transactions for the authenticated user."""
        transactions = Transaction.objects.filter(
            ledger_entries__wallet__user=request.user
        ).distinct()
        serializer = TransactionSerializer(transactions, many=True)
        return Response(serializer.data)

    @action(detail=False, methods=["get"], url_path="ledger")
    def ledger(self, request):
        """List all ledger entries for the authenticated user."""
        entries = (
            LedgerEntry.objects.filter(wallet__user=request.user)
            .select_related("wallet", "transaction")
            .order_by("-created_at")[:100]
        )
        serializer = LedgerEntrySerializer(entries, many=True)
        return Response(serializer.data)


class TransferView(viewsets.GenericViewSet):
    """ViewSet for internal transfers between users."""

    serializer_class = TransactionSerializer
    permission_classes = [permissions.IsAuthenticated]

    @extend_schema(request=TransferRequestSerializer)
    def create(self, request):
        """
        Perform an internal transfer from authenticated user to another user.
        Uses atomic transactions and idempotency to prevent race conditions.
        """
        serializer = TransferRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid request data"}, status=status.HTTP_400_BAD_REQUEST
            )

        sender = request.user
        recipient_id = serializer.validated_data["recipient_id"]
        amount = serializer.validated_data["amount"]
        currency = serializer.validated_data["currency"]

        # Prevent self-transfer
        if sender.id == recipient_id:
            return Response(
                {"error": "Cannot transfer to yourself"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if amount <= 0:
            return Response(
                {"error": "Amount must be positive"}, status=status.HTTP_400_BAD_REQUEST
            )

        try:
            recipient = User.objects.get(id=recipient_id)
        except ObjectDoesNotExist:
            return Response(
                {"error": "Recipient user not found"}, status=status.HTTP_404_NOT_FOUND
            )

        idempotency_key = request.headers.get("Idempotency-Key")
        if idempotency_key:
            try:
                # Try to find existing transaction with this idempotency key
                existing_transaction = Transaction.objects.get(
                    external_id=idempotency_key, type=TransactionType.DEPOSIT
                )
                if existing_transaction.is_terminal():
                    return Response(
                        TransactionSerializer(existing_transaction).data,
                        status=status.HTTP_200_OK,
                    )
                else:
                    # Transaction is in progress, return conflict
                    return Response(
                        {"error": "Deposit already in progress"},
                        status=status.HTTP_409_CONFLICT,
                    )
            except Transaction.DoesNotExist:
                pass

        with transaction.atomic():
            # Lock wallets in consistent order to prevent deadlocks
            # Sort IDs to ensure consistent locking order
            sender_id = sender.id
            recipient_id_for_lock = recipient.id

            if sender_id > recipient_id_for_lock:
                sender_id, recipient_id_for_lock = recipient_id_for_lock, sender_id

            # Lock both wallets (use_lock does select_for_update() which reads a row with a lock)
            sender_wallet = Wallet.objects.from_user(
                user_id=sender_id, currency=currency, use_lock=True
            )
            recipient_wallet = Wallet.objects.from_user(
                user_id=recipient_id_for_lock, currency=currency, use_lock=True
            )

            # Check balance
            if sender_wallet.available_balance < amount:
                return Response(
                    {"error": "Insufficient balance"},
                    status=status.HTTP_400_BAD_REQUEST,
                )

            # Create debit transaction
            debit_transaction = Transaction.objects.create(
                type=TransactionType.TRANSFER,
                status=TransactionStatus.PENDING,
                amount=amount,
                currency=currency,
                external_id=idempotency_key,  # Store idempotency key
            )

            # Create credit transaction
            credit_transaction = Transaction.objects.create(
                type=TransactionType.TRANSFER,
                status=TransactionStatus.PENDING,
                amount=amount,
                currency=currency,
                external_id=idempotency_key,  # Same idempotency key
                related_transaction_id=debit_transaction,
            )

            # Create ledger entries for debit (sender)
            balance_after_debit = sender_wallet.available_balance - amount
            LedgerEntry.objects.create(
                wallet=sender_wallet,
                transaction=debit_transaction,
                amount=-amount,
                type="debit",
                balance_after=balance_after_debit,
            )

            # Create ledger entries for credit (recipient)
            balance_after_credit = recipient_wallet.available_balance + amount
            LedgerEntry.objects.create(
                wallet=recipient_wallet,
                transaction=credit_transaction,
                amount=amount,
                type="credit",
                balance_after=balance_after_credit,
            )

            # Deduct from sender and add to recipient
            sender_wallet.deduct_funds(amount)
            recipient_wallet.credit_funds(amount)

            # Mark transactions as done
            debit_transaction.status = TransactionStatus.DONE
            credit_transaction.status = TransactionStatus.DONE
            debit_transaction.processed_at = timezone.now()
            credit_transaction.processed_at = timezone.now()
            debit_transaction.save()
            credit_transaction.save()

        return Response(
            TransactionSerializer(debit_transaction).data,
            status=status.HTTP_201_CREATED,
        )


class WebhookView(viewsets.ViewSet):
    """ViewSet for handling payment gateway webhooks."""

    # Webhooks are called from external payment gateways, not authenticated users
    # Authentication is done via HMAC signature verification
    permission_classes = []

    @action(detail=False, methods=["post"])
    def deposit(self, request):
        """
        Handle deposit webhooks from payment gateway.
        Verifies HMAC-SHA256 signature and processes deposits atomically.
        """
        serializer = DepositRequestSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {"error": "Invalid request data"}, status=status.HTTP_400_BAD_REQUEST
            )

        user_id = serializer.validated_data["user_id"]
        amount = serializer.validated_data["amount"]
        currency = serializer.validated_data["currency"]
        external_id = serializer.validated_data["external_id"]

        # Verify HMAC-SHA256 signature
        signature = request.headers.get("X-Payment-Signature")
        if not signature:
            return Response(
                {"error": "Missing signature"}, status=status.HTTP_401_UNAUTHORIZED
            )

        if not self._verify_signature(request.data, signature):
            return Response(
                {"error": "Invalid signature"}, status=status.HTTP_401_UNAUTHORIZED
            )

        # Use idempotency to prevent duplicate processing
        try:
            # Try to find existing transaction with this external_id
            existing_transaction = Transaction.objects.get(
                external_id=external_id, type=TransactionType.DEPOSIT
            )
            if existing_transaction.is_terminal():
                # Return existing transaction data
                return Response(
                    TransactionSerializer(existing_transaction).data,
                    status=status.HTTP_200_OK,
                )
            else:
                # Transaction is in progress, return conflict
                return Response(
                    {"error": "Deposit already in progress"},
                    status=status.HTTP_409_CONFLICT,
                )
        except Transaction.DoesNotExist:
            pass

        try:
            User.objects.get(id=user_id)
        except ObjectDoesNotExist:
            return Response(
                {"error": "User not found"}, status=status.HTTP_404_NOT_FOUND
            )

        with transaction.atomic():
            wallet = Wallet.objects.from_user(user_id=user_id, currency=currency)

            # Create transaction
            transaction_obj = Transaction.objects.create(
                type=TransactionType.DEPOSIT,
                status=TransactionStatus.PENDING,
                amount=amount,
                currency=currency,
                external_id=external_id,
            )

            # Create ledger entry
            new_balance = wallet.available_balance + amount
            LedgerEntry.objects.create(
                wallet=wallet,
                transaction=transaction_obj,
                amount=amount,
                type="credit",
                balance_after=new_balance,
            )

            # Credit the wallet
            wallet.credit_funds(amount)

            # Mark transaction as done
            transaction_obj.status = TransactionStatus.DONE
            transaction_obj.processed_at = timezone.now()
            transaction_obj.save()

        return Response(
            TransactionSerializer(transaction_obj).data, status=status.HTTP_201_CREATED
        )

    def _verify_signature(self, data, signature):
        """
        Verify HMAC-SHA256 signature.
        In production, this should use a properly configured secret key.
        """
        import hmac

        expected_signature = generate_signature(data)

        # Compare signatures (constant-time comparison to prevent timing attacks)
        return hmac.compare_digest(expected_signature, signature)


class WithdrawalView(viewsets.GenericViewSet):
    def create(self, request):
        return Response()
