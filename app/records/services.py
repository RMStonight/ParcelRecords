"""The only application write boundary. Views must not mutate models directly."""
import io
import os
import uuid
import warnings
from pathlib import Path

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener

from .constants import CARRIER_NAMES
from .models import AuditLog, Parcel, Photo, User, normalize_tracking_no
from .permissions import can_edit_parcel, can_manage_users, is_developer

MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_PHOTO_PIXELS = 20_000_000
MAX_PHOTOS = 5
PARCEL_FIELDS = frozenset({"direction", "tracking_no", "carrier", "note"})
PHOTO_FORMATS = {"JPEG", "MPO", "PNG", "WEBP", "HEIF", "AVIF", "BMP", "TIFF", "GIF"}
PHOTO_FORMAT_LABEL = "JPEG、PNG、WebP、HEIC/HEIF、AVIF、BMP、TIFF 或静态 GIF"
# Decode only the primary photograph, not Apple's depth maps, HDR gain maps or thumbnails.
register_heif_opener(thumbnails=False, depth_images=False, aux_images=False)


def validate_account_password(password, user=None):
    """No strength policy; keep empty/unusable credentials out of all write paths."""
    if not isinstance(password, str) or not password:
        raise ValidationError("密码不能为空。")
    validate_password(password, user)


class ConflictError(Exception):
    """The supplied version is stale; user must review the current record."""


def _actor(actor, *, allow_password_change=False):
    if not actor or not actor.is_authenticated or actor.pk is None:
        raise PermissionDenied
    try:
        fresh = User.objects.get(pk=actor.pk)
    except User.DoesNotExist as exc:
        raise PermissionDenied from exc
    if not fresh.is_active or (fresh.must_change_password and not allow_password_change):
        raise PermissionDenied
    return fresh


def _version(expected):
    if isinstance(expected, bool):
        raise ValidationError("记录版本无效，请刷新页面。")
    try:
        parsed = int(expected)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValidationError("记录版本无效，请刷新页面。") from exc
    if parsed < 1 or str(parsed) != str(expected):
        raise ValidationError("记录版本无效，请刷新页面。")
    return parsed


def _audit(actor, action, obj, summary):
    AuditLog.objects.create(actor=actor, action=action, object_type="parcel" if isinstance(obj, Parcel) else "user", object_id=str(obj.pk), summary=summary)


def safe_photo_path(relative_path):
    """Resolve only paths below private MEDIA_ROOT, including symlink checks."""
    root = Path(settings.MEDIA_ROOT).resolve()
    relative = Path(relative_path)
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise ValidationError("照片路径无效。")
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or path == root:
        raise ValidationError("照片路径无效。")
    return path


def _prepare_photo(upload):
    if getattr(upload, "size", 0) > MAX_PHOTO_BYTES:
        raise ValidationError("每张照片不能超过 5 MiB。")
    raw = upload.read(MAX_PHOTO_BYTES + 1)
    if len(raw) > MAX_PHOTO_BYTES:
        raise ValidationError("每张照片不能超过 5 MiB。")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in PHOTO_FORMATS:
                    raise ValidationError(f"此文件识别为 {source.format or '未知'} 格式，暂不支持。请上传 {PHOTO_FORMAT_LABEL} 照片。")
                if source.width * source.height > MAX_PHOTO_PIXELS:
                    raise ValidationError("照片不能超过 2000 万像素。")
                # HEIF and MPF JPEG/MPO can contain a primary still plus auxiliary
                # images (for example an HDR gain map). Pillow opens the primary;
                # do not iterate auxiliary frames or treat these containers as animation.
                if source.format not in {"HEIF", "MPO"} and getattr(source, "n_frames", 1) > 1:
                    raise ValidationError("请上传静态照片，不支持动画或多页图片。")
                source.load()
                if source.width * source.height > MAX_PHOTO_PIXELS:
                    raise ValidationError("照片不能超过 2000 万像素。")
                oriented = ImageOps.exif_transpose(source)
                if oriented.mode in {"RGBA", "LA"} or (oriented.mode == "P" and "transparency" in oriented.info):
                    rgba = oriented.convert("RGBA")
                    image = Image.new("RGB", rgba.size, "white")
                    image.paste(rgba, mask=rgba.getchannel("A"))
                else:
                    image = oriented.convert("RGB")
                image.thumbnail((2560, 2560), Image.Resampling.LANCZOS)
                # A new pixel-only image ensures EXIF/ICC/comments are not retained.
                image = Image.frombytes("RGB", image.size, image.tobytes())
                output = io.BytesIO()
                image.save(output, "JPEG", quality=88, optimize=True)
                thumbnail = image.copy()
                thumbnail.thumbnail((480, 480), Image.Resampling.LANCZOS)
                thumb = io.BytesIO()
                thumbnail.save(thumb, "JPEG", quality=82, optimize=True)
                return {"full": output.getvalue(), "thumb": thumb.getvalue(), "width": image.width, "height": image.height, "original_name": Path(str(getattr(upload, "name", "photo"))).name[:255]}
    except ValidationError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, SyntaxError, EOFError, RuntimeError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise ValidationError(f"无法读取照片，请使用完整的 {PHOTO_FORMAT_LABEL} 文件。") from exc


