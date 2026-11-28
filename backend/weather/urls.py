from django.urls import path

from weather.views import (
    CitiesView,
    CityResolveView,
    DashboardView,
    ExportView,
    MonitorView,
    RefreshView,
    WeatherHistoryView,
)

urlpatterns = [
    path("cities/resolve/", CityResolveView.as_view()),
    path("cities/", CitiesView.as_view()),
    path("weather/", WeatherHistoryView.as_view()),
    path("dashboard-data/", DashboardView.as_view()),
    path("weather/refresh/", RefreshView.as_view()),
    path("weather/monitor/", MonitorView.as_view()),
    path("weather/export/", ExportView.as_view()),
]
