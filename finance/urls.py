from rest_framework import routers

from finance.views import TransactionView, TransferView, WebhookView, WithdrawalView

app_name = "auth"
router = routers.SimpleRouter()
router.register(r"transactions", TransactionView, basename="transactions")
router.register(r"transfers", TransferView, basename="transfers")
router.register(r"webhooks", WebhookView, basename="webhooks")
router.register(r"withdrawals", WithdrawalView, basename="withdrawals")

urlpatterns = router.urls
