from django.contrib.auth.models import AbstractUser
from django.db import models

from .validators import normalize_phone_number, normalize_telegram_chat_id, normalize_telegram_username


class User(AbstractUser):
    class Role(models.TextChoices):
        STUDENT = "student", "Student"
        TEACHER = "teacher", "Teacher"

    full_name = models.CharField(max_length=255)
    role = models.CharField(max_length=20, choices=Role.choices)
    face_id = models.CharField(max_length=64, unique=True)
    phone_number = models.CharField(max_length=20, unique=True, blank=True, null=True)
    telegram_chat_id = models.CharField(max_length=50, blank=True, null=True)
    telegram_username = models.CharField(max_length=50, blank=True, null=True)
    guardian_name = models.CharField(max_length=255, blank=True)
    parent_phone_number = models.CharField(max_length=20, blank=True, null=True)
    parent_telegram_chat_id = models.CharField(max_length=50, blank=True, null=True)
    parent_telegram_username = models.CharField(max_length=50, blank=True, null=True)
    class_name = models.CharField(max_length=120, blank=True)
    face_image = models.ImageField(upload_to="faces/", blank=True)
    is_synced = models.BooleanField(default=False)
    sync_error = models.CharField(max_length=255, blank=True)

    REQUIRED_FIELDS = ["email", "full_name", "face_id", "role"]

    def clean(self):
        super().clean()
        self.phone_number = normalize_phone_number(self.phone_number)
        self.telegram_chat_id = normalize_telegram_chat_id(self.telegram_chat_id)
        self.telegram_username = normalize_telegram_username(self.telegram_username)
        self.parent_phone_number = normalize_phone_number(self.parent_phone_number)
        self.parent_telegram_chat_id = normalize_telegram_chat_id(self.parent_telegram_chat_id)
        self.parent_telegram_username = normalize_telegram_username(self.parent_telegram_username)

    def save(self, *args, **kwargs):
        self.phone_number = normalize_phone_number(self.phone_number)
        self.telegram_chat_id = normalize_telegram_chat_id(self.telegram_chat_id)
        self.telegram_username = normalize_telegram_username(self.telegram_username)
        self.parent_phone_number = normalize_phone_number(self.parent_phone_number)
        self.parent_telegram_chat_id = normalize_telegram_chat_id(self.parent_telegram_chat_id)
        self.parent_telegram_username = normalize_telegram_username(self.parent_telegram_username)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.full_name or self.username


class TelegramChatBinding(models.Model):
    phone_number = models.CharField(max_length=20, unique=True)
    chat_id = models.CharField(max_length=50)
    telegram_username = models.CharField(max_length=50, blank=True, null=True)
    label = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)
    last_confirmed_at = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("phone_number",)

    def clean(self):
        super().clean()
        self.phone_number = normalize_phone_number(self.phone_number)
        self.chat_id = normalize_telegram_chat_id(self.chat_id)
        self.telegram_username = normalize_telegram_username(self.telegram_username)

    def save(self, *args, **kwargs):
        self.phone_number = normalize_phone_number(self.phone_number)
        self.chat_id = normalize_telegram_chat_id(self.chat_id)
        self.telegram_username = normalize_telegram_username(self.telegram_username)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.label or self.phone_number
