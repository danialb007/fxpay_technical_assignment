from decimal import Decimal

from rest_framework import serializers

from .models import LedgerEntry, Transaction, Wallet


class WalletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Wallet
        fields = [
            "id",
            "user",
            "currency",
            "available_balance",
            "locked_balance",
            "created_at",
        ]
        read_only_fields = [
            "id",
            "user",
            "available_balance",
            "locked_balance",
            "created_at",
        ]


class TransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Transaction
        fields = [
            "id",
            "type",
            "status",
            "amount",
            "currency",
            "external_id",
            "created_at",
            "processed_at",
        ]
        read_only_fields = ["id", "created_at", "processed_at"]


class LedgerEntrySerializer(serializers.ModelSerializer):
    wallet = WalletSerializer(read_only=True)

    class Meta:
        model = LedgerEntry
        fields = [
            "id",
            "wallet",
            "transaction",
            "amount",
            "type",
            "balance_after",
            "created_at",
        ]
        read_only_fields = ["id", "balance_after", "created_at"]


class TransferRequestSerializer(serializers.Serializer):
    recipient_id = serializers.IntegerField(help_text="Recipient user ID")
    amount = serializers.DecimalField(
        max_digits=19, decimal_places=2, required=True, help_text="Transfer amount"
    )
    currency = serializers.CharField(
        max_length=3, required=True, help_text="Currency code"
    )
    external_id = serializers.CharField(
        max_length=255, required=False, allow_blank=True,
        help_text="Optional idempotency key"
    )


class DepositRequestSerializer(serializers.Serializer):
    user_id = serializers.IntegerField(help_text="User ID to credit")
    amount = serializers.DecimalField(
        max_digits=19,
        decimal_places=2,
        required=True,
        min_value=Decimal("0.01"),
        help_text="Deposit amount",
    )
    currency = serializers.CharField(
        max_length=3, required=True, help_text="Currency code"
    )
    external_id = serializers.CharField(
        max_length=255, required=True, help_text="Unique external ID for idempotency"
    )


class WithdrawalRequestSerializer(serializers.Serializer):
    amount = serializers.DecimalField(
        max_digits=19, decimal_places=2, required=True, help_text="Withdrawal amount"
    )
    currency = serializers.CharField(
        max_length=3, required=True, help_text="Currency code"
    )
    account_number = serializers.CharField(
        max_length=255, required=True, help_text="Recipient account number"
    )
