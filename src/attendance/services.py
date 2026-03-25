from dataclasses import dataclass
from datetime import datetime, timedelta
import logging

from django.conf import settings
from django.db import transaction
from django.db.models import Prefetch, Q
from django.utils import timezone

from attendance.tasks import enqueue_attendance_telegram_notification
from devices.models import Device, DeviceLog
from devices.services import build_face_capture_file
from users.models import User

from .models import Attendance, Schedule

WEEKDAY_CODES = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AttendanceSnapshot:
    user: User
    attendance: Attendance | None
    date: datetime.date
    derived_status: str
    check_in: datetime | None
    check_out: datetime | None
    display_time: datetime | None

    @property
    def is_absent(self):
        return self.attendance is None


def ensure_localized_event_time(event_time):
    if event_time is None:
        return timezone.localtime()
    if timezone.is_naive(event_time):
        return timezone.make_aware(event_time, timezone.get_current_timezone())
    return timezone.localtime(event_time)


def _schedule_attendance_telegram_notification(*, attendance, action, device_ip=""):
    if action not in {"IN", "OUT"}:
        return
    if not attendance or not attendance.user_id:
        return
    transaction.on_commit(
        lambda user_id=attendance.user_id, attendance_id=attendance.pk, action_value=action, device_ip_value=device_ip: enqueue_attendance_telegram_notification(
            user_id=user_id,
            attendance_id=attendance_id,
            action=action_value,
            device_ip=device_ip_value,
        )
    )


def get_schedule_for_date(user, target_date):
    weekday_code = WEEKDAY_CODES[target_date.weekday()]
    schedules = Schedule.objects.filter(user=user)
    for schedule in schedules:
        if not schedule.days_of_week or weekday_code in schedule.days_of_week:
            return schedule
    return None


def _combine_schedule_time(target_date, target_time):
    return timezone.make_aware(datetime.combine(target_date, target_time), timezone.get_current_timezone())


