import logging

from celery import shared_task
from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.utils import timezone

from .models import LedgerEntry, Transaction, TransactionStatus, Wallet

logger = logging.getLogger(__name__)


@shared_task
def test_worker():
    print("Celery worker is running!")
    return "success"


@shared_task(bind=True, max_retries=3)
def process_withdrawal(
    self, wallet_id, transaction_id, account_number, amount, currency
):
    """
    Process withdrawal asynchronously.
    Retries failed withdrawals with exponential backoff.
    """
    try:
        with transaction.atomic():
            # Get wallet and transaction with locks
            wallet = Wallet.objects.select_for_update().get(id=wallet_id)
            transaction_obj = Transaction.objects.select_for_update().get(
                id=transaction_id
            )

            # Check if transaction is still pending (could have been cancelled)
            if transaction_obj.status != TransactionStatus.PENDING:
                logger.warning(f"Transaction {transaction_id} is not in PENDING state")
                return

            # Simulate gateway processing
            # In production, this would call the payment gateway API
            success = _simulate_gateway_processing(amount, account_number)

            if success:
                # Process successful withdrawal
                process_successful_withdrawal(wallet, transaction_obj, amount, currency)
            else:
                # Process failed withdrawal
                process_failed_withdrawal(wallet, transaction_obj, amount, currency)

    except ObjectDoesNotExist as e:
        logger.error(f"Object not found: {e}")
    except Exception as exc:
        # Retry with exponential backoff
        logger.error(f"Error processing withdrawal {transaction_id}: {exc}")
        # Calculate backoff delay: 2^retry_count seconds, minimum 1 second
        retry_count = self.request.retries
        backoff = 2**retry_count
        raise self.retry(exc=exc, countdown=backoff)


def _simulate_gateway_processing(amount, account_number):
    """
    Simulate payment gateway processing.
    In production, this would be replaced with actual gateway API calls.
    """
    # Simulate 90% success rate
    import random

    success = random.random() < 0.9

    if success:
        logger.info(f"Withdrawal {account_number}: Gateway processing succeeded")
    else:
        logger.warning(f"Withdrawal {account_number}: Gateway processing failed")

    return success


def process_successful_withdrawal(wallet, transaction_obj, amount, currency):
    """Process a successful withdrawal."""
    # Unlock funds (they will be deducted permanently)
    wallet.unlock_funds(amount)

    # Mark transaction as done
    transaction_obj.status = TransactionStatus.DONE
    transaction_obj.processed_at = timezone.now()
    transaction_obj.save()

    # Create ledger entry for unlock
    LedgerEntry.objects.create(
        wallet=wallet,
        transaction=transaction_obj,
        amount=-amount,
        type="unlock",
        balance_after=wallet.available_balance,
    )

    logger.info(f"Withdrawal {transaction_obj.id} completed successfully")


def process_failed_withdrawal(wallet, transaction_obj, amount, currency):
    """Process a failed withdrawal."""
    # Unlock funds (return to available balance)
    wallet.unlock_funds(amount)

    # Mark transaction as failed
    transaction_obj.status = TransactionStatus.FAILED
    transaction_obj.processed_at = timezone.now()
    transaction_obj.save()

    # Create ledger entry for unlock
    LedgerEntry.objects.create(
        wallet=wallet,
        transaction=transaction_obj,
        amount=-amount,
        type="unlock",
        balance_after=wallet.available_balance,
    )

    logger.info(f"Withdrawal {transaction_obj.id} failed, funds returned")
