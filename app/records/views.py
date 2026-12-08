"""HTML endpoints. All domain writes pass through records.services."""
import csv

from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db.models import Prefetch, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from . import services
from .forms import (AccountCreateForm, AccountEditForm, LoginForm, OwnPasswordForm,
                    ParcelFilterForm, ParcelForm, PasswordResetForm)
from .models import AuditLog, Parcel, Photo, User, normalize_tracking_no
from .permissions import can_edit_parcel, can_manage_users, is_developer


class RecordLoginView(LoginView):
    template_name = 'registration/login.html'
    authentication_form = LoginForm
    redirect_authenticated_user = True


class RecordLogoutView(LogoutView):
    next_page = '/login/'


def _errors(form, error):
    if hasattr(error, 'message_dict'):
        for field, errors in error.message_dict.items():
            form.add_error(field if field in form.fields else None, errors)
    else:
        form.add_error(None, error.messages)


def _error(request, text, status):
    return render(request, 'error.html', {'error_message': text, 'error_status': status}, status=status)


def _developer(user):
    if not is_developer(user):
        raise PermissionDenied


def _manager(user):
    if not can_manage_users(user):
        raise PermissionDenied


def _page(request, queryset, size=25):
    page = Paginator(queryset, size).get_page(request.GET.get('page'))
    query = request.GET.copy()
    query.pop('page', None)
    return {'page_obj': page, 'page_query': query.urlencode()}


def _filtered(request, *, allow_trash=True):
    form = ParcelFilterForm(request.GET)
    trash = request.GET.get('trash') == '1'
    if trash:
        _developer(request.user)
        if not allow_trash:
            raise PermissionDenied
    qs = Parcel.objects.select_related('owner')
    qs = qs.filter(deleted_at__isnull=not trash).order_by('-created_at', '-id')
    if form.is_valid():
        data = form.cleaned_data
        if data['q']:
            query = data['q']
            qs = qs.filter(Q(tracking_no__icontains=normalize_tracking_no(query)) | Q(carrier__icontains=query) | Q(note__icontains=query)
                           | Q(owner__display_name__icontains=query))
        if data['owner_name']:
            qs = qs.filter(owner__display_name__icontains=data['owner_name'])
        if data['direction']:
            qs = qs.filter(direction=data['direction'])
        if data['scope'] == 'mine':
            qs = qs.filter(owner=request.user)
        if data['from_date']:
            qs = qs.filter(created_at__date__gte=data['from_date'])
        if data['to_date']:
            qs = qs.filter(created_at__date__lte=data['to_date'])
    else:
        qs = qs.none()
    return form, qs, trash


@login_required
@require_GET
def parcel_list(request):
    form, qs, trash = _filtered(request)
    if not trash:
        # Prefetch only the paginated records' active photo metadata, never image bytes.
        qs = qs.prefetch_related(Prefetch('photos', queryset=Photo.objects.active().only(
            'id', 'parcel_id', 'kind', 'original_name', 'created_at').order_by('created_at', 'id'), to_attr='list_photos'))
    context = {'filter_form': form, 'trash': trash, 'is_developer': is_developer(request.user), **_page(request, qs)}
    for item in context['page_obj']:
        item.list_photo_groups = _photo_groups(item.list_photos if not trash else [])
    return render(request, 'records/list.html', context, status=200 if form.is_valid() else 400)


@login_required
@require_GET
def parcel_detail(request, pk):
    qs = Parcel.objects.select_related('owner')
    if not is_developer(request.user):
        qs = qs.active()
    parcel = get_object_or_404(qs, pk=pk)
    photos = parcel.photos.active() if parcel.deleted_at is None else []
    return render(request, 'records/detail.html', {'parcel': parcel, 'photo_groups': _photo_groups(photos), 'can_edit': can_edit_parcel(request.user, parcel) and parcel.deleted_at is None, 'is_developer': is_developer(request.user)})


def _photo_groups(photos, form=None):
    photos = list(photos)
    return [
        {'kind': kind, 'title': title, 'photos': [photo for photo in photos if photo.kind == kind],
         'field': form[field] if form is not None else None}
        for kind, title, field in ((Photo.Kind.WAYBILL, '运单照片', 'waybill_uploads'), (Photo.Kind.PARCEL, '快递照片', 'parcel_uploads'))
    ]