def _minutes_over(actual_time, expected_time):
    diff = actual_time - expected_time
    return max(0, int(diff.total_seconds() // 60))


def _apply_attendance_status(attendance):
    if attendance.late_minutes > 0:
        attendance.status = Attendance.Status.LATE
    elif attendance.early_exit_minutes > 0:
        attendance.status = Attendance.Status.EARLY_EXIT
    else:
        attendance.status = Attendance.Status.ON_TIME


def update_attendance_status(attendance, *, is_check_in=False, is_check_out=False):
    schedule = attendance.schedule or get_schedule_for_date(attendance.user, attendance.date)
    attendance.schedule = schedule
    if not schedule:
        attendance.late_minutes = 0
        attendance.early_exit_minutes = 0
        attendance.status = Attendance.Status.ON_TIME
        return attendance

    grace_minutes = max(0, int(settings.ATTENDANCE_GRACE_PERIOD_MINUTES))
    grace_delta = timedelta(minutes=grace_minutes)

    if is_check_in and attendance.check_in:
        expected_check_in = _combine_schedule_time(attendance.date, schedule.expected_check_in) + grace_delta
        attendance.late_minutes = _minutes_over(attendance.check_in, expected_check_in)

    if is_check_out and attendance.check_out:
        expected_check_out = _combine_schedule_time(attendance.date, schedule.expected_check_out) - grace_delta
        attendance.early_exit_minutes = _minutes_over(expected_check_out, attendance.check_out)

    _apply_attendance_status(attendance)
    return attendance


def _get_or_create_device(normalized_event, event_time):
    device_ip = normalized_event.get("device_ip", "")
    if not device_ip:
        return None
    device, _ = Device.objects.get_or_create(
        ip_address=device_ip,
        defaults={
            "name": normalized_event.get("device_name", device_ip),
            "serial_number": normalized_event.get("serial_number", ""),
        },
    )
    device.name = normalized_event.get("device_name") or device.name or device_ip
    device.serial_number = normalized_event.get("serial_number") or device.serial_number
    device.last_seen_at = event_time
    device.save(update_fields=["name", "serial_number", "last_seen_at"])
    return device


def _is_duplicate_event(*, user, employee_no, event_time, device_ip):
    duplicate_window = timedelta(seconds=settings.ATTENDANCE_DUPLICATE_WINDOW_SECONDS)
    duplicate_query = DeviceLog.objects.filter(
        timestamp__gte=event_time - duplicate_window,
        timestamp__lte=event_time + duplicate_window,
    )
    if user:
        duplicate_query = duplicate_query.filter(user=user)
    else:
        duplicate_query = duplicate_query.filter(
            Q(raw_data__employeeNo=employee_no) | Q(raw_data__employeeNoString=employee_no)
        )
    if device_ip:
        duplicate_query = duplicate_query.filter(device_ip=device_ip)
    return duplicate_query.exists()


def _attach_face_capture(*, attendance, device_log, normalized_event):
    face_image_data = normalized_event.get("face_image_data")
    image_file = build_face_capture_file(face_image_data, prefix=f"attendance-{attendance.user_id}-{attendance.date}")
    if not image_file:
        return
    file_name, content_file = image_file
    attendance.captured_face_image.save(file_name, content_file, save=False)
    content_file.seek(0)
    device_log.captured_face_image.save(file_name, content_file, save=False)


def mark_attendance_from_event(normalized_event, raw_payload):
    employee_no = normalized_event["employee_no"]
    event_time = ensure_localized_event_time(normalized_event["event_time"])
    event_date = timezone.localdate(event_time)
    device_ip = normalized_event.get("device_ip", "")
    event_type = normalized_event.get("event_type", "faceRecognition")

    user = User.objects.filter(face_id=employee_no).first()
    device = _get_or_create_device(normalized_event, event_time)
    is_duplicate = _is_duplicate_event(user=user, employee_no=employee_no, event_time=event_time, device_ip=device_ip)

    with transaction.atomic():
        device_log = DeviceLog.objects.create(
            user=user,
            device=device,
            raw_data=raw_payload,
            timestamp=event_time,
            device_ip=device_ip or None,
            event_type=event_type,
            processing_status=DeviceLog.ProcessingStatus.PROCESSED,
        )

        if not user:
            device_log.processing_status = DeviceLog.ProcessingStatus.UNKNOWN_USER
            device_log.note = "No user matches the incoming employeeNo."
            device_log.save(update_fields=["processing_status", "note"])
            return {"device_log": device_log, "attendance": None, "status": device_log.processing_status, "action": "ignored"}

        if is_duplicate:
            device_log.processing_status = DeviceLog.ProcessingStatus.DUPLICATE
            device_log.note = "Duplicate scan skipped within configured window."
            device_log.save(update_fields=["processing_status", "note"])
            return {"device_log": device_log, "attendance": None, "status": device_log.processing_status, "action": "duplicate"}

        attendance, _ = Attendance.objects.select_for_update().get_or_create(user=user, date=event_date)
        if attendance.schedule_id is None:
            attendance.schedule = get_schedule_for_date(user, event_date)

        action = "ignored"
        note = "Additional scan ignored because attendance already has IN/OUT."
        processing_status = DeviceLog.ProcessingStatus.PROCESSED

        if attendance.check_in is None:
            attendance.check_in = event_time
            action = "IN"
            note = "First scan recorded as check-in."
            update_attendance_status(attendance, is_check_in=True)
        elif attendance.check_out is None and event_time > attendance.check_in:
            attendance.check_out = event_time
            action = "OUT"
            note = "Second scan recorded as check-out."
            update_attendance_status(attendance, is_check_out=True)
        else:
            processing_status = DeviceLog.ProcessingStatus.IGNORED
            if attendance.check_out is not None:
                note = "Attendance already has check-out; additional scan ignored."
            else:
                note = "Event timestamp was before or equal to check-in; scan ignored."

        attendance.last_device_ip = device_ip or attendance.last_device_ip
        attendance.last_raw_event = raw_payload or {}
        device_log.attendance = attendance
        _attach_face_capture(attendance=attendance, device_log=device_log, normalized_event=normalized_event)
        attendance.save()
        device_log.processing_status = processing_status
        device_log.note = note
        device_log.save()
        _schedule_attendance_telegram_notification(attendance=attendance, action=action, device_ip=device_ip)

    logger.info(
        "Attendance processed for user_id=%s action=%s status=%s attendance_id=%s",
        user.pk,
        action,
        processing_status,
        attendance.pk,
    )
    return {"device_log": device_log, "attendance": attendance, "status": processing_status, "action": action}


def attendance_queryset(selected_date=None, class_name=None, role=None, status_value=None):
    if isinstance(selected_date, str):
        selected_date = datetime.fromisoformat(selected_date).date()
    selected_date = selected_date or timezone.localdate()
    queryset = Attendance.objects.select_related("user", "schedule").prefetch_related(
        Prefetch("device_logs", queryset=DeviceLog.objects.select_related("device").order_by("-timestamp"))
    ).filter(date=selected_date)
    if class_name:
        queryset = queryset.filter(user__class_name__iexact=class_name.strip())
    if role:
        queryset = queryset.filter(user__role=role)
    if status_value and status_value != "absent":
        queryset = queryset.filter(status=status_value)
    return queryset.order_by("date", "check_in", "check_out", "user__full_name")


def build_attendance_snapshots(*, selected_date=None, class_name=None, role=None, status_value=None, search=None):
    if isinstance(selected_date, str):
        selected_date = datetime.fromisoformat(selected_date).date()
    selected_date = selected_date or timezone.localdate()

    users = User.objects.order_by("role", "class_name", "full_name")
    if class_name:
        users = users.filter(class_name__iexact=class_name.strip())
    if role:
        users = users.filter(role=role)
    if search:
        users = users.filter(
            Q(full_name__icontains=search)
            | Q(face_id__icontains=search)
            | Q(class_name__icontains=search)
            | Q(phone_number__icontains=search)
        )

    attendance_map = {
        attendance.user_id: attendance
        for attendance in attendance_queryset(selected_date=selected_date, class_name=class_name, role=role)
    }
    snapshots = []
    for user in users:
        attendance = attendance_map.get(user.pk)
        derived_status = "absent" if attendance is None else attendance.status
        if status_value and derived_status != status_value:
            continue
        display_time = None
        if attendance:
            display_time = attendance.check_in or attendance.check_out
        snapshots.append(
            AttendanceSnapshot(
                user=user,
                attendance=attendance,
                date=selected_date,
                derived_status=derived_status,
                check_in=getattr(attendance, "check_in", None),
                check_out=getattr(attendance, "check_out", None),
                display_time=display_time,
            )
        )
    return sorted(
        snapshots,
        key=lambda snapshot: (
            snapshot.date,
            snapshot.display_time or timezone.make_aware(datetime.combine(snapshot.date, datetime.min.time())),
            snapshot.user.full_name.lower(),
        ),
    )
