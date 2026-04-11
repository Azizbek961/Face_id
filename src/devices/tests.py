import shutil
import json
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from attendance.models import Attendance, Schedule
from attendance.services import mark_attendance_from_event

from .hikvision_service import sync_user
from .models import DeviceLog

TEST_GIF = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
    b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00"
    b"\x00\x02\x02D\x01\x00;"
)
TEST_GIF_BASE64 = "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAICRAEAOw=="


@override_settings(HIKVISION_ENROLLMENT_TEST_MODE=True, TELEGRAM_TASKS_EAGER=True, HIKVISION_ALLOWED_IPS=set())
class HikvisionWebhookTests(TestCase):
    def setUp(self):
        self.media_root = Path(__file__).resolve().parent.parent / "test_media_devices"
        self.media_root.mkdir(exist_ok=True)
        self.override_media = override_settings(MEDIA_ROOT=self.media_root)
        self.override_media.enable()
        self.user = get_user_model().objects.create_user(
            username="ali",
            password="pass12345",
            full_name="Ali Valiyev",
            role="student",
            face_id="12345",
            class_name="10-A",
            phone_number="+998901234567",
            telegram_chat_id="123456789",
            telegram_username="ali_valiyev",
        )
        self.admin = get_user_model().objects.create_user(
            username="admin",
            password="adminpass123",
            full_name="Admin User",
            role="teacher",
            face_id="A-1",
            is_staff=True,
        )
        Schedule.objects.create(
            user=self.user,
            expected_check_in=timezone.datetime(2026, 1, 1, 8, 0).time(),
            expected_check_out=timezone.datetime(2026, 1, 1, 17, 0).time(),
            days_of_week=["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
        )
        self.client = APIClient()

    def tearDown(self):
        self.override_media.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)

    def test_webhook_marks_in_and_out(self):
        now = timezone.now()
        first_scan = {
            "eventType": "faceRecognition",
            "employeeNo": "12345",
            "name": "Ali Valiyev",
            "time": now.isoformat(),
            "deviceIP": "192.168.1.100",
        }
        second_scan = {
            **first_scan,
            "time": (now + timedelta(minutes=5)).isoformat(),
        }

        first_response = self.client.post("/api/hikvision/event/", first_scan, format="json")
        second_response = self.client.post("/api/hikvision/event/", second_scan, format="json")

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(first_response.json()["action"], "IN")
        self.assertEqual(second_response.json()["action"], "OUT")

        attendance = Attendance.objects.get(user=self.user, date=timezone.localdate())
        self.assertIsNotNone(attendance.check_in)
        self.assertIsNotNone(attendance.check_out)

    @patch("attendance.telegram.TelegramService.send_message")
    def test_webhook_saves_attendance_and_sends_telegram(self, send_message_mock):
        send_message_mock.return_value.success = True
        send_message_mock.return_value.message = "sent"
        event_time = timezone.now()

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                "/api/hikvision/event/",
                {
                    "eventType": "faceRecognition",
                    "employeeNo": "12345",
                    "name": "Ali Valiyev",
                    "time": event_time.isoformat(),
                    "deviceIP": "192.168.1.100",
                },
                format="json",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["action"], "IN")
        attendance = Attendance.objects.get(user=self.user, date=event_time.date())
        self.assertIsNotNone(attendance.check_in)
        send_message_mock.assert_called_once()
        sent_kwargs = send_message_mock.call_args.kwargs
        self.assertEqual(sent_kwargs["chat_id"], self.user.telegram_chat_id)
        self.assertIn("Ali Valiyev", sent_kwargs["text"])
        self.assertIn("192.168.1.100", sent_kwargs["text"])

    @patch("attendance.services.enqueue_attendance_telegram_notification")
    def test_service_schedules_telegram_after_check_in_save(self, enqueue_mock):
        event_time = timezone.now()

        with self.captureOnCommitCallbacks(execute=True):
            result = mark_attendance_from_event(
                {
                    "event_type": "faceRecognition",
                    "employee_no": "12345",
                    "name": "Ali Valiyev",
                    "event_time": event_time,
                    "device_ip": "192.168.1.100",
                },
                {
                    "eventType": "faceRecognition",
                    "employeeNo": "12345",
                    "name": "Ali Valiyev",
                    "time": event_time.isoformat(),
                    "deviceIP": "192.168.1.100",
                },
            )

        self.assertEqual(result["action"], "IN")
        attendance = Attendance.objects.get(user=self.user, date=event_time.date())
        enqueue_mock.assert_called_once_with(
            user_id=self.user.pk,
            attendance_id=attendance.pk,
            action="IN",
            device_ip="192.168.1.100",
        )

    @patch("attendance.services.enqueue_attendance_telegram_notification")
    def test_service_schedules_telegram_after_check_out_save(self, enqueue_mock):
        check_in_time = timezone.now()
        check_out_time = check_in_time + timedelta(minutes=5)

        with self.captureOnCommitCallbacks(execute=True):
            first_result = mark_attendance_from_event(
                {
                    "event_type": "faceRecognition",
                    "employee_no": "12345",
                    "name": "Ali Valiyev",
                    "event_time": check_in_time,
                    "device_ip": "192.168.1.100",
                },
                {
                    "eventType": "faceRecognition",
                    "employeeNo": "12345",
                    "name": "Ali Valiyev",
                    "time": check_in_time.isoformat(),
                    "deviceIP": "192.168.1.100",
                },
            )
            second_result = mark_attendance_from_event(
                {
                    "event_type": "faceRecognition",
                    "employee_no": "12345",
                    "name": "Ali Valiyev",
                    "event_time": check_out_time,
                    "device_ip": "192.168.1.100",
                },
                {
                    "eventType": "faceRecognition",
                    "employeeNo": "12345",
                    "name": "Ali Valiyev",
                    "time": check_out_time.isoformat(),
                    "deviceIP": "192.168.1.100",
                },
            )

        self.assertEqual(first_result["action"], "IN")
        self.assertEqual(second_result["action"], "OUT")
        attendance = Attendance.objects.get(user=self.user, date=check_in_time.date())
        self.assertEqual(enqueue_mock.call_count, 2)
        self.assertEqual(
            enqueue_mock.call_args_list[1].kwargs,
            {
                "user_id": self.user.pk,
                "attendance_id": attendance.pk,
                "action": "OUT",
                "device_ip": "192.168.1.100",
            },
        )

    def test_webhook_skips_duplicates(self):
        event_time = timezone.now()
        payload = {
            "eventType": "faceRecognition",
            "employeeNo": "12345",
            "name": "Ali Valiyev",
            "time": event_time.isoformat(),
            "deviceIP": "192.168.1.100",
        }

        self.client.post("/api/hikvision/event/", payload, format="json")
        duplicate_response = self.client.post("/api/hikvision/event/", payload, format="json")

        self.assertEqual(duplicate_response.status_code, 200)
        self.assertEqual(duplicate_response.json()["status"], DeviceLog.ProcessingStatus.DUPLICATE)

    def test_mock_endpoint_requires_authentication(self):
        response = self.client.post("/api/hikvision/mock-event/", {}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_webhook_marks_late_arrival(self):
        event_time = timezone.make_aware(timezone.datetime(2026, 3, 23, 8, 12))
        response = self.client.post(
            "/api/hikvision/event/",
            {
                "eventType": "faceRecognition",
                "employeeNo": "12345",
                "name": "Ali Valiyev",
                "time": event_time.isoformat(),
                "deviceIP": "192.168.1.100",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        attendance = Attendance.objects.get(user=self.user, date=event_time.date())
        self.assertEqual(attendance.status, Attendance.Status.LATE)
        self.assertEqual(attendance.late_minutes, 7)

    def test_webhook_marks_early_exit(self):
        check_in_time = timezone.make_aware(timezone.datetime(2026, 3, 23, 7, 55))
        check_out_time = timezone.make_aware(timezone.datetime(2026, 3, 23, 16, 50))
        payload = {
            "eventType": "faceRecognition",
            "employeeNo": "12345",
            "name": "Ali Valiyev",
            "deviceIP": "192.168.1.100",
        }

        self.client.post("/api/hikvision/event/", {**payload, "time": check_in_time.isoformat()}, format="json")
        self.client.post("/api/hikvision/event/", {**payload, "time": check_out_time.isoformat()}, format="json")

        attendance = Attendance.objects.get(user=self.user, date=check_in_time.date())
        self.assertEqual(attendance.status, Attendance.Status.EARLY_EXIT)
        self.assertEqual(attendance.early_exit_minutes, 5)

    def test_sync_user_succeeds_in_test_mode(self):
        self.user.face_image = SimpleUploadedFile("ali.gif", TEST_GIF, content_type="image/gif")
        self.user.save(update_fields=["face_image"])
        result = sync_user(self.user)
        self.assertTrue(result.success)
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_synced)

    def test_webhook_persists_captured_face_image(self):
        event_time = timezone.now()
        response = self.client.post(
            "/api/hikvision/event/",
            {
                "eventType": "faceRecognition",
                "employeeNo": "12345",
                "name": "Ali Valiyev",
                "time": event_time.isoformat(),
                "deviceIP": "192.168.1.100",
                "faceImage": TEST_GIF_BASE64,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        attendance = Attendance.objects.get(user=self.user, date=event_time.date())
        device_log = DeviceLog.objects.get(attendance=attendance)
        self.assertTrue(bool(attendance.captured_face_image))
        self.assertTrue(bool(device_log.captured_face_image))

    def test_webhook_accepts_stringified_access_controller_event(self):
        event_time = timezone.now()
        response = self.client.post(
            "/api/hikvision/event/",
            {
                "AccessControllerEvent": json.dumps(
                    {
                        "employeeNoString": "12345",
                        "name": "Ali Valiyev",
                        "dateTime": event_time.isoformat(),
                    }
                ),
                "eventType": "faceRecognition",
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["accepted"])
        device_log = DeviceLog.objects.latest("id")
        self.assertEqual(device_log.raw_data["AccessControllerEvent"]["employeeNoString"], "12345")

    def test_webhook_sanitizes_uploaded_picture_for_json_logging(self):
        event_time = timezone.now()
        response = self.client.post(
            "/api/hikvision/event/",
            {
                "AccessControllerEvent": json.dumps(
                    {
                        "employeeNoString": "12345",
                        "name": "Ali Valiyev",
                        "dateTime": event_time.isoformat(),
                    }
                ),
                "Picture": SimpleUploadedFile("Picture.jpg", TEST_GIF, content_type="image/jpeg"),
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["accepted"])
        device_log = DeviceLog.objects.latest("id")
        self.assertEqual(device_log.raw_data["Picture"]["name"], "Picture.jpg")
        self.assertEqual(device_log.raw_data["Picture"]["_type"], "uploaded_file")
