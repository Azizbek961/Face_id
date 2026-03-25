from django.contrib import admin
from django.utils.html import format_html

from .models import Device, DeviceLog


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ("ip_address", "name", "serial_number", "last_seen_at", "is_active")
    search_fields = ("ip_address", "name", "serial_number")
    list_filter = ("is_active",)


@admin.register(DeviceLog)
class DeviceLogAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "event_type", "user", "attendance", "device_ip", "processing_status")
    list_filter = ("processing_status", "event_type")
    search_fields = ("user__full_name", "user__face_id", "device_ip")
    readonly_fields = ("captured_face_preview",)

    @admin.display(description="Captured image")
    def captured_face_preview(self, obj):
        if not obj.captured_face_image:
            return "-"
        return format_html('<img src="{}" style="max-height: 180px; border-radius: 14px;" />', obj.captured_face_image.url)
