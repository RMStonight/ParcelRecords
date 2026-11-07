import re
import uuid

from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


def normalize_tracking_no(value):
    """Scanner whitespace is insignificant; ASCII letters are case-insensitive."""
    value = re.sub(r"\s+", "", str(value or ""))
    return value.translate(str.maketrans("abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ"))


class User(AbstractUser):
    class Role(models.TextChoices):
        DEVELOPER = "developer", "开发者"
        ADMIN = "admin", "管理员"
        USER = "user", "普通用户"

    display_name = models.CharField("姓名", max_length=60)
    role = models.CharField("角色", max_length=10, choices=Role.choices, default=Role.USER)
    must_change_password = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["role"], condition=Q(role="developer"), name="one_developer"),
            models.CheckConstraint(condition=Q(role__in=["developer", "admin", "user"]), name="valid_user_role"),
        ]

    def __str__(self):
        return self.display_name or "未命名用户"


class ActiveQuerySet(models.QuerySet):
    def active(self):
        return self.filter(deleted_at__isnull=True)


class Parcel(models.Model):
    class Direction(models.TextChoices):
        IN = "in", "收件"
        OUT = "out", "寄件"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    direction = models.CharField("类型", max_length=3, choices=Direction.choices, default=Direction.IN)
    tracking_no = models.CharField("快递单号后四位", max_length=4)
    legacy_tracking_no = models.CharField(max_length=64, blank=True, editable=False)
    carrier = models.CharField("快递公司", max_length=40)
    # Historical values are retained for migration safety, never accepted by forms/services.
    contact_name = models.CharField("联系人", max_length=60, blank=True, editable=False)
    contact_phone = models.CharField("电话", max_length=32, blank=True, editable=False)
    company = models.CharField("单位", max_length=100, blank=True, editable=False)
    # Retained for historical data only. All current record dates use created_at.
    occurred_at = models.DateTimeField("历史收寄时间", default=timezone.now, editable=False)
    note = models.TextField("备注", max_length=2000, blank=True)
    owner = models.ForeignKey(User, on_delete=models.PROTECT, related_name="parcels")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    edited_at = models.DateTimeField("最新编辑时间", null=True, blank=True, editable=False)
    version = models.PositiveIntegerField(default=1)
    deleted_at = models.DateTimeField(null=True, blank=True)
    objects = ActiveQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=Q(version__gte=1), name="parcel_positive_version"),
            models.CheckConstraint(condition=Q(direction__in=["in", "out"]), name="valid_parcel_direction"),
        ]
        indexes = [
            models.Index(fields=["deleted_at", "-created_at"], name="parcel_active_created_idx"),
            models.Index(fields=["owner", "deleted_at", "-created_at"], name="parcel_owner_created_idx"),
        ]

    def clean(self):
        super().clean()
        self.tracking_no = normalize_tracking_no(self.tracking_no)
        if len(self.tracking_no) != 4:
            raise ValidationError({"tracking_no": "请仅填写快递单号后四位（4 个字符）。"})

    def __str__(self):
        return self.tracking_no


class Photo(models.Model):
    class Kind(models.TextChoices):
        WAYBILL = "waybill", "运单照片"
        PARCEL = "parcel", "快递照片"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    parcel = models.ForeignKey(Parcel, on_delete=models.PROTECT, related_name="photos")
    kind = models.CharField("照片类型", max_length=7, choices=Kind.choices, default=Kind.PARCEL)
    file_path = models.CharField(max_length=240, unique=True)
    thumb_path = models.CharField(max_length=240, unique=True)
    original_name = models.CharField(max_length=255)
    size = models.PositiveIntegerField()
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)
    objects = ActiveQuerySet.as_manager()

    class Meta:
        ordering = ["created_at"]
        constraints = [models.CheckConstraint(condition=Q(kind__in=["waybill", "parcel"]), name="valid_photo_kind")]
        indexes = [models.Index(fields=["parcel", "deleted_at"], name="photo_parcel_active_idx")]


class AuditLog(models.Model):
    actor = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, related_name="audit_logs")
    action = models.CharField(max_length=50)
    object_type = models.CharField(max_length=30)
    object_id = models.CharField(max_length=64)
    summary = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [models.Index(fields=["object_type", "object_id"], name="audit_object_idx")]
