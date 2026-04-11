from django.utils import timezone
from rest_framework import serializers

from .models import Attendance, Schedule


class ScheduleSerializer(serializers.ModelSerializer):
    user_full_name = serializers.CharField(source="user.full_name", read_only=True)

    class Meta:
        model = Schedule
        fields = (
            "id",
            "user",
            "user_full_name",
            "expected_check_in",
            "expected_check_out",
            "days_of_week",
        )


class AttendanceRecordSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(source="user.full_name", read_only=True)
    role = serializers.CharField(source="user.role", read_only=True)
    role_display = serializers.CharField(source="user.get_role_display", read_only=True)
    class_name = serializers.CharField(source="user.class_name", read_only=True)
    face_id = serializers.CharField(source="user.face_id", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    status_display = serializers.SerializerMethodField()
    schedule_expected_check_in = serializers.TimeField(source="schedule.expected_check_in", read_only=True)
    schedule_expected_check_out = serializers.TimeField(source="schedule.expected_check_out", read_only=True)
    image_url = serializers.SerializerMethodField()
    total_duration_minutes = serializers.SerializerMethodField()

    class Meta:
        model = Attendance
        fields = (
            "id",
            "date",
            "check_in",
            "check_out",
            "status",
            "status_display",
            "late_minutes",
            "early_exit_minutes",
            "schedule_expected_check_in",
            "schedule_expected_check_out",
            "full_name",
            "role",
            "role_display",
            "class_name",
            "phone_number",
            "face_id",
            "last_device_ip",
            "image_url",
            "total_duration_minutes",
        )

    def get_status_display(self, obj):
        return "Absent" if obj is None else obj.get_status_display()

    def get_image_url(self, obj):
        request = self.context.get("request")
        if not obj.captured_face_image:
            return None
        url = obj.captured_face_image.url
        return request.build_absolute_uri(url) if request else url

    def get_total_duration_minutes(self, obj):
        if not obj.total_duration:
            return None
        return int(obj.total_duration.total_seconds() // 60)


class AttendanceSnapshotSerializer(serializers.Serializer):
    date = serializers.DateField()
    full_name = serializers.CharField(source="user.full_name")
    role = serializers.CharField(source="user.role")
    role_display = serializers.CharField(source="user.get_role_display")
    class_name = serializers.CharField(source="user.class_name")
    phone_number = serializers.CharField(source="user.phone_number")
    user_id = serializers.IntegerField(source="user.id")
    attendance_id = serializers.SerializerMethodField()
    check_in = serializers.DateTimeField(allow_null=True)
    check_out = serializers.DateTimeField(allow_null=True)
    status = serializers.CharField(source="derived_status")
    image_url = serializers.SerializerMethodField()

    def get_attendance_id(self, obj):
        return obj.attendance.pk if obj.attendance else None

    def get_image_url(self, obj):
        if not obj.attendance or not obj.attendance.captured_face_image:
            return None
        request = self.context.get("request")
        url = obj.attendance.captured_face_image.url
        return request.build_absolute_uri(url) if request else url


class AttendanceDetailSerializer(serializers.ModelSerializer):
    user = serializers.SerializerMethodField()
    device_logs = serializers.SerializerMethodField()
    image_url = serializers.SerializerMethodField()
    total_duration_minutes = serializers.SerializerMethodField()

    class Meta:
        model = Attendance
        fields = (
            "id",
            "date",
            "check_in",
            "check_out",
            "status",
            "late_minutes",
            "early_exit_minutes",
            "last_device_ip",
            "last_raw_event",
            "image_url",
            "total_duration_minutes",
            "user",
            "device_logs",
        )

    def get_user(self, obj):
        return {
            "id": obj.user_id,
            "full_name": obj.user.full_name,
            "role": obj.user.role,
            "role_display": obj.user.get_role_display(),
            "class_name": obj.user.class_name,
            "phone_number": obj.user.phone_number,
        }

    def get_device_logs(self, obj):
        logs = []
        request = self.context.get("request")
        for log in obj.device_logs.select_related("device").order_by("-timestamp"):
            image_url = None
            if log.captured_face_image:
                image_url = request.build_absolute_uri(log.captured_face_image.url) if request else log.captured_face_image.url
            logs.append(
                {
                    "id": log.pk,
                    "timestamp": timezone.localtime(log.timestamp),
                    "device_ip": log.device_ip,
                    "event_type": log.event_type,
                    "processing_status": log.processing_status,
                    "note": log.note,
                    "raw_data": log.raw_data,
                    "image_url": image_url,
                }
            )
        return logs

    def get_image_url(self, obj):
        request = self.context.get("request")
        if not obj.captured_face_image:
            return None
        return request.build_absolute_uri(obj.captured_face_image.url) if request else obj.captured_face_image.url

    def get_total_duration_minutes(self, obj):
        if not obj.total_duration:
            return None
        return int(obj.total_duration.total_seconds() // 60)
