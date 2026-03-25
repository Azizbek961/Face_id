from django.contrib import admin, messages
from django.http import HttpResponseRedirect
from django.urls import path, reverse
from django.utils.html import format_html
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from attendance.tasks import enqueue_test_telegram_message

from .models import TelegramChatBinding, User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = (
        "username",
        "full_name",
        "role",
        "phone_number",
        "telegram_status",
        "face_id",
        "class_name",
        "is_staff",
    )
    list_filter = ("role", "class_name", "is_staff", "is_active")
    search_fields = ("username", "full_name", "face_id", "class_name", "phone_number", "telegram_username")
    fieldsets = DjangoUserAdmin.fieldsets + (
        (
            "Attendance",
            {
                "fields": (
                    "full_name",
                    "role",
                    "face_id",
                    "class_name",
                    "phone_number",
                    "telegram_chat_id",
                    "telegram_username",
                    "guardian_name",
                    "parent_phone_number",
                    "parent_telegram_chat_id",
                    "parent_telegram_username",
                    "telegram_test_button",
                )
            },
        ),
    )
    add_fieldsets = DjangoUserAdmin.add_fieldsets + (
        (
            "Attendance",
            {
                "fields": (
                    "full_name",
                    "role",
                    "face_id",
                    "class_name",
                    "phone_number",
                    "telegram_chat_id",
                    "telegram_username",
                    "guardian_name",
                    "parent_phone_number",
                    "parent_telegram_chat_id",
                    "parent_telegram_username",
                )
            },
        ),
    )
    readonly_fields = ("telegram_test_button",)

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<int:user_id>/send-test-telegram/",
                self.admin_site.admin_view(self.send_test_telegram_view),
                name="users_user_send_test_telegram",
            ),
        ]
        return custom_urls + urls

    @admin.display(description="Telegram")
    def telegram_status(self, obj):
        if obj.telegram_chat_id:
            return "Connected"
        return "Not connected"

    @admin.display(description="Send test Telegram")
    def telegram_test_button(self, obj):
        if not obj or not obj.pk:
            return "Save the user first to send a test Telegram message."
        url = reverse("admin:users_user_send_test_telegram", args=[obj.pk])
        return format_html('<a class="button" href="{}">Send test Telegram message</a>', url)

    def send_test_telegram_view(self, request, user_id):
        user = self.get_object(request, user_id)
        if user is None:
            self.message_user(request, "User was not found.", level=messages.ERROR)
            return HttpResponseRedirect(reverse("admin:users_user_changelist"))
        enqueue_test_telegram_message(user_id=user.pk)
        self.message_user(request, "Test Telegram message was queued.")
        return HttpResponseRedirect(reverse("admin:users_user_change", args=[user.pk]))


@admin.register(TelegramChatBinding)
class TelegramChatBindingAdmin(admin.ModelAdmin):
    list_display = ("phone_number", "chat_id", "telegram_username", "label", "is_active", "last_confirmed_at")
    list_filter = ("is_active",)
    search_fields = ("phone_number", "chat_id", "telegram_username", "label")
