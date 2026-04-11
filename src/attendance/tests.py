from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Attendance, Schedule


class AttendanceApiTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(
            username="admin",
            password="adminpass123",
            full_name="Admin User",
            role="teacher",
            face_id="A-1",
            is_staff=True,
        )
        self.user = get_user_model().objects.create_user(
            username="ali",
            password="pass12345",
            full_name="Ali Valiyev",
            role="student",
            face_id="12345",
            class_name="10-A",
        )
        Attendance.objects.create(
            user=self.user,
            date=timezone.localdate(),
            check_in=timezone.now(),
            status=Attendance.Status.LATE,
            late_minutes=7,
        )
        Schedule.objects.create(
            user=self.user,
            expected_check_in=timezone.datetime(2026, 1, 1, 8, 0).time(),
            expected_check_out=timezone.datetime(2026, 1, 1, 17, 0).time(),
            days_of_week=["Mon", "Tue", "Wed", "Thu", "Fri"],
        )
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.web_client = Client()
        self.web_client.force_login(self.admin)

    def test_attendance_list_filters_by_class(self):
        response = self.client.get("/api/attendance/", {"class": "10-A", "date": timezone.localdate().isoformat()})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)

    def test_attendance_list_filters_late_users(self):
        response = self.client.get("/api/attendance/", {"late": "true", "date": timezone.localdate().isoformat()})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["status"], Attendance.Status.LATE)

    def test_attendance_list_can_return_absent_users(self):
        get_user_model().objects.create_user(
            username="teacher2",
            password="pass12345",
            full_name="Second Teacher",
            role="teacher",
            face_id="T-2",
        )
        response = self.client.get("/api/attendance/", {"date": timezone.localdate().isoformat(), "status": "absent"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(any(item["status"] == "absent" for item in response.json()))

    def test_attendance_detail_api_includes_image_url_field(self):
        attendance = Attendance.objects.get(user=self.user, date=timezone.localdate())
        response = self.client.get(f"/api/attendance/{attendance.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("image_url", response.json())
        self.assertIn("user", response.json())

    def test_schedule_admin_api_creates_schedule(self):
        response = self.client.post(
            "/api/attendance/schedules/",
            {
                "user": self.user.id,
                "expected_check_in": "09:00:00",
                "expected_check_out": "18:00:00",
                "days_of_week": ["Sat"],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)

    def test_dashboard_page_renders_stats(self):
        response = self.web_client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Operations Dashboard")

    def test_attendance_page_renders_statuses(self):
        response = self.web_client.get("/attendance/", {"date": timezone.localdate().isoformat()})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Attendance Records")

    def test_schedule_page_creates_schedule(self):
        response = self.web_client.post(
            "/schedule/",
            {
                "user": self.user.id,
                "expected_check_in": "09:15",
                "expected_check_out": "18:30",
                "days_of_week": ["Mon", "Tue"],
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            Schedule.objects.filter(
                user=self.user,
                expected_check_in=timezone.datetime(2026, 1, 1, 9, 15).time(),
            ).exists()
        )
