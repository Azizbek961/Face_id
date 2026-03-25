import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db.models import Q
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse, reverse_lazy
from django.views.decorators.http import require_POST
from django.views.generic import CreateView, ListView, UpdateView, View
from rest_framework import generics, permissions

from attendance.telegram import resolve_telegram_recipients, send_test_telegram_message
from devices.hikvision_service import sync_user
from face.mixins import StaffRequiredMixin

from .forms import UserForm
from .models import User
from .serializers import UserSerializer

logger = logging.getLogger(__name__)


class UserListCreateAPIView(generics.ListCreateAPIView):
    queryset = User.objects.order_by("full_name")
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAdminUser]


class UserDetailAPIView(generics.RetrieveUpdateAPIView):
    queryset = User.objects.order_by("full_name")
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAdminUser]


class UserListView(StaffRequiredMixin, ListView):
    model = User
    template_name = "users.html"
    context_object_name = "users"
    paginate_by = 10

    def get_queryset(self):
        queryset = User.objects.order_by("full_name")
        search = self.request.GET.get("search", "").strip()
        role = self.request.GET.get("role", "").strip()
        class_name = self.request.GET.get("class", "").strip()

        if search:
            queryset = queryset.filter(
                Q(full_name__icontains=search)
                | Q(username__icontains=search)
                | Q(face_id__icontains=search)
                | Q(phone_number__icontains=search)
                | Q(telegram_username__icontains=search)
            )
        if role:
            queryset = queryset.filter(role=role)
        if class_name:
            queryset = queryset.filter(class_name__iexact=class_name)
        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "page_kicker": "Directory",
                "page_title": "User Management",
                "search_query": self.request.GET.get("search", ""),
                "selected_role": self.request.GET.get("role", ""),
                "selected_class": self.request.GET.get("class", ""),
                "role_choices": User.Role.choices,
                "available_classes": User.objects.exclude(class_name="").values_list("class_name", flat=True).distinct().order_by("class_name"),
            }
        )
        return context


class UserCreateView(StaffRequiredMixin, CreateView):
    model = User
    form_class = UserForm
    template_name = "user_form.html"
    success_url = reverse_lazy("users")

    def form_valid(self, form):
        response = super().form_valid(form)
        sync_result = sync_user(self.object)
        if sync_result.success:
            messages.success(self.request, "User created and synced successfully.")
        else:
            messages.warning(self.request, f"User created, but device sync failed: {sync_result.message}")
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"page_kicker": "Directory", "page_title": "Add User"})
        return context


class UserUpdateView(StaffRequiredMixin, UpdateView):
    model = User
    form_class = UserForm
    template_name = "user_form.html"
    success_url = reverse_lazy("users")

    def get_initial(self):
        initial = super().get_initial()
        initial["password"] = ""
        return initial

    def form_valid(self, form):
        response = super().form_valid(form)
        if self.object.face_image:
            sync_result = sync_user(self.object)
            if sync_result.success:
                messages.success(self.request, "User updated and synced successfully.")
            else:
                messages.warning(self.request, f"User updated, but device sync failed: {sync_result.message}")
        else:
            messages.success(self.request, "User updated successfully.")
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"page_kicker": "Directory", "page_title": "Edit User"})
        return context


class UserDeleteView(StaffRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        user = get_object_or_404(User, pk=kwargs["pk"])
        user.delete()
        messages.success(request, "User deleted successfully.")
        return HttpResponseRedirect(reverse("users"))


class UserSyncView(StaffRequiredMixin, View):
    def post(self, request, *args, **kwargs):
        user = get_object_or_404(User, pk=kwargs["pk"])
        result = sync_user(user)
        if result.success:
            messages.success(request, result.message)
        else:
            messages.warning(request, f"Sync failed: {result.message}")
        return HttpResponseRedirect(reverse("users"))


@login_required
@user_passes_test(lambda user: user.is_staff)
@require_POST
def send_test_telegram_view(request, user_id):
    logger.info(
        "Send test Telegram view triggered. user_id=%s request_user_id=%s method=%s",
        user_id,
        getattr(request.user, "pk", None),
        request.method,
    )
    user = get_object_or_404(User, pk=user_id)

    if not resolve_telegram_recipients(user):
        logger.warning("Send test Telegram rejected because user_id=%s has no Telegram recipient", user.pk)
        return JsonResponse(
            {
                "success": False,
                "message": "Telegram recipient is not configured for this user.",
                "user_id": user.pk,
            },
            status=400,
        )

    logger.info("Calling Telegram test sender for user_id=%s chat_id=%s", user.pk, user.telegram_chat_id)
    result = send_test_telegram_message(user_id=user.pk)
    logger.info(
        "Send test Telegram completed. user_id=%s success=%s message=%s",
        user.pk,
        result.success,
        result.message,
    )
    return JsonResponse(
        {
            "success": result.success,
            "message": result.message,
            "user_id": user.pk,
            "full_name": user.full_name,
        },
        status=200 if result.success else 502,
    )
