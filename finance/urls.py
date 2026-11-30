from rest_framework import routers

from finance.views import TransferView, WebhookView, WithdrawalView

app_name = "auth"
router = routers.SimpleRouter()
router.register(r"transfers", TransferView, basename="transfers")
router.register(r"webhooks", WebhookView, basename="webhooks")
router.register(r"withdrawals", WithdrawalView, basename="withdrawal")

urlpatterns = router.urls
