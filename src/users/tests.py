import shutil
from pathlib import Path
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from rest_framework.test import APIClient

from users.models import TelegramChatBinding


TEST_GIF = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!"
    b"\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00"
    b"\x00\x02\x02D\x01\x00;"
)


@override_settings(HIKVISION_ENROLLMENT_TEST_MODE=True)
class UserApiTests(TestCase):
    def setUp(self):
        self.media_root = Path(__file__).resolve().parent.parent / "test_media_users"
        self.media_root.mkdir(exist_ok=True)
        self.override_media = override_settings(MEDIA_ROOT=self.media_root)
        self.override_media.enable()
        self.admin = get_user_model().objects.create_user(
            username="admin",
            password="adminpass123",
            full_name="Admin User",
            role="teacher",
            face_id="A-1",
            is_staff=True,
        )
        self.client = APIClient()
        self.client.force_authenticate(self.admin)
        self.web_client = Client()
        self.web_client.force_login(self.admin)
        get_user_model().objects.create_user(
            username="ali",
            password="pass12345",
            full_name="Ali Valiyev",
            role="student",
            face_id="12345",
            class_name="10-A",
            phone_number="+998900000001",
            telegram_chat_id="10001",
            telegram_username="ali_test",
        )

    def tearDown(self):
        self.override_media.disable()
        shutil.rmtree(self.media_root, ignore_errors=True)

    def test_user_list_returns_users(self):
        response = self.client.get("/api/users/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 2)

    def test_admin_can_create_user(self):
        response = self.client.post(
            "/api/users/",
            {
                "username": "umar",
                "password": "pass12345",
                "email": "umar@example.com",
                "full_name": "Umar Karimov",
                "phone_number": "+998901112233",
                "telegram_chat_id": "10002",
                "telegram_username": "@umar_karimov",
                "role": "student",
                "face_id": "223344",
                "class_name": "11-B",
                "is_active": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        created_user = get_user_model().objects.get(username="umar")
        self.assertEqual(created_user.telegram_username, "umar_karimov")

    def test_admin_can_create_user_without_communication_fields(self):
        response = self.client.post(
            "/api/users/",
            {
                "username": "optional-contact",
                "password": "pass12345",
                "email": "optional@example.com",
                "full_name": "Optional Contact",
                "role": "student",
                "face_id": "445566",
                "class_name": "9-A",
                "phone_number": "",
                "telegram_chat_id": "",
                "telegram_username": "",
                "is_active": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 201)
        created_user = get_user_model().objects.get(username="optional-contact")
        self.assertIsNone(created_user.phone_number)
        self.assertIsNone(created_user.telegram_chat_id)
        self.assertIsNone(created_user.telegram_username)

    def test_user_management_page_renders(self):
        response = self.web_client.get("/users/")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "User Management")
        self.assertContains(response, "Test Telegram")

    def test_user_create_view_creates_user(self):
        response = self.web_client.post(
            "/users/add/",
            {
                "username": "salim",
                "password": "pass12345",
                "email": "salim@example.com",
                "full_name": "Salim Test",
                "role": "teacher",
                "class_name": "",
                "is_active": "on",
                "face_image": SimpleUploadedFile("face.gif", TEST_GIF, content_type="image/gif"),
            },
        )
        self.assertEqual(response.status_code, 302)
        created_user = get_user_model().objects.get(username="salim")
        self.assertTrue(created_user.is_synced)
        self.assertTrue(bool(created_user.face_id))

    def test_manual_sync_marks_user_synced(self):
        user = get_user_model().objects.create_user(
            username="nargiza",
            password="pass12345",
            full_name="Nargiza Test",
            role="student",
            face_id="77889",
            phone_number="+998901234568",
            face_image=SimpleUploadedFile("nargiza.gif", TEST_GIF, content_type="image/gif"),
            is_synced=False,
        )
        response = self.web_client.post(f"/users/{user.pk}/sync/")
        self.assertEqual(response.status_code, 302)
        user.refresh_from_db()
        self.assertTrue(user.is_synced)

    @patch("users.views.send_test_telegram_message")
    def test_send_test_telegram_view_returns_success_json(self, send_test_telegram_message_mock):
        send_test_telegram_message_mock.return_value = Mock(success=True, message="Telegram message sent.")

        user = get_user_model().objects.get(username="ali")
        response = self.web_client.post(f"/send-test-telegram/{user.pk}/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "success": True,
                "message": "Telegram message sent.",
                "user_id": user.pk,
                "full_name": user.full_name,
            },
        )
        send_test_telegram_message_mock.assert_called_once_with(user_id=user.pk)

    def test_send_test_telegram_view_rejects_user_without_chat_id(self):
        user = get_user_model().objects.create_user(
            username="nochat",
            password="pass12345",
            full_name="No Chat",
            role="student",
            face_id="99882",
        )

        response = self.web_client.post(f"/send-test-telegram/{user.pk}/")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {
                "success": False,
                "message": "Telegram recipient is not configured for this user.",
                "user_id": user.pk,
            },
        )

    def test_user_model_validates_phone_number(self):
        user = get_user_model()(
            username="badphone",
            full_name="Bad Phone",
            role="student",
            face_id="99881",
            phone_number="123",
        )
        with self.assertRaises(ValidationError):
            user.full_clean()

    def test_user_update_can_clear_communication_fields(self):
        user = get_user_model().objects.get(username="ali")
        response = self.client.patch(
            f"/api/users/{user.pk}/",
            {
                "phone_number": "",
                "telegram_chat_id": "",
                "telegram_username": "",
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertIsNone(user.phone_number)
        self.assertIsNone(user.telegram_chat_id)
        self.assertIsNone(user.telegram_username)

    @patch("attendance.telegram.TelegramService.send_message")
    def test_send_test_telegram_uses_phone_binding_when_chat_id_missing(self, send_message_mock):
        send_message_mock.return_value = Mock(success=True, message="Telegram message sent.")
        user = get_user_model().objects.create_user(
            username="bound",
            password="pass12345",
            full_name="Bound User",
            role="student",
            face_id="bound-1",
            phone_number="+998901111999",
        )
        TelegramChatBinding.objects.create(
            phone_number="+998901111999",
            chat_id="777001",
            label="Bound user",
        )

        response = self.web_client.post(f"/send-test-telegram/{user.pk}/")

        self.assertEqual(response.status_code, 200)
        send_message_mock.assert_called_once()
        self.assertEqual(send_message_mock.call_args.kwargs["chat_id"], "777001")
