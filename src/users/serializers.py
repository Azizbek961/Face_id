from rest_framework import serializers

from devices.hikvision_service import ensure_face_id, sync_user

from .models import User
from .validators import normalize_phone_number, normalize_telegram_chat_id, normalize_telegram_username


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, allow_blank=False)
    face_image = serializers.ImageField(required=False, allow_null=True)

    class Meta:
        model = User
        fields = (
            "id",
            "username",
            "password",
            "email",
            "full_name",
            "phone_number",
            "telegram_chat_id",
            "telegram_username",
            "guardian_name",
            "parent_phone_number",
            "parent_telegram_chat_id",
            "parent_telegram_username",
            "role",
            "face_id",
            "class_name",
            "face_image",
            "is_active",
            "is_synced",
            "sync_error",
        )
        read_only_fields = ("is_synced", "sync_error")

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if "phone_number" in attrs:
            attrs["phone_number"] = normalize_phone_number(attrs.get("phone_number"))
        if "telegram_chat_id" in attrs:
            attrs["telegram_chat_id"] = normalize_telegram_chat_id(attrs.get("telegram_chat_id"))
        if "telegram_username" in attrs:
            attrs["telegram_username"] = normalize_telegram_username(attrs.get("telegram_username"))
        if "parent_phone_number" in attrs:
            attrs["parent_phone_number"] = normalize_phone_number(attrs.get("parent_phone_number"))
        if "parent_telegram_chat_id" in attrs:
            attrs["parent_telegram_chat_id"] = normalize_telegram_chat_id(attrs.get("parent_telegram_chat_id"))
        if "parent_telegram_username" in attrs:
            attrs["parent_telegram_username"] = normalize_telegram_username(attrs.get("parent_telegram_username"))
        return attrs

    def create(self, validated_data):
        password = validated_data.pop("password", None)
        user = User(**validated_data)
        ensure_face_id(user)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save()
        if user.face_image:
            sync_user(user)
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        ensure_face_id(instance)
        if password:
            instance.set_password(password)
        instance.save()
        if instance.face_image:
            sync_user(instance)
        return instance
