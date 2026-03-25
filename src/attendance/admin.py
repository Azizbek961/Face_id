from django.contrib import admin
from django.utils.html import format_html

from devices.models import DeviceLog

from .models import Attendance, AttendanceNotification, Schedule


class DeviceLogInline(admin.TabularInline):
    model = DeviceLog
    extra = 0
    fields = ("timestamp", "device_ip", "event_type", "processing_status", "image_preview", "raw_data")
    readonly_fields = fields
    can_delete = False

    @admin.display(description="Captured image")
    def image_preview(self, obj):
        if not obj.captured_face_image:
            return "-"
        return format_html('<img src="{}" style="height: 72px; border-radius: 10px;" />', obj.captured_face_image.url)


class AttendanceNotificationInline(admin.TabularInline):
    model = AttendanceNotification
    extra = 0
    fields = ("action", "recipient_chat_id", "recipient_label", "delivery_status", "sent_at", "last_error")
    readonly_fields = fields
    can_delete = False


@admin.register(Schedule)
class ScheduleAdmin(admin.ModelAdmin):
    list_display = ("user", "expected_check_in", "expected_check_out", "formatted_days")
    list_filter = ("user__role", "user__class_name")
    search_fields = ("user__full_name", "user__face_id", "user__class_name")

    @admin.display(description="Days")
    def formatted_days(self, obj):
        return ", ".join(obj.days_of_week) if obj.days_of_week else "Every day"


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = (
        "user_full_name",
        "user_role",
        "user_class_name",
        "date",
        "check_in",
        "check_out",
        "status",
        "total_duration_display",
    )
    list_filter = ("date", "status", "user__role", "user__class_name")
    search_fields = ("user__full_name", "user__face_id", "user__class_name", "user__phone_number")
    readonly_fields = (
        "user_full_name",
        "user_role",
        "user_class_name",
        "user_phone_number",
        "total_duration_display",
        "captured_face_preview",
        "last_raw_event",
    )
    inlines = (DeviceLogInline, AttendanceNotificationInline)
    fieldsets = (
        (
            "User Info",
            {
                "fields": (
                    "user",
                    "user_full_name",
                    "user_role",
                    "user_class_name",
                    "user_phone_number",
                )
            },
        ),
        (
            "Attendance Info",
            {
                "fields": (
                    "date",
                    "check_in",
                    "check_out",
                    "total_duration_display",
                    "status",
                    "late_minutes",
                    "early_exit_minutes",
                )
            },
        ),
        (
            "Device Info",
            {
                "fields": (
                    "last_device_ip",
                    "captured_face_image",
                    "captured_face_preview",
                    "last_raw_event",
                )
            },
        ),
    )

    @admin.display(description="Full name")
    def user_full_name(self, obj):
        return obj.user.full_name

    @admin.display(description="Role")
    def user_role(self, obj):
        return obj.user.get_role_display()

    @admin.display(description="Class")
    def user_class_name(self, obj):
        return obj.user.class_name or "-"

    @admin.display(description="Phone number")
    def user_phone_number(self, obj):
        return obj.user.phone_number or "-"

    @admin.display(description="Total duration")
    def total_duration_display(self, obj):
        if not obj.total_duration:
            return "-"
        total_seconds = int(obj.total_duration.total_seconds())
        hours, remainder = divmod(total_seconds, 3600)
        minutes = remainder // 60
        return f"{hours}h {minutes}m"

    @admin.display(description="Captured image")
    def captured_face_preview(self, obj):
        if not obj.captured_face_image:
            return "-"
        return format_html('<img src="{}" style="max-height: 180px; border-radius: 14px;" />', obj.captured_face_image.url)
