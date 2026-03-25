import re

from django.core.exceptions import ValidationError


PHONE_NUMBER_RE = re.compile(r"^\+?[1-9]\d{8,14}$")
TELEGRAM_CHAT_ID_RE = re.compile(r"^-?\d+$")
TELEGRAM_USERNAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")


def normalize_phone_number(value):
    if value in (None, ""):
        return None
    normalized = "".join(str(value).strip().split())
    if not PHONE_NUMBER_RE.match(normalized):
        raise ValidationError("Phone number must be in international format, for example +998901234567.")
    return normalized


def normalize_telegram_chat_id(value):
    if value in (None, ""):
        return None
    normalized = str(value).strip()
    if not TELEGRAM_CHAT_ID_RE.match(normalized):
        raise ValidationError("Telegram chat ID must contain only digits.")
    return normalized


def normalize_telegram_username(value):
    if value in (None, ""):
        return None
    normalized = str(value).strip().lstrip("@")
    if not TELEGRAM_USERNAME_RE.match(normalized):
        raise ValidationError("Telegram username must start with a letter and contain 5-32 letters, digits, or underscores.")
    return normalized
