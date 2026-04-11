import logging
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import close_old_connections

from .telegram import send_attendance_telegram_notifications, send_test_telegram_message

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=max(1, settings.TELEGRAM_TASK_MAX_WORKERS))


def _execute(task, **kwargs):
    close_old_connections()
    try:
        return task(**kwargs)
    except Exception:
        logger.exception("Background Telegram task failed. kwargs=%s", kwargs)
        return None
    finally:
        close_old_connections()


def _dispatch(task, **kwargs):
    if settings.TELEGRAM_TASKS_EAGER or not settings.TELEGRAM_USE_ASYNC_NOTIFICATIONS:
        return _execute(task, **kwargs)
    _executor.submit(_execute, task, **kwargs)
    return None


def enqueue_attendance_telegram_notification(*, user_id, attendance_id, action, device_ip=""):
    logger.info(
        "Queueing Telegram attendance notification. user_id=%s attendance_id=%s action=%s device_ip=%s",
        user_id,
        attendance_id,
        action,
        device_ip,
    )
    return _dispatch(
        send_attendance_telegram_notifications,
        user_id=user_id,
        attendance_id=attendance_id,
        action=action,
        device_ip=device_ip,
    )


def enqueue_test_telegram_message(*, user_id):
    logger.info("Queueing test Telegram message for user_id=%s", user_id)
    return _dispatch(send_test_telegram_message, user_id=user_id)
