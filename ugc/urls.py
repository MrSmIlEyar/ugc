"""Root URL configuration for the project."""

from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path

from apps.surveys.views import SignUpView
from ugc.views import HealthcheckView


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", HealthcheckView.as_view(), name="healthcheck"),
    path("accounts/login/", auth_views.LoginView.as_view(), name="login"),
    path("accounts/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("accounts/signup/", SignUpView.as_view(), name="signup"),
    path("", include("apps.surveys.urls")),
]
