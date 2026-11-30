from decimal import Decimal

from django.db import models


class WalletManager(models.Manager):
    """Custom manager for Wallet model."""

    def from_user(self, user_id, currency, use_lock=False):
        """
        Get or create a wallet for a user with select_for_update().

        Args:
            user_id: The ID of the user
            currency: The currency code (e.g., "USD", "EUR")

        Returns:
            Wallet instance, locked with select_for_update() if it exists
        """
        wallet, _ = (self.select_for_update() if use_lock else self).get_or_create(
            user_id=user_id,
            currency=currency,
            defaults={
                "available_balance": Decimal("0.00"),
                "locked_balance": Decimal("0.00"),
            },
        )
        return wallet
