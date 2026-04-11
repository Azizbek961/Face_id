import json

from rest_framework import serializers


class HikvisionEventSerializer(serializers.Serializer):
    eventType = serializers.CharField()
    employeeNo = serializers.CharField(required=False, allow_blank=True)
    employeeNoString = serializers.CharField(required=False, allow_blank=True)
    name = serializers.CharField(required=False, allow_blank=True)
    time = serializers.DateTimeField(required=False)
    dateTime = serializers.DateTimeField(required=False)
    deviceIP = serializers.IPAddressField(required=False)
    ipAddress = serializers.IPAddressField(required=False)

    def validate(self, attrs):
        employee_no = attrs.get("employeeNo") or attrs.get("employeeNoString")
        event_time = attrs.get("time") or attrs.get("dateTime")
        if not employee_no:
            raise serializers.ValidationError({"employeeNo": "employeeNo or employeeNoString is required."})
        if not event_time:
            raise serializers.ValidationError({"time": "time or dateTime is required."})
        return attrs


class HikvisionMockRequestSerializer(serializers.Serializer):
    eventType = serializers.CharField(default="faceRecognition")
    employeeNo = serializers.CharField()
    name = serializers.CharField(required=False, allow_blank=True)
    time = serializers.DateTimeField()
    deviceIP = serializers.IPAddressField()


def parse_embedded_payload(payload):
    if isinstance(payload, str):
        return json.loads(payload)
    if isinstance(payload, dict):
        for key in ("payload", "event_log", "EventNotificationAlert"):
            value = payload.get(key)
            if isinstance(value, str):
                return json.loads(value)
            if isinstance(value, dict):
                return value
    return payload
