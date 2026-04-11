import json
import logging

from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.http import HttpResponseForbidden
from django.utils import timezone
from django.utils.datastructures import MultiValueDict
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import permissions, status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from attendance.services import mark_attendance_from_event

from .models import DeviceLog
from .serializers import HikvisionEventSerializer, HikvisionMockRequestSerializer
from .services import get_client_ip, normalize_hikvision_payload

logger = logging.getLogger(__name__)
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt

@method_decorator(csrf_exempt, name='dispatch')
class HikvisionEventView(APIView):
    authentication_classes = []  # MUHIM
    permission_classes = []      # MUHIM

    def post(self, request):
        ...

@method_decorator(csrf_exempt, name="dispatch")
class HikvisionEventWebhookAPIView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def _coerce_embedded_json(self, value):
        if not isinstance(value, str):
            return value
        candidate = value.strip()
        if not candidate or candidate[0] not in "[{":
            return value
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            logger.warning("Invalid embedded Hikvision JSON ignored: %s", candidate[:200])
            return value

    def _sanitize_for_json(self, value):
        if isinstance(value, UploadedFile):
            return {
                "_type": "uploaded_file",
                "name": value.name,
                "content_type": value.content_type,
                "size": value.size,
            }
        if isinstance(value, MultiValueDict):
            return {
                str(key): self._sanitize_for_json(values if len(values) > 1 else values[0])
                for key, values in value.lists()
            }
        if isinstance(value, dict):
            return {str(key): self._sanitize_for_json(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [self._sanitize_for_json(item) for item in value]
        if hasattr(value, "dict") and callable(value.dict):
            try:
                return self._sanitize_for_json(value.dict())
            except TypeError:
                return str(value)
        return value

    def _parse_payload(self, request):
        payload = self._sanitize_for_json(request.data)
        if not isinstance(payload, dict):
            payload = {"payload": payload}

        for key in ("payload", "event_log", "EventNotificationAlert", "AccessControllerEvent", "AcsEventInfo"):
            if key in payload:
                payload[key] = self._coerce_embedded_json(payload[key])

        access_event = payload.get("AccessControllerEvent")
        if isinstance(access_event, dict):
            if "AcsEventInfo" in access_event:
                access_event["AcsEventInfo"] = self._coerce_embedded_json(access_event["AcsEventInfo"])
            if isinstance(access_event.get("AcsEventInfo"), dict):
                payload.setdefault("AcsEventInfo", access_event["AcsEventInfo"])

        event_notification = payload.get("EventNotificationAlert")
        if isinstance(event_notification, dict):
            nested_access_event = self._coerce_embedded_json(event_notification.get("AccessControllerEvent"))
            if isinstance(nested_access_event, dict):
                payload["AccessControllerEvent"] = nested_access_event
                nested_acs_info = nested_access_event.get("AcsEventInfo")
                if isinstance(nested_acs_info, dict):
                    payload.setdefault("AcsEventInfo", nested_acs_info)

        picture = request.FILES.get("Picture") or request.FILES.get("picture")
        if picture:
            payload["Picture"] = {
                "_type": "uploaded_file",
                "name": picture.name,
                "content_type": picture.content_type,
                "size": picture.size,
            }

        return payload

    def _serializer_payload(self, normalized):
        payload = {
            "eventType": normalized.get("event_type") or "faceRecognition",
            "employeeNo": normalized.get("employee_no", ""),
            "name": normalized.get("name", ""),
            "time": normalized.get("event_time"),
        }
        if normalized.get("device_ip"):
            payload["deviceIP"] = normalized["device_ip"]
        return payload

    def _log_invalid_payload(self, *, payload, normalized, client_ip, note):
        try:
            DeviceLog.objects.create(
                raw_data=payload if isinstance(payload, dict) else {"payload": str(payload)},
                timestamp=normalized.get("event_time") or timezone.now(),
                device_ip=normalized.get("device_ip") or client_ip or None,
                event_type=normalized.get("event_type", "invalid"),
                processing_status=DeviceLog.ProcessingStatus.INVALID,
                note=note[:255],
            )
        except Exception:
            logger.exception("Failed to persist invalid Hikvision payload from client_ip=%s", client_ip)

    def post(self, request, *args, **kwargs):
        client_ip = get_client_ip(request)
        if settings.HIKVISION_ALLOWED_IPS and client_ip not in settings.HIKVISION_ALLOWED_IPS:
            return HttpResponseForbidden("Source IP is not allowed.")

        payload = {}
        normalized = {
            "event_type": "invalid",
            "event_time": timezone.now(),
            "device_ip": client_ip,
            "employee_no": "",
            "name": "",
        }
        try:
            payload = self._parse_payload(request)
            normalized = normalize_hikvision_payload(payload)
            normalized["device_ip"] = normalized.get("device_ip") or client_ip

            picture = payload.get("Picture", {})
            access_event = payload.get("AccessControllerEvent") if isinstance(payload.get("AccessControllerEvent"), dict) else {}
            acs_info = payload.get("AcsEventInfo") if isinstance(payload.get("AcsEventInfo"), dict) else {}

            employee_no = (
                normalized.get("employee_no")
                or payload.get("employeeNo")
                or payload.get("employeeNoString")
                or access_event.get("employeeNoString")
                or access_event.get("employeeNo")
                or acs_info.get("employeeNoString")
                or acs_info.get("employeeNo")
            )
            event_name = normalized.get("name") or payload.get("name") or access_event.get("name") or acs_info.get("name", "")
            event_time = (
                normalized.get("event_time")
                or payload.get("time")
                or payload.get("dateTime")
                or access_event.get("dateTime")
                or access_event.get("time")
                or acs_info.get("time")
            )
            event_type = normalized.get("event_type") or payload.get("eventType") or access_event.get("majorEventType") or "unknown"

            logger.info(
                "Hikvision webhook received client_ip=%s content_type=%s keys=%s",
                client_ip,
                request.content_type,
                sorted(payload.keys()),
            )
            logger.info(
                "Hikvision event extracted client_ip=%s employee_no=%s name=%s event_time=%s event_type=%s picture=%s",
                client_ip,
                employee_no,
                event_name,
                event_time,
                event_type,
                picture.get("name") if isinstance(picture, dict) else None,
            )

            serializer = HikvisionEventSerializer(data=self._serializer_payload(normalized))
            if not serializer.is_valid():
                logger.warning("Invalid Hikvision payload from client_ip=%s errors=%s", client_ip, serializer.errors)
                self._log_invalid_payload(
                    payload=payload,
                    normalized=normalized,
                    client_ip=client_ip,
                    note=str(serializer.errors),
                )
                return Response({"accepted": False, "errors": serializer.errors}, status=status.HTTP_200_OK)

            result = mark_attendance_from_event(normalized, payload)
            return Response(
                {
                    "accepted": True,
                    "status": result.get("status"),
                    "action": result.get("action"),
                },
                status=status.HTTP_200_OK,
            )
        except Exception as exc:
            logger.exception("Unhandled Hikvision webhook processing error from client_ip=%s", client_ip)
            self._log_invalid_payload(
                payload=payload,
                normalized=normalized,
                client_ip=client_ip,
                note=str(exc),
            )
            return Response({"accepted": False, "error": str(exc)}, status=status.HTTP_200_OK)


class HikvisionMockEventAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, *args, **kwargs):
        serializer = HikvisionMockRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        normalized = normalize_hikvision_payload(serializer.validated_data)
        result = mark_attendance_from_event(normalized, serializer.validated_data)
        return Response(
            {
                "accepted": True,
                "status": result["status"],
                "action": result["action"],
            },
            status=status.HTTP_200_OK,
        )
