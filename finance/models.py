from decimal import Decimal
from enum import Enum

from django.conf import settings
from django.db import models

from finance.managers import WalletManager


class TransactionType(str, Enum):
    DEPOSIT = "deposit"
    WITHDRAWAL = "withdrawal"
    TRANSFER = "transfer"


class TransactionStatus(str, Enum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"


class Wallet(models.Model):
    """
    Wallet for a user per currency.
    One wallet per user per currency.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="wallets",
        help_text="The user that owns this wallet",
    )
    currency = models.CharField(
        max_length=3, help_text="Currency code (e.g., USD, EUR)"
    )
    available_balance = models.DecimalField(
        max_digits=19,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Available balance for transactions",
    )
    locked_balance = models.DecimalField(
        max_digits=19,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Locked balance for pending withdrawals",
    )

    class Meta:
        unique_together = ("user", "currency")
        verbose_name = "wallet"
        verbose_name_plural = "wallets"

    objects = WalletManager()

    def __str__(self):
        return f"{self.user.username}'s {self.currency} wallet"

    def lock_funds(self, amount: Decimal):
        """Lock funds for withdrawals."""
        if self.available_balance < amount:
            raise ValueError("Insufficient available balance")
        self.available_balance -= amount
        self.locked_balance += amount
        self.save()

    def unlock_funds(self, amount: Decimal):
        """Unlock funds when withdrawal fails."""
        if self.locked_balance < amount:
            raise ValueError("Insufficient locked balance")
        self.locked_balance -= amount
        self.available_balance += amount
        self.save()

    def deduct_funds(self, amount: Decimal):
        """Deduct funds from available balance (for successful transfers)."""
        if self.available_balance < amount:
            raise ValueError("Insufficient balance")
        self.available_balance -= amount
        self.save()

    def credit_funds(self, amount: Decimal):
        """Credit funds to available balance."""
        self.available_balance += amount
        self.save()


class Transaction(models.Model):
    """
    Transaction record.
    """

    TYPE_CHOICES = [(t.value, t.value) for t in TransactionType]
    STATUS_CHOICES = [(s.value, s.value) for s in TransactionStatus]

    type = models.CharField(
        max_length=20,
        choices=TYPE_CHOICES,
        help_text="Type of transaction (deposit, withdrawal, transfer)",
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=TransactionStatus.PENDING,
        help_text="Current status of the transaction",
    )
    amount = models.DecimalField(
        max_digits=19, decimal_places=2, help_text="Transaction amount"
    )
    currency = models.CharField(max_length=3, help_text="Currency code")
    external_id = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="External ID from payment gateway (for deposits/withdrawals)",
    )
    request_fingerprint = models.CharField(
        max_length=64,
        null=True,
        blank=True,
    )  # The signature
    created_at = models.DateTimeField(
        auto_now_add=True, help_text="When the transaction was created"
    )
    processed_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the transaction was completed (for terminal states)",
    )

    # For transfers, we can store the related transaction IDs
    # These are nullable because a deposit/withdrawal might not have a counterpart
    related_transaction_id = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="related_transactions",
        help_text="Related transaction in a transfer (debit or credit)",
    )

    class Meta:
        verbose_name = "transaction"
        verbose_name_plural = "transactions"
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["external_id", "type"],
                name="unique_external_id_for_type",
            )
        ]

    def __str__(self):
        return f"{self.type} - {self.status} - {self.amount} {self.currency}"

    def is_terminal(self):
        """Check if transaction is in a terminal state."""
        return self.status in [TransactionStatus.DONE, TransactionStatus.FAILED]

    def can_transition_to(self, new_status):
        """Check if transaction can transition to the new status."""
        if self.status == TransactionStatus.PENDING:
            return new_status in [TransactionStatus.DONE, TransactionStatus.FAILED]
        return False


class LedgerEntry(models.Model):
    """
    Immutable ledger entry for every balance change.
    """

    TYPE_CHOICES = [
        ("debit", "debit"),
        ("credit", "credit"),
        ("lock", "lock"),
        ("unlock", "unlock"),
    ]

    wallet = models.ForeignKey(
        Wallet,
        on_delete=models.CASCADE,
        related_name="ledger_entries",
        help_text="The wallet this entry affects",
    )
    transaction = models.ForeignKey(
        Transaction,
        on_delete=models.CASCADE,
        related_name="ledger_entries",
        help_text="The transaction that caused this entry",
    )
    amount = models.DecimalField(
        max_digits=19,
        decimal_places=2,
        help_text="Amount of this ledger entry (positive for credit/lock, negative for debit/unlock)",
    )
    type = models.CharField(
        max_length=20,
        choices=TYPE_CHOICES,
        help_text="Type of ledger entry (debit, credit, lock, unlock)",
    )
    balance_after = models.DecimalField(
        max_digits=19, decimal_places=2, help_text="Balance after this entry"
    )
    created_at = models.DateTimeField(
        auto_now_add=True, help_text="When this entry was created"
    )

    class Meta:
        verbose_name = "ledger entry"
        verbose_name_plural = "ledger entries"
        ordering = ["created_at"]
        indexes = [
            models.Index(fields=["wallet", "-created_at"]),
            models.Index(fields=["transaction"]),
        ]

    def __str__(self):
        return f"{self.type} - {self.amount} - Balance: {self.balance_after}"

    def save(self, *args, **kwargs):
        """Make ledger entries immutable."""
        if self.pk is None and not kwargs.get("force_insert", True):
            raise ValueError("Ledger entries are immutable and cannot be updated.")
        super().save(*args, **kwargs)