def _parcel_form(request, parcel=None):
    if parcel is not None and not can_edit_parcel(request.user, parcel):
        raise PermissionDenied
    form = ParcelForm(request.POST or None, request.FILES or None, instance=parcel)
    upload_limited = getattr(request, 'upload_limit_exceeded', False)
    status = 200
    if upload_limited:
        form.add_error(None, '照片超过上传限制：每张最多 5 MiB，两类合计每次最多 5 张。')
        status = 413
    elif request.method == 'POST':
        status = 400
        if form.is_valid():
            try:
                saved = services.save_parcel(actor=request.user, data={key: form.cleaned_data[key] for key in services.PARCEL_FIELDS}, parcel=parcel, expected_version=form.cleaned_data.get('version'), uploads=form.cleaned_data['parcel_uploads'], waybill_uploads=form.cleaned_data['waybill_uploads'], remove_photo_ids=form.cleaned_data['remove_photo_ids'])
            except ValidationError as exc:
                _errors(form, exc)
            except services.ConflictError:
                form.add_error(None, '记录已被其他人修改。请先查看最新记录，再重新编辑。当前输入已保留。')
                status = 409
            else:
                messages.success(request, '记录已保存。')
                return redirect('records:detail', pk=saved.pk)
    photos = parcel.photos.active() if parcel is not None else []
    return render(request, 'records/form.html', {'form': form, 'parcel': parcel, 'photo_groups': _photo_groups(photos, form), 'photo_formats': services.PHOTO_FORMAT_LABEL, 'conflict': status == 409}, status=status)


@login_required
@require_http_methods(['GET', 'POST'])
def parcel_create(request):
    return _parcel_form(request)


@login_required
@require_http_methods(['GET', 'POST'])
def parcel_edit(request, pk):
    return _parcel_form(request, get_object_or_404(Parcel.objects.active(), pk=pk))


@login_required
@require_POST
def parcel_delete(request, pk):
    _developer(request.user)
    parcel = get_object_or_404(Parcel.objects.active(), pk=pk)
    if request.POST.get('confirm') != 'yes':
        return render(request, 'records/confirm_delete.html', {
            'parcel': parcel, 'version': request.POST.get('version', ''),
        })
    try:
        services.delete_parcel(actor=request.user, parcel=parcel, expected_version=request.POST.get('version'))
    except ValidationError as exc:
        return _error(request, ' '.join(exc.messages), 400)
    except services.ConflictError:
        return _error(request, '记录已更新，未执行删除。请刷新后重试。', 409)
    messages.success(request, '记录已移至回收站。')
    return redirect('records:list')


@login_required
@require_POST
def parcel_restore(request, pk):
    _developer(request.user)
    parcel = get_object_or_404(Parcel.objects.filter(deleted_at__isnull=False), pk=pk)
    try:
        services.restore_parcel(actor=request.user, parcel=parcel, expected_version=request.POST.get('version'))
    except ValidationError as exc:
        return _error(request, ' '.join(exc.messages), 400)
    except services.ConflictError:
        return _error(request, '记录已更新，未执行恢复。请刷新后重试。', 409)
    messages.success(request, '记录已恢复。')
    return redirect('records:detail', pk=parcel.pk)


def _visible_photo(pk):
    return get_object_or_404(Photo.objects.active(), pk=pk, parcel__deleted_at__isnull=True)


@login_required
@require_GET
def photo_preview(request, pk):
    return render(request, 'records/photo_preview.html', {'photo': _visible_photo(pk)})


@login_required
@require_GET
def photo(request, pk):
    item = _visible_photo(pk)
    size = request.GET.get('size', 'full')
    if size not in {'full', 'thumb'}:
        raise Http404
    try:
        path = services.safe_photo_path(item.thumb_path if size == 'thumb' else item.file_path)
        handle = path.open('rb')
    except (OSError, ValidationError):
        raise Http404
    response = FileResponse(handle, content_type='image/jpeg')
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Disposition'] = f'inline; filename="{item.pk}.jpg"'
    return response


