from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", include("health.urls")),
    path("api/v1/", include("weather.urls")),
    path("api/v1/conversations/", include("agents.urls")),
]
