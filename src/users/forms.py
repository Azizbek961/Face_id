from django import forms

from devices.hikvision_service import ensure_face_id

from .models import User


BOOTSTRAP_INPUT_CLASS = "form-control"
BOOTSTRAP_SELECT_CLASS = "form-select"


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css_class = "form-check-input"
            elif isinstance(widget, (forms.Select, forms.SelectMultiple)):
                css_class = BOOTSTRAP_SELECT_CLASS
            else:
                css_class = BOOTSTRAP_INPUT_CLASS
            existing_class = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{existing_class} {css_class}".strip()


class UserForm(StyledModelForm):
    password = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False, attrs={"placeholder": "Leave blank to keep current password"}),
    )

    class Meta:
        model = User
        fields = (
            "username",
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
            "class_name",
            "face_id",
            "face_image",
            "is_active",
            "is_staff",
            "password",
        )
        widgets = {
            "role": forms.Select(),
            "class_name": forms.TextInput(attrs={"placeholder": "Optional class or group"}),
            "full_name": forms.TextInput(attrs={"placeholder": "Enter full name"}),
            "phone_number": forms.TextInput(attrs={"placeholder": "+998901234567"}),
            "telegram_chat_id": forms.TextInput(attrs={"placeholder": "Optional Telegram chat ID"}),
            "telegram_username": forms.TextInput(attrs={"placeholder": "Optional Telegram username"}),
            "guardian_name": forms.TextInput(attrs={"placeholder": "Optional parent or guardian name"}),
            "parent_phone_number": forms.TextInput(attrs={"placeholder": "Optional parent phone number"}),
            "parent_telegram_chat_id": forms.TextInput(attrs={"placeholder": "Optional parent Telegram chat ID"}),
            "parent_telegram_username": forms.TextInput(attrs={"placeholder": "Optional parent Telegram username"}),
            "face_id": forms.TextInput(attrs={"placeholder": "Leave blank to auto-generate employeeNo"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["face_id"].required = False
        if not self.instance.pk:
            self.fields["face_image"].required = True

    def clean_face_image(self):
        image = self.cleaned_data.get("face_image")
        if not image and not self.instance.pk:
            raise forms.ValidationError("Face image is required for enrollment.")
        if image and hasattr(image, "content_type") and not image.content_type.startswith("image/"):
            raise forms.ValidationError("Upload a valid image file.")
        return image

    def save(self, commit=True):
        password = self.cleaned_data.get("password")
        user = super().save(commit=False)
        ensure_face_id(user)
        if password:
            user.set_password(password)
        elif not user.pk:
            user.set_unusable_password()
        if commit:
            user.save()
        return user
