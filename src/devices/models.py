from django.conf import settings
from django.db import models


class Device(models.Model):
    name = models.CharField(max_length=255, blank=True)
    ip_address = models.GenericIPAddressField(unique=True)
    serial_number = models.CharField(max_length=128, blank=True)
    is_active = models.BooleanField(default=True)
    last_seen_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("ip_address",)

    def __str__(self):
        return self.name or self.ip_address


class DeviceLog(models.Model):
    class ProcessingStatus(models.TextChoices):
        PROCESSED = "processed", "Processed"
        DUPLICATE = "duplicate", "Duplicate"
        UNKNOWN_USER = "unknown_user", "Unknown user"
        IGNORED = "ignored", "Ignored"
        INVALID = "invalid", "Invalid"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="device_logs",
    )
    attendance = models.ForeignKey(
        "attendance.Attendance",
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="device_logs",
    )
    device = models.ForeignKey(
        Device,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="logs",
    )
    raw_data = models.JSONField()
    captured_face_image = models.ImageField(upload_to="device_logs/captures/%Y/%m/%d/", blank=True)
    timestamp = models.DateTimeField()
    device_ip = models.GenericIPAddressField(blank=True, null=True)
    event_type = models.CharField(max_length=100, default="faceRecognition")
    processing_status = models.CharField(
        max_length=30,
        choices=ProcessingStatus.choices,
        default=ProcessingStatus.PROCESSED,
    )
    note = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-timestamp",)

    def __str__(self):
        return f"{self.event_type} @ {self.timestamp}"
