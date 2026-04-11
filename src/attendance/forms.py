from django import forms

from users.forms import BOOTSTRAP_INPUT_CLASS, BOOTSTRAP_SELECT_CLASS, StyledModelForm

from .models import Schedule


class ScheduleForm(StyledModelForm):
    days_of_week = forms.MultipleChoiceField(
        choices=Schedule.Weekday.choices,
        widget=forms.CheckboxSelectMultiple,
        required=False,
        help_text="Leave empty to apply the schedule every day.",
    )

    class Meta:
        model = Schedule
        fields = ("user", "expected_check_in", "expected_check_out", "days_of_week")
        widgets = {
            "user": forms.Select(),
            "expected_check_in": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
            "expected_check_out": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxSelectMultiple):
                continue
            css_class = BOOTSTRAP_SELECT_CLASS if isinstance(widget, (forms.Select, forms.SelectMultiple)) else BOOTSTRAP_INPUT_CLASS
            existing_class = widget.attrs.get("class", "")
            widget.attrs["class"] = f"{existing_class} {css_class}".strip()
