from django.conf import settings
from django.db import models


class Schedule(models.Model):
    class Weekday(models.TextChoices):
        MONDAY = "Mon", "Monday"
        TUESDAY = "Tue", "Tuesday"
        WEDNESDAY = "Wed", "Wednesday"
        THURSDAY = "Thu", "Thursday"
        FRIDAY = "Fri", "Friday"
        SATURDAY = "Sat", "Saturday"
        SUNDAY = "Sun", "Sunday"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="schedules")
    expected_check_in = models.TimeField()
    expected_check_out = models.TimeField()
    days_of_week = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("user__full_name", "expected_check_in")

    def __str__(self):
        return f"{self.user} schedule"


class Attendance(models.Model):
    class Status(models.TextChoices):
        ON_TIME = "on_time", "On Time"
        LATE = "late", "Late"
        EARLY_EXIT = "early_exit", "Early Exit"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="attendance_records")
    date = models.DateField()
    check_in = models.DateTimeField(blank=True, null=True)
    check_out = models.DateTimeField(blank=True, null=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ON_TIME)
    late_minutes = models.PositiveIntegerField(default=0)
    early_exit_minutes = models.PositiveIntegerField(default=0)
    last_device_ip = models.GenericIPAddressField(blank=True, null=True)
    captured_face_image = models.ImageField(upload_to="attendance/captures/%Y/%m/%d/", blank=True)
    last_raw_event = models.JSONField(default=dict, blank=True)
    check_in_notified_at = models.DateTimeField(blank=True, null=True)
    check_out_notified_at = models.DateTimeField(blank=True, null=True)
    schedule = models.ForeignKey(
        Schedule,
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
        related_name="attendance_records",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-date", "user__full_name")
        constraints = [
            models.UniqueConstraint(fields=("user", "date"), name="uniq_attendance_user_date"),
        ]

    def __str__(self):
        return f"{self.user} - {self.date}"

    @property
    def total_duration(self):
        if not self.check_in or not self.check_out:
            return None
        return self.check_out - self.check_in


class AttendanceNotification(models.Model):
    class Action(models.TextChoices):
        CHECK_IN = "IN", "Check-in"
        CHECK_OUT = "OUT", "Check-out"

    class DeliveryStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        SENT = "sent", "Sent"
        FAILED = "failed", "Failed"

    attendance = models.ForeignKey(Attendance, on_delete=models.CASCADE, related_name="notifications")
    action = models.CharField(max_length=3, choices=Action.choices)
    recipient_chat_id = models.CharField(max_length=32)
    recipient_label = models.CharField(max_length=255, blank=True)
    delivery_status = models.CharField(max_length=20, choices=DeliveryStatus.choices, default=DeliveryStatus.PENDING)
    last_error = models.CharField(max_length=255, blank=True)
    sent_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("attendance", "action", "recipient_chat_id"),
                name="uniq_attendance_action_recipient",
            ),
        ]

    def __str__(self):
        return f"{self.attendance_id}:{self.action}:{self.recipient_chat_id}"
