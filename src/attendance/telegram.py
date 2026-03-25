import json
import logging
from dataclasses import dataclass
from urllib import error, request

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from users.models import TelegramChatBinding

from .models import Attendance, AttendanceNotification

logger = logging.getLogger(__name__)
User = get_user_model()

try:
    import requests
except ImportError:  # pragma: no cover
    requests = None

REQUESTS_EXCEPTIONS = (requests.RequestException,) if requests is not None else tuple()


@dataclass(frozen=True)
class TelegramRecipient:
    chat_id: str
    label: str
    phone_number: str = ""


@dataclass(frozen=True)
class TelegramDeliveryResult:
    success: bool
    message: str


def _status_label(attendance):
    mapping = {
        Attendance.Status.ON_TIME: "ON TIME",
        Attendance.Status.LATE: "LATE",
        Attendance.Status.EARLY_EXIT: "EARLY EXIT",
    }
    return mapping.get(attendance.status, attendance.status.upper())


def build_attendance_message(*, user, attendance, action, device_ip=""):
    event_time = attendance.check_in if action == "IN" else attendance.check_out
    if event_time is None:
        event_time = timezone.localtime()
    local_time = timezone.localtime(event_time)
    action_label = "check-in" if action == "IN" else "check-out"
    message = f"{user.full_name} {action_label} at {local_time.strftime('%H:%M')} ({_status_label(attendance)})"
    if device_ip:
        message = f"{message} via {device_ip}"
    return message


def _binding_recipient(phone_number, label):
    if not phone_number:
        return None
    binding = TelegramChatBinding.objects.filter(phone_number=phone_number, is_active=True).first()
    if not binding:
        return None
    return TelegramRecipient(chat_id=binding.chat_id, label=label, phone_number=phone_number)


def resolve_telegram_recipients(user):
    recipients = []
    if user.telegram_chat_id:
        recipients.append(TelegramRecipient(chat_id=user.telegram_chat_id, label="student"))
    binding_recipient = _binding_recipient(user.phone_number, "student")
    if binding_recipient:
        recipients.append(binding_recipient)

    if user.parent_telegram_chat_id:
        label = user.guardian_name or "parent"
        recipients.append(TelegramRecipient(chat_id=user.parent_telegram_chat_id, label=label))
    parent_binding = _binding_recipient(user.parent_phone_number, user.guardian_name or "parent")
    if parent_binding:
        recipients.append(parent_binding)

    deduplicated = []
    seen_chat_ids = set()
    for recipient in recipients:
        if recipient.chat_id in seen_chat_ids:
            continue
        seen_chat_ids.add(recipient.chat_id)
        deduplicated.append(recipient)
    return deduplicated


