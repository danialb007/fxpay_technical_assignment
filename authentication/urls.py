from rest_framework import routers

from authentication.views import LoginView, UserView

app_name = "auth"
router = routers.SimpleRouter()
router.register(r"login", LoginView, basename="login")
router.register(r"user", UserView, basename="user")

urlpatterns = router.urls
