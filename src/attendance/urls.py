from django.urls import path

from .views import AttendanceDetailAPIView, AttendanceListAPIView, ScheduleDetailAPIView, ScheduleListCreateAPIView

urlpatterns = [
    path("", AttendanceListAPIView.as_view(), name="api-attendance"),
    path("<int:pk>/", AttendanceDetailAPIView.as_view(), name="api-attendance-detail"),
    path("schedules/", ScheduleListCreateAPIView.as_view(), name="api-schedules"),
    path("schedules/<int:pk>/", ScheduleDetailAPIView.as_view(), name="api-schedule-detail"),
]
