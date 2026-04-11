from datetime import date

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse, reverse_lazy
from django.views.generic import DetailView, FormView, TemplateView, View
from rest_framework import generics, permissions
from rest_framework.response import Response

from face.mixins import StaffRequiredMixin
from users.models import User

from .forms import ScheduleForm
from .models import Attendance, Schedule
from .serializers import AttendanceDetailSerializer, AttendanceRecordSerializer, AttendanceSnapshotSerializer, ScheduleSerializer
from .services import attendance_queryset, build_attendance_snapshots


def get_class_options():
    return User.objects.exclude(class_name="").values_list("class_name", flat=True).distinct().order_by("class_name")


class AttendanceListAPIView(generics.GenericAPIView):
    serializer_class = AttendanceSnapshotSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, *args, **kwargs):
        selected_date = request.query_params.get("date") or date.today().isoformat()
        class_name = request.query_params.get("class")
        role = request.query_params.get("role")
        status_value = request.query_params.get("status")
        late_only = request.query_params.get("late")
        if late_only in {"1", "true", "True"}:
            status_value = Attendance.Status.LATE
        snapshots = build_attendance_snapshots(
            selected_date=selected_date,
            class_name=class_name,
            role=role,
            status_value=status_value,
            search=request.query_params.get("search"),
        )
        serializer = self.get_serializer(snapshots, many=True, context={"request": request})
        return Response(serializer.data)


class AttendanceDetailAPIView(generics.RetrieveAPIView):
    queryset = Attendance.objects.select_related("user", "schedule").prefetch_related("device_logs__device")
    serializer_class = AttendanceDetailSerializer
    permission_classes = [permissions.IsAuthenticated]


class ScheduleListCreateAPIView(generics.ListCreateAPIView):
    queryset = Schedule.objects.select_related("user").order_by("user__full_name", "expected_check_in")
    serializer_class = ScheduleSerializer
    permission_classes = [permissions.IsAdminUser]


class ScheduleDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Schedule.objects.select_related("user").order_by("user__full_name", "expected_check_in")
    serializer_class = ScheduleSerializer
    permission_classes = [permissions.IsAdminUser]


class DashboardView(StaffRequiredMixin, TemplateView):
    template_name = "dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        selected_date = self.request.GET.get("date") or date.today().isoformat()
        attendance_records = attendance_queryset(selected_date=selected_date)
        today = date.fromisoformat(selected_date)
        summary = Attendance.objects.filter(date=today).aggregate(
            present_today=Count("id"),
            late_count=Count("id", filter=Q(status=Attendance.Status.LATE)),
        )
        context.update(
            {
                "page_kicker": "Overview",
                "page_title": "Operations Dashboard",
                "records": attendance_records[:8],
                "selected_date": selected_date,
                "today_count": attendance_records.count(),
                "total_users": User.objects.count(),
                "present_today": summary["present_today"],
                "late_count": summary["late_count"],
                "active_schedules": Schedule.objects.count(),
                "recent_users": User.objects.order_by("-date_joined")[:5],
            }
        )
        return context


class AttendanceView(StaffRequiredMixin, TemplateView):
    template_name = "attendance.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        selected_date = self.request.GET.get("date") or date.today().isoformat()
        selected_class = self.request.GET.get("class", "")
        selected_role = self.request.GET.get("role", "")
        selected_status = self.request.GET.get("status", "")
        search_query = self.request.GET.get("search", "")
        snapshots = build_attendance_snapshots(
            selected_date=selected_date,
            class_name=selected_class,
            role=selected_role or None,
            status_value=selected_status or None,
            search=search_query,
        )
        student_records = [snapshot for snapshot in snapshots if snapshot.user.role == User.Role.STUDENT]
        teacher_records = [snapshot for snapshot in snapshots if snapshot.user.role == User.Role.TEACHER]
        context.update(
            {
                "page_kicker": "Monitoring",
                "page_title": "Attendance Records",
                "selected_date": selected_date,
                "selected_class": selected_class,
                "selected_role": selected_role,
                "selected_status": selected_status,
                "search_query": search_query,
                "available_classes": get_class_options(),
                "role_choices": User.Role.choices,
                "student_records": student_records,
                "teacher_records": teacher_records,
                "total_snapshot_count": len(student_records) + len(teacher_records),
            }
        )
        return context


class AttendanceDetailView(StaffRequiredMixin, DetailView):
    template_name = "attendance_detail.html"
    context_object_name = "attendance_record"
    queryset = Attendance.objects.select_related("user", "schedule").prefetch_related("device_logs__device")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"page_kicker": "Monitoring", "page_title": "Attendance Detail"})
        return context


class ScheduleView(StaffRequiredMixin, FormView):
    template_name = "schedule.html"
    form_class = ScheduleForm
    success_url = reverse_lazy("schedule")

    def dispatch(self, request, *args, **kwargs):
        self.schedule_object = None
        edit_id = request.GET.get("edit")
        if edit_id:
            self.schedule_object = get_object_or_404(Schedule, pk=edit_id)
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        if self.schedule_object is not None:
            kwargs["instance"] = self.schedule_object
        return kwargs

    def form_valid(self, form):
        form.save()
        messages.success(self.request, "Schedule updated successfully." if self.schedule_object else "Schedule assigned successfully.")
        return HttpResponseRedirect(reverse("schedule"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        schedules = Schedule.objects.select_related("user").order_by("user__full_name", "expected_check_in")
        paginator = Paginator(schedules, 10)
        page_obj = paginator.get_page(self.request.GET.get("page"))
        context.update(
            {
                "page_kicker": "Planning",
                "page_title": "Schedule Management",
                "page_obj": page_obj,
                "schedules": page_obj.object_list,
                "editing_schedule": self.schedule_object,
            }
        )
        return context


class ScheduleDeleteView(StaffRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        schedule = get_object_or_404(Schedule, pk=kwargs["pk"])
        schedule.delete()
        messages.success(request, "Schedule deleted successfully.")
        return HttpResponseRedirect(reverse("schedule"))
