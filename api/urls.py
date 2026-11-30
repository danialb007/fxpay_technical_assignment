from django.urls import include, path
from rest_framework import routers

app_name = "api"

urlpatterns = [
    path(
        "auth/",
        include("authentication.urls"),
    ),
    path(
        "",
        include("finance.urls"),
    ),
]

router = routers.SimpleRouter()
urlpatterns += router.urls