class TelegramService:
    base_url_template = "https://api.telegram.org/bot{token}/sendMessage"

    def __init__(self, token=None, timeout=None):
        self.token = token or settings.TELEGRAM_BOT_TOKEN
        self.timeout = timeout or settings.TELEGRAM_API_TIMEOUT_SECONDS

    def send_message(self, *, chat_id, text):
        if not self.token:
            logger.warning("Telegram bot token is not configured.")
            return TelegramDeliveryResult(success=False, message="Telegram bot token is not configured.")

        url = self.base_url_template.format(token=self.token)
        payload = {"chat_id": chat_id, "text": text}
        try:
            if requests is not None:
                response = requests.post(url, json=payload, timeout=self.timeout)
                response.raise_for_status()
                body = response.json()
            else:
                encoded = json.dumps(payload).encode("utf-8")
                http_request = request.Request(
                    url=url,
                    data=encoded,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with request.urlopen(http_request, timeout=self.timeout) as response:
                    body = json.loads(response.read().decode("utf-8"))
        except REQUESTS_EXCEPTIONS as exc:
            logger.warning("Telegram delivery failed for chat_id=%s: %s", chat_id, exc)
            return TelegramDeliveryResult(success=False, message="Telegram API request failed.")
        except error.HTTPError as exc:
            logger.warning("Telegram delivery returned HTTP %s for chat_id=%s", exc.code, chat_id)
            return TelegramDeliveryResult(success=False, message=f"Telegram API returned HTTP {exc.code}.")
        except error.URLError as exc:
            logger.warning("Telegram delivery network error for chat_id=%s: %s", chat_id, exc)
            return TelegramDeliveryResult(success=False, message="Telegram API network error.")

        if not body.get("ok"):
            description = body.get("description", "Unknown Telegram API error.")
            logger.warning("Telegram delivery rejected for chat_id=%s: %s", chat_id, description)
            return TelegramDeliveryResult(success=False, message=description)

        logger.info("Telegram message sent successfully to chat_id=%s", chat_id)
        return TelegramDeliveryResult(success=True, message="Telegram message sent.")


def _mark_attendance_notified(attendance, action):
    field_name = "check_in_notified_at" if action == "IN" else "check_out_notified_at"
    setattr(attendance, field_name, timezone.now())
    attendance.save(update_fields=[field_name])


def send_attendance_telegram_notifications(*, user_id, attendance_id, action, device_ip=""):
    user = User.objects.filter(pk=user_id).first()
    attendance = Attendance.objects.filter(pk=attendance_id).first()
    if not user or not attendance:
        return TelegramDeliveryResult(success=False, message="User or attendance record not found.")

    recipients = resolve_telegram_recipients(user)
    if not recipients:
        logger.warning("No Telegram recipients resolved for user_id=%s", user_id)
        return TelegramDeliveryResult(success=False, message="No Telegram recipients configured.")

    message = build_attendance_message(user=user, attendance=attendance, action=action, device_ip=device_ip)
    service = TelegramService()
    sent_count = 0
    last_message = "No notifications sent."

    for recipient in recipients:
        with transaction.atomic():
            notification, created = AttendanceNotification.objects.get_or_create(
                attendance=attendance,
                action=action,
                recipient_chat_id=recipient.chat_id,
                defaults={"recipient_label": recipient.label},
            )
            if not created and notification.delivery_status == AttendanceNotification.DeliveryStatus.SENT:
                logger.info(
                    "Skipping duplicate Telegram notification for attendance_id=%s action=%s chat_id=%s",
                    attendance.pk,
                    action,
                    recipient.chat_id,
                )
                last_message = "Duplicate notification skipped."
                continue
            result = service.send_message(chat_id=recipient.chat_id, text=message)
            notification.recipient_label = recipient.label
            notification.delivery_status = (
                AttendanceNotification.DeliveryStatus.SENT
                if result.success
                else AttendanceNotification.DeliveryStatus.FAILED
            )
            notification.last_error = "" if result.success else result.message[:255]
            notification.sent_at = timezone.now() if result.success else None
            notification.save(update_fields=["recipient_label", "delivery_status", "last_error", "sent_at", "updated_at"])
            last_message = result.message
            if result.success:
                sent_count += 1

    if sent_count:
        _mark_attendance_notified(attendance, action)
        return TelegramDeliveryResult(success=True, message=f"Sent to {sent_count} recipient(s).")
    return TelegramDeliveryResult(success=False, message=last_message)


def send_test_telegram_message(*, user_id):
    user = User.objects.filter(pk=user_id).first()
    if not user:
        return TelegramDeliveryResult(success=False, message="User not found.")
    recipients = resolve_telegram_recipients(user)
    if not recipients:
        return TelegramDeliveryResult(success=False, message="No Telegram recipients configured.")

    message = "\n".join(["TEST MESSAGE", "", user.full_name, "", "Telegram integration is working."])
    service = TelegramService()
    successful = 0
    for recipient in recipients:
        result = service.send_message(chat_id=recipient.chat_id, text=message)
        if result.success:
            successful += 1
    if successful:
        return TelegramDeliveryResult(success=True, message=f"Sent to {successful} recipient(s).")
    return TelegramDeliveryResult(success=False, message="Telegram delivery failed.")