def _write_photo(parcel, prepared, written):
    photo_id = uuid.uuid4()
    directory = f"{timezone.localdate():%Y/%m}"
    full_name = f"{directory}/{photo_id.hex}.jpg"
    thumb_name = f"{directory}/{photo_id.hex}.thumb.jpg"
    for name, contents in ((full_name, prepared["full"]), (thumb_name, prepared["thumb"])):
        target = safe_photo_path(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation avoids overwriting an existing managed object.
        with target.open("xb") as handle:
            written.append(target)
            handle.write(contents)
            handle.flush()
            os.fsync(handle.fileno())
        # Persist each new directory entry before a database commit can refer to it.
        # MEDIA_ROOT is a local Linux bind mount in the supported Docker deployment.
        directory_path = target.parent
        media_root = Path(settings.MEDIA_ROOT).resolve()
        while directory_path.is_relative_to(media_root):
            descriptor = os.open(directory_path, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
            if directory_path == media_root:
                break
            directory_path = directory_path.parent
    return Photo.objects.create(id=photo_id, parcel=parcel, kind=prepared["kind"], file_path=full_name, thumb_path=thumb_name, original_name=prepared["original_name"], size=len(prepared["full"]), width=prepared["width"], height=prepared["height"])


def save_parcel(*, actor, data, parcel=None, expected_version=None, uploads=(), waybill_uploads=(), remove_photo_ids=()):
    actor = _actor(actor)
    uploads = tuple(uploads)
    waybill_uploads = tuple(waybill_uploads)
    if len(uploads) + len(waybill_uploads) > MAX_PHOTOS:
        raise ValidationError("运单照片和快递照片合计最多保留 5 张。")
    if parcel is not None and not can_edit_parcel(actor, parcel):
        raise PermissionDenied
    expected = _version(expected_version) if parcel is not None else None
    unknown = set(data) - PARCEL_FIELDS
    if unknown:
        raise ValidationError("包含不允许修改的字段。")
    prepared = []
    for kind, items, field in ((Photo.Kind.WAYBILL, waybill_uploads, "waybill_uploads"), (Photo.Kind.PARCEL, uploads, "parcel_uploads")):
        for upload in items:
            try:
                prepared.append({**_prepare_photo(upload), "kind": kind})
            except ValidationError as exc:
                raise ValidationError({field: exc.messages}) from exc
    try:
        removed = {uuid.UUID(str(value)) for value in remove_photo_ids}
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError("照片编号无效。") from exc
    written = []
    try:
        with transaction.atomic():
            actor = _actor(actor)
            if parcel is None:
                if removed:
                    raise ValidationError("新记录没有可移除的照片。")
                current = Parcel(owner=actor)
            else:
                current = Parcel.objects.get(pk=parcel.pk)
                if not can_edit_parcel(actor, current):
                    raise PermissionDenied
                if current.deleted_at is not None or current.version != expected:
                    raise ConflictError("记录已被修改或删除，请刷新后重试。")
            carrier = data.get("carrier", current.carrier)
            if carrier not in CARRIER_NAMES and (parcel is None or carrier != current.carrier):
                raise ValidationError({"carrier": "请选择列表中的快递公司；未列出的请选择其他快递。"})
            for key, value in data.items():
                setattr(current, key, normalize_tracking_no(value) if key == "tracking_no" else value)
            current.full_clean()
            if parcel is None:
                current.save()
            else:
                active = set(current.photos.active().values_list("id", flat=True))
                if not removed.issubset(active):
                    raise ValidationError("只能移除当前记录仍在使用的照片。")
                if len(active) - len(removed) + len(prepared) > MAX_PHOTOS:
                    raise ValidationError("运单照片和快递照片合计最多保留 5 张。")
                changes = {key: getattr(current, key) for key in PARCEL_FIELDS}
                edited_at = timezone.now()
                changes.update(version=F("version") + 1, updated_at=edited_at, edited_at=edited_at)
                updated = Parcel.objects.filter(pk=current.pk, version=expected, deleted_at__isnull=True).update(**changes)
                if updated != 1:
                    raise ConflictError("记录已被修改，请刷新后重试。")
                if removed:
                    current.photos.filter(pk__in=removed, deleted_at__isnull=True).update(deleted_at=timezone.now())
                current.refresh_from_db()
            for image in prepared:
                _write_photo(current, image, written)
            summary = "创建快递记录" if parcel is None else "更新快递记录"
            _audit(actor, "parcel.create" if parcel is None else "parcel.update", current, f"{summary}；新增照片 {len(prepared)} 张，移除 {len(removed)} 张")
            return current
    except IntegrityError as exc:
        for path in written:
            path.unlink(missing_ok=True)
        raise ValidationError("数据不满足约束，请检查后重试。") from exc
    except BaseException:
        for path in written:
            path.unlink(missing_ok=True)
        raise


def _set_deleted(*, actor, parcel, expected_version, deleted):
    expected = _version(expected_version)
    try:
        with transaction.atomic():
            actor = _actor(actor)
            if not is_developer(actor):
                raise PermissionDenied
            current = Parcel.objects.get(pk=parcel.pk)
            if current.version != expected or (current.deleted_at is not None) == deleted:
                raise ConflictError("记录状态已改变，请刷新后重试。")
            query = Parcel.objects.filter(pk=current.pk, version=expected, deleted_at__isnull=deleted)
            if query.update(deleted_at=timezone.now() if deleted else None, version=F("version") + 1, updated_at=timezone.now()) != 1:
                raise ConflictError("记录状态已改变，请刷新后重试。")
            current.refresh_from_db()
            _audit(actor, "parcel.delete" if deleted else "parcel.restore", current, "删除快递记录" if deleted else "恢复快递记录")
            return current
    except IntegrityError as exc:
        raise ValidationError("数据不满足约束，未改变记录状态。") from exc


def delete_parcel(*, actor, parcel, expected_version):
    return _set_deleted(actor=actor, parcel=parcel, expected_version=expected_version, deleted=True)


def restore_parcel(*, actor, parcel, expected_version):
    return _set_deleted(actor=actor, parcel=parcel, expected_version=expected_version, deleted=False)


def create_account(*, actor, username, display_name, password, role="user"):
    try:
        with transaction.atomic():
            actor = _actor(actor)
            if not can_manage_users(actor) or role not in {User.Role.USER, User.Role.ADMIN} or (actor.role == User.Role.ADMIN and role != User.Role.USER):
                raise PermissionDenied
            user = User(username=username.strip(), display_name=display_name.strip(), role=role, must_change_password=True)
            validate_account_password(password, user)
            user.set_password(password)
            user.full_clean()
            user.save()
            _audit(actor, "user.create", user, f"创建账号 {user.username}")
            return user
    except IntegrityError as exc:
        raise ValidationError("用户名已存在。") from exc


def reset_account_password(*, actor, target, password):
    with transaction.atomic():
        actor = _actor(actor)
        target = User.objects.get(pk=target.pk)
        if not can_manage_users(actor) or target.role == User.Role.DEVELOPER or target.pk == actor.pk or (actor.role == User.Role.ADMIN and target.role != User.Role.USER):
            raise PermissionDenied
        validate_account_password(password, target)
        target.set_password(password)
        target.must_change_password = True
        target.save(update_fields=["password", "must_change_password"])
        _audit(actor, "user.password_reset", target, f"重置账号 {target.username} 的密码")
        return target


def update_account(*, actor, target, display_name, role, is_active):
    with transaction.atomic():
        actor = _actor(actor)
        target = User.objects.get(pk=target.pk)
        if not is_developer(actor) or target.role == User.Role.DEVELOPER or role not in {User.Role.ADMIN, User.Role.USER}:
            raise PermissionDenied
        if type(is_active) is not bool:
            raise ValidationError("账号状态无效。")
        target.display_name = display_name.strip()
        target.role = role
        target.is_active = is_active
        target.full_clean()
        target.save(update_fields=["display_name", "role", "is_active"])
        _audit(actor, "user.update", target, f"更新账号 {target.username}")
        return target


def change_own_password(*, actor, new_password):
    with transaction.atomic():
        actor = _actor(actor, allow_password_change=True)
        validate_account_password(new_password, actor)
        if actor.check_password(new_password):
            raise ValidationError("新密码不能与当前密码相同。")
        actor.set_password(new_password)
        actor.must_change_password = False
        actor.save(update_fields=["password", "must_change_password"])
        _audit(actor, "user.password_change", actor, "修改本人密码")
        return actor
