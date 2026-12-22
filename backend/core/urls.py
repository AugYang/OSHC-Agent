from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from rest_framework.routers import SimpleRouter
from claims.views import Claims
from insurance.views import Policies
from accounts.views import CurrentAccountView
from common.views import HealthView

handler404 = "common.exceptions.not_found"
handler500 = "common.exceptions.server_error"

insurance_api = SimpleRouter()
insurance_api.register("policies", Policies)
insurance_api.register("claims", Claims)

api = [
    path("", include(insurance_api.urls)),
    path("", include("appointments.urls")),
    path("health/", HealthView.as_view(), name="health"),
    path("auth/token/", TokenObtainPairView.as_view(), name="token"),
    path("auth/token/refresh/", TokenRefreshView.as_view(), name="refresh"),
    path("me/", CurrentAccountView.as_view(), name="me"),
    path("schema/", SpectacularAPIView.as_view(), name="schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger"),
]

urlpatterns = [
    path("api/health/", HealthView.as_view(schema=None)),
    path("api/v1/", include(api)),
]