@login_required
@require_http_methods(['GET', 'POST'])
def password_change(request):
    form = OwnPasswordForm(request.POST or None, user=request.user)
    if request.method == 'POST' and form.is_valid():
        try:
            updated = services.change_own_password(actor=request.user, new_password=form.cleaned_data['new_password'])
        except ValidationError as exc:
            _errors(form, exc)
        else:
            update_session_auth_hash(request, updated)
            messages.success(request, '密码已更新。')
            return redirect('records:list')
    return render(request, 'accounts/form.html', {'form': form, 'title': '修改密码', 'submit_label': '保存密码', 'forced': request.user.must_change_password}, status=400 if request.method == 'POST' else 200)


@login_required
@require_GET
def users(request):
    _manager(request.user)
    qs = User.objects.order_by('username')
    if not is_developer(request.user):
        qs = qs.filter(role=User.Role.USER)
    return render(request, 'accounts/list.html', {'is_developer': is_developer(request.user), **_page(request, qs)})


@login_required
@require_http_methods(['GET', 'POST'])
def user_create(request):
    _manager(request.user)
    form = AccountCreateForm(request.POST or None, actor=request.user)
    if request.method == 'POST' and form.is_valid():
        try:
            services.create_account(actor=request.user, **{key: form.cleaned_data[key] for key in ('username', 'display_name', 'role', 'password')})
        except ValidationError as exc:
            _errors(form, exc)
        else:
            messages.success(request, '用户已创建，首次登录须修改密码。')
            return redirect('records:users')
    return render(request, 'accounts/form.html', {'form': form, 'title': '新增用户', 'submit_label': '创建用户', 'back_users': True}, status=400 if request.method == 'POST' else 200)


@login_required
@require_http_methods(['GET', 'POST'])
def user_edit(request, pk):
    _developer(request.user)
    target = get_object_or_404(User, pk=pk)
    if target.role == User.Role.DEVELOPER:
        raise PermissionDenied
    form = AccountEditForm(request.POST or None, initial={'display_name': target.display_name, 'role': target.role, 'is_active': target.is_active})
    if request.method == 'POST' and form.is_valid():
        try:
            services.update_account(actor=request.user, target=target, **form.cleaned_data)
        except ValidationError as exc:
            _errors(form, exc)
        else:
            messages.success(request, '用户已更新。')
            return redirect('records:users')
    return render(request, 'accounts/form.html', {'form': form, 'title': f'编辑用户 · {target.username}', 'submit_label': '保存', 'back_users': True}, status=400 if request.method == 'POST' else 200)


@login_required
@require_http_methods(['GET', 'POST'])
def user_reset(request, pk):
    _manager(request.user)
    target = get_object_or_404(User, pk=pk)
    if target.role == User.Role.DEVELOPER or target.pk == request.user.pk or (not is_developer(request.user) and target.role != User.Role.USER):
        raise PermissionDenied
    form = PasswordResetForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        try:
            services.reset_account_password(actor=request.user, target=target, password=form.cleaned_data['password'])
        except ValidationError as exc:
            _errors(form, exc)
        else:
            messages.success(request, '临时密码已设置，用户下次登录须修改密码。')
            return redirect('records:users')
    return render(request, 'accounts/form.html', {'form': form, 'title': '重置密码', 'submit_label': '重置密码', 'back_users': True, 'reset_target': target}, status=400 if request.method == 'POST' else 200)


@login_required
@require_GET
def audit(request):
    _developer(request.user)
    return render(request, 'records/audit.html', _page(request, AuditLog.objects.select_related('actor'), 50))


def _csv_value(value):
    value = str(value or '')
    if value.lstrip().startswith(('=', '+', '-', '@')) or value.startswith(('\t', '\r', '\n')):
        return "'" + value
    return value


@login_required
@require_GET
def export_csv(request):
    _developer(request.user)
    form, qs, _ = _filtered(request, allow_trash=False)
    if not form.is_valid():
        return _error(request, '筛选条件无效，请返回列表检查。', 400)
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="parcel-records.csv"'
    response.write('\ufeff')
    writer = csv.writer(response)
    writer.writerow(['类型', '快递单号后四位', '快递公司', '登记时间', '登记人', '备注'])
    for item in qs.iterator(chunk_size=500):
        writer.writerow([_csv_value(value) for value in (item.get_direction_display(), "'" + item.tracking_no, item.carrier, timezone.localtime(item.created_at).strftime('%Y-%m-%d %H:%M'), str(item.owner), item.note)])
    return response
