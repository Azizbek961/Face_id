import base64
import binascii
from datetime import datetime
from io import BytesIO
from uuid import uuid4

from django.core.files.base import ContentFile
from django.utils import timezone
from PIL import Image


def get_client_ip(request):
    forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if forwarded_for:
        return forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR", "")


def ensure_aware(value):
    if timezone.is_naive(value):
        return timezone.make_aware(value, timezone.get_current_timezone())
    return value.astimezone(timezone.get_current_timezone())


def parse_iso_datetime(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return ensure_aware(parsed)


def normalize_hikvision_payload(payload):
    payload = payload if isinstance(payload, dict) else {}
    access_event = payload.get("AccessControllerEvent", {})
    acs_info = payload.get("AcsEventInfo", {})
    face_info = payload.get("faceInfo") or payload.get("FaceInfo") or {}
    employee_no = (
        payload.get("employeeNo")
        or payload.get("employeeNoString")
        or access_event.get("employeeNoString")
        or access_event.get("employeeNo")
        or acs_info.get("employeeNoString")
        or acs_info.get("employeeNo")
    )
    event_time = (
        payload.get("time")
        or payload.get("dateTime")
        or access_event.get("dateTime")
        or access_event.get("time")
        or acs_info.get("time")
    )
    if isinstance(event_time, str):
        event_time = parse_iso_datetime(event_time)

    return {
        "event_type": payload.get("eventType", "faceRecognition"),
        "employee_no": str(employee_no) if employee_no is not None else "",
        "name": payload.get("name") or access_event.get("name") or acs_info.get("name", ""),
        "event_time": event_time,
        "device_ip": payload.get("deviceIP") or payload.get("ipAddress") or access_event.get("deviceIP") or "",
        "device_name": access_event.get("deviceName") or payload.get("deviceName") or "",
        "serial_number": payload.get("deviceID") or access_event.get("serialNo") or "",
        "face_image_data": extract_face_image_value(payload, face_info),
    }


def extract_face_image_value(payload, face_info=None):
    face_info = face_info or {}
    candidates = [
        payload.get("faceImage"),
        payload.get("face_image"),
        payload.get("captureImage"),
        payload.get("capture_image"),
        payload.get("facePicture"),
        payload.get("imageData"),
        face_info.get("faceImage"),
        face_info.get("facePicture"),
        face_info.get("imageData"),
    ]
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()
    return ""


def build_face_capture_file(image_value, prefix="capture"):
    if not image_value:
        return None
    payload = image_value.strip()
    if "," in payload and payload.lower().startswith("data:image/"):
        payload = payload.split(",", 1)[1]
    try:
        decoded = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        return None
    try:
        extension = (Image.open(BytesIO(decoded)).format or "JPEG").lower()
    except Exception:
        extension = "jpg"
    file_name = f"{prefix}-{uuid4().hex}.{extension}"
    return file_name, ContentFile(decoded)
