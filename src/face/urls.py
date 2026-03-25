"""
URL configuration for face project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

from attendance.views import AttendanceDetailView, AttendanceView, DashboardView, ScheduleDeleteView, ScheduleView
from users.views import UserCreateView, UserDeleteView, UserListView, UserSyncView, UserUpdateView, send_test_telegram_view

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("django.contrib.auth.urls")),
    path("", DashboardView.as_view(), name="dashboard"),
    path("users/", UserListView.as_view(), name="users"),
    path("users/add/", UserCreateView.as_view(), name="user-add"),
    path("users/<int:pk>/edit/", UserUpdateView.as_view(), name="user-edit"),
    path("users/<int:pk>/delete/", UserDeleteView.as_view(), name="user-delete"),
    path("users/<int:pk>/sync/", UserSyncView.as_view(), name="user-sync"),
    path("send-test-telegram/<int:user_id>/", send_test_telegram_view, name="send-test-telegram"),
    path("schedule/", ScheduleView.as_view(), name="schedule"),
    path("schedule/<int:pk>/delete/", ScheduleDeleteView.as_view(), name="schedule-delete"),
    path("attendance/", AttendanceView.as_view(), name="attendance"),
    path("attendance/<int:pk>/", AttendanceDetailView.as_view(), name="attendance-detail"),
    path("api/users/", include("users.urls")),
    path("api/attendance/", include("attendance.urls")),
    path("api/hikvision/", include("devices.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
