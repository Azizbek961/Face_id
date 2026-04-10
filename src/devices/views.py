import logging

from django.conf import settings
from django.http import HttpResponseForbidden
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from attendance.services import mark_attendance_from_event

from .models import DeviceLog
from .serializers import HikvisionEventSerializer, HikvisionMockRequestSerializer, parse_embedded_payload
from .services import get_client_ip, normalize_hikvision_payload

logger = logging.getLogger(__name__)

# Fly.io internal network ranges that proxy requests
FLY_IO_INTERNAL_IPS_PREFIXES = ("172.16.", "172.17.", "172.18.", "172.19.",
                                 "172.20.", "172.21.", "172.22.", "172.23.",
                                 "172.24.", "172.25.", "172.26.", "172.27.",
                                 "172.28.", "172.29.", "172.30.", "172.31.",
                                 "10.")


def _is_trusted_ip(ip, allowed_ips):
    """Check if IP is in allowed list, or if request comes from Fly.io proxy."""
    if not allowed_ips:
        return True
    if ip in allowed_ips:
        return True
    # Allow Fly.io internal IPs when HIKVISION_ALLOWED_IPS is configured
    # The actual device IP should be in X-Forwarded-For
    if ip.startswith(FLY_IO_INTERNAL_IPS_PREFIXES):
        return True
    return False


@method_decorator(csrf_exempt, name="dispatch")
class HikvisionEventWebhookAPIView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def post(self, request, *args, **kwargs):
        client_ip = get_client_ip(request)
        if settings.HIKVISION_ALLOWED_IPS and not _is_trusted_ip(client_ip, settings.HIKVISION_ALLOWED_IPS):
            logger.warning("Hikvision webhook rejected from IP=%s", client_ip)
            return HttpResponseForbidden("Source IP is not allowed.")

        payload = parse_embedded_payload(request.data)
        logger.info("Hikvision event received from client_ip=%s payload_type=%s", client_ip, type(payload).__name__)
        normalized = {
            "event_type": "invalid",
            "event_time": timezone.now(),
            "device_ip": client_ip,
        }
        try:
            normalized = normalize_hikvision_payload(payload)
            serializer_payload = {
                "eventType": normalized["event_type"],
                "employeeNo": normalized["employee_no"],
                "name": normalized["name"],
                "time": normalized["event_time"],
            }
            if normalized.get("device_ip"):
                serializer_payload["deviceIP"] = normalized["device_ip"]
            serializer = HikvisionEventSerializer(data=serializer_payload)
            if serializer.is_valid():
                result = mark_attendance_from_event(normalized, payload)
                return Response(
                    {
                        "accepted": True,
                        "status": result["status"],
                        "action": result["action"],
                    },
                    status=status.HTTP_200_OK,
                )

            DeviceLog.objects.create(
                raw_data=payload,
                timestamp=normalized["event_time"] or timezone.now(),
                device_ip=normalized.get("device_ip") or None,
                event_type=normalized.get("event_type", "invalid"),
                processing_status=DeviceLog.ProcessingStatus.INVALID,
                note=str(serializer.errors)[:255],
            )
            logger.warning("Hikvision event validation failed from client_ip=%s errors=%s", client_ip, serializer.errors)
            return Response({"accepted": False, "errors": serializer.errors}, status=status.HTTP_200_OK)
        except Exception as exc:
            logger.exception("Unhandled Hikvision webhook processing error from client_ip=%s", client_ip)
            DeviceLog.objects.create(
                raw_data=payload if isinstance(payload, dict) else {"payload": str(payload)},
                timestamp=normalized["event_time"] or timezone.now(),
                device_ip=normalized.get("device_ip") or None,
                event_type=normalized.get("event_type", "invalid"),
                processing_status=DeviceLog.ProcessingStatus.INVALID,
                note=str(exc)[:255],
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
