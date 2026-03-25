from django.urls import path

from .views import UserDetailAPIView, UserListCreateAPIView

urlpatterns = [
    path("", UserListCreateAPIView.as_view(), name="api-users"),
    path("<int:pk>/", UserDetailAPIView.as_view(), name="api-user-detail"),
]
