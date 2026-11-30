from django.contrib import admin

from .models import LedgerEntry, Transaction, Wallet


@admin.register(Wallet)
class WalletAdmin(admin.ModelAdmin):
    list_display = ["user", "currency", "available_balance", "locked_balance"]
    list_filter = ["currency"]
    search_fields = ["user__username", "currency"]


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ["type", "status", "amount", "currency", "external_id"]
    list_filter = ["type", "status"]
    search_fields = ["external_id", "user__username"]
    readonly_fields = []
    date_hierarchy = "created_at"


@admin.register(LedgerEntry)
class LedgerEntryAdmin(admin.ModelAdmin):
    list_display = [
        "wallet",
        "transaction",
        "amount",
        "type",
        "balance_after",
        "created_at",
    ]
    list_filter = ["type", "created_at"]
    search_fields = ["wallet__user__username"]
    readonly_fields = ["balance_after", "created_at"]
    date_hierarchy = "created_at"
