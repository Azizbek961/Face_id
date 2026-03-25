from django.urls import path

from .views import HikvisionEventWebhookAPIView, HikvisionMockEventAPIView

urlpatterns = [
    path("event/", HikvisionEventWebhookAPIView.as_view(), name="hikvision-event"),
    path("mock-event/", HikvisionMockEventAPIView.as_view(), name="hikvision-mock-event"),
]
