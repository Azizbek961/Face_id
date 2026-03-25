import json
import mimetypes
import uuid
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import HTTPBasicAuthHandler, HTTPDigestAuthHandler, HTTPPasswordMgrWithDefaultRealm, Request, build_opener

from django.conf import settings
from django.core.exceptions import ValidationError


class HikvisionSyncError(Exception):
    pass


@dataclass
class HikvisionSyncResult:
    success: bool
    message: str


def _device_base_url():
    if not settings.HIKVISION_DEVICE_HOST:
        raise HikvisionSyncError("Hikvision device host is not configured.")
    return f"{settings.HIKVISION_DEVICE_PROTOCOL}://{settings.HIKVISION_DEVICE_HOST}:{settings.HIKVISION_DEVICE_PORT}"


def _build_opener():
    password_mgr = HTTPPasswordMgrWithDefaultRealm()
    base_url = _device_base_url()
    password_mgr.add_password(
        None,
        base_url,
        settings.HIKVISION_DEVICE_USERNAME,
        settings.HIKVISION_DEVICE_PASSWORD,
    )
    auth_mode = settings.HIKVISION_DEVICE_AUTH_MODE
    if auth_mode == "basic":
        handler = HTTPBasicAuthHandler(password_mgr)
    else:
        handler = HTTPDigestAuthHandler(password_mgr)
    return build_opener(handler)


def _request(path, *, data=None, headers=None):
    if settings.HIKVISION_ENROLLMENT_TEST_MODE:
        return {"test_mode": True, "path": path}

    opener = _build_opener()
    request_headers = headers or {}
    request = Request(f"{_device_base_url()}{path}", data=data, headers=request_headers, method="POST")
    response = opener.open(request, timeout=settings.HIKVISION_DEVICE_TIMEOUT_SECONDS)
    response_body = response.read().decode("utf-8", errors="ignore")
    if not response_body:
        return {}
    try:
        return json.loads(response_body)
    except json.JSONDecodeError:
        return {"raw": response_body}


def _post_json(path, payload):
    request_data = json.dumps(payload).encode("utf-8")
    return _request(path, data=request_data, headers={"Content-Type": "application/json"})


def _build_multipart(fields, file_field, file_name, file_bytes, content_type):
    boundary = f"----hikvision-{uuid.uuid4().hex}"
    lines = []
    for name, value in fields.items():
        lines.extend(
            [
                f"--{boundary}".encode(),
                f'Content-Disposition: form-data; name="{name}"'.encode(),
                b"",
                str(value).encode(),
            ]
        )
    lines.extend(
        [
            f"--{boundary}".encode(),
            f'Content-Disposition: form-data; name="{file_field}"; filename="{file_name}"'.encode(),
            f"Content-Type: {content_type}".encode(),
            b"",
            file_bytes,
            f"--{boundary}--".encode(),
            b"",
        ]
    )
    body = b"\r\n".join(lines)
    return body, f"multipart/form-data; boundary={boundary}"


def ensure_face_id(user):
    if user.face_id:
        return user.face_id
    latest_numeric = 1000
    existing_ids = type(user).objects.exclude(pk=user.pk).values_list("face_id", flat=True)
    for candidate in existing_ids:
        if str(candidate).isdigit():
            latest_numeric = max(latest_numeric, int(candidate))
    user.face_id = str(latest_numeric + 1)
    return user.face_id


def create_user_on_device(user):
    payload = {
        "UserInfo": {
            "employeeNo": str(user.face_id),
            "name": user.full_name,
            "userType": "normal",
        }
    }
    try:
        return _post_json("/ISAPI/AccessControl/UserInfo/Record", payload)
    except HTTPError as exc:
        if exc.code == 409:
            raise HikvisionSyncError("Duplicate employee number on device.")
        raise HikvisionSyncError(f"Device rejected person creation with HTTP {exc.code}.")
    except URLError:
        raise HikvisionSyncError("Device is offline or unreachable.")


def upload_face(user):
    if not user.face_image:
        raise ValidationError("A face image is required for device enrollment.")

    with user.face_image.open("rb") as image_file:
        image_bytes = image_file.read()

    content_type = mimetypes.guess_type(user.face_image.name)[0] or "image/jpeg"
    fields = {
        "FaceDataRecord": json.dumps(
            {
                "faceLibType": "blackFD",
                "FDID": "1",
                "FPID": str(user.face_id),
                "employeeNo": str(user.face_id),
            }
        )
    }
    body, multipart_content_type = _build_multipart(
        fields=fields,
        file_field="img",
        file_name=user.face_image.name.split("/")[-1],
        file_bytes=image_bytes,
        content_type=content_type,
    )
    try:
        return _request(
            "/ISAPI/Intelligent/FDLib/FaceDataRecord",
            data=body,
            headers={"Content-Type": multipart_content_type},
        )
    except HTTPError as exc:
        raise HikvisionSyncError(f"Face upload failed with HTTP {exc.code}.")
    except URLError:
        raise HikvisionSyncError("Device is offline or unreachable.")


def sync_user(user):
    ensure_face_id(user)
    if not user.face_image:
        user.is_synced = False
        user.sync_error = "Face image is required before syncing to device."
        user.save(update_fields=["face_id", "is_synced", "sync_error"])
        return HikvisionSyncResult(success=False, message=user.sync_error)

    try:
        create_user_on_device(user)
        upload_face(user)
    except (HikvisionSyncError, ValidationError) as exc:
        user.is_synced = False
        user.sync_error = str(exc)
        user.save(update_fields=["face_id", "is_synced", "sync_error"])
        return HikvisionSyncResult(success=False, message=user.sync_error)

    user.is_synced = True
    user.sync_error = ""
    user.save(update_fields=["face_id", "is_synced", "sync_error"])
    return HikvisionSyncResult(success=True, message="Synced successfully with Hikvision device.")
