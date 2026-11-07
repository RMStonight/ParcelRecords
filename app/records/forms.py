from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

from .constants import CARRIER_CHOICES, CARRIER_NAMES
from .models import Parcel, User, normalize_tracking_no


class LoginForm(AuthenticationForm):
    username = forms.CharField(label="用户名", widget=forms.TextInput(attrs={"autocomplete": "username", "autofocus": True}))
    password = forms.CharField(label="密码", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))
    error_messages = {"invalid_login": "用户名或密码不正确。", "inactive": "此账号已停用。"}


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": "image/*,.heic,.heif,.hif,.avif,.tif,.tiff", "aria-describedby": "photo-limits"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        if not data:
            return []
        values = data if isinstance(data, (list, tuple)) else [data]
        return [super(MultipleFileField, self).clean(value, initial) for value in values]


class ParcelForm(forms.ModelForm):
    version = forms.IntegerField(min_value=1, required=False, widget=forms.HiddenInput)
    tracking_no = forms.CharField(label="快递单号后四位", help_text="仅填写后四位，可与其他记录相同。", widget=forms.TextInput(attrs={"autocomplete": "off", "maxlength": 4, "minlength": 4}))
    carrier = forms.ChoiceField(label="快递公司", choices=[("", "请选择快递公司"), *CARRIER_CHOICES])
    waybill_uploads = MultipleFileField(label="添加运单照片", required=False)
    parcel_uploads = MultipleFileField(label="添加快递照片", required=False)
    remove_photo_ids = forms.MultipleChoiceField(label="移除照片", required=False, widget=forms.CheckboxSelectMultiple)

    class Meta:
        model = Parcel
        fields = ["direction", "tracking_no", "carrier", "note"]
        labels = {"direction": "类型", "carrier": "快递公司", "note": "备注"}
        widgets = {"note": forms.Textarea(attrs={"rows": 4})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["remove_photo_ids"].choices = []
        if self.instance and not self.instance._state.adding:
            # Preserve historical free-text companies without allowing new arbitrary values.
            if self.instance.carrier and self.instance.carrier not in CARRIER_NAMES:
                self.fields["carrier"].choices = [*self.fields["carrier"].choices,
                    (self.instance.carrier, f"{self.instance.carrier}（原记录）")]
            self.fields["version"].required = True
            self.fields["version"].initial = self.instance.version
            self.fields["remove_photo_ids"].choices = [(str(p.pk), p.original_name) for p in self.instance.photos.filter(deleted_at__isnull=True)]
        # Validation is repeated transactionally by the service; this form
        # must never mutate or save the model instance passed to the service.

    def clean_tracking_no(self):
        value = normalize_tracking_no(self.cleaned_data["tracking_no"])
        if len(value) != 4:
            raise ValidationError("请仅填写快递单号后四位（4 个字符）。")
        return value

    def _post_clean(self):
        # ModelForm's default _post_clean mutates instance and could overwrite an
        # edit's original version. Validate data only; the service validates model.
        pass


class ParcelFilterForm(forms.Form):
    q = forms.CharField(label="搜索", required=False, max_length=100, widget=forms.TextInput(attrs={"placeholder": "尾号、公司、备注或登记人姓名", "type": "search"}))
    owner_name = forms.CharField(label="登记人", required=False, max_length=60, widget=forms.TextInput(attrs={"placeholder": "登记人姓名", "type": "search"}))
    direction = forms.ChoiceField(label="类型", required=False, choices=[("", "全部类型"), *Parcel.Direction.choices])
    scope = forms.ChoiceField(label="记录范围", required=False, choices=[("all", "所有记录"), ("mine", "我的记录")])
    from_date = forms.DateField(label="开始日期", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    to_date = forms.DateField(label="结束日期", required=False, widget=forms.DateInput(attrs={"type": "date"}))

    def clean(self):
        data = super().clean()
        if data.get("from_date") and data.get("to_date") and data["from_date"] > data["to_date"]:
            raise ValidationError("开始日期不能晚于结束日期。")
        return data


class ConfirmPasswordMixin:
    def clean(self):
        data = super().clean()
        password = data.get("password")
        if password and password != data.get("password_confirm"):
            self.add_error("password_confirm", "两次密码不一致。")
        return data


class AccountCreateForm(ConfirmPasswordMixin, forms.Form):
    username = forms.CharField(label="用户名", max_length=150, validators=[User.username_validator])
    display_name = forms.CharField(label="姓名", max_length=60)
    role = forms.ChoiceField(label="角色", choices=[("user", "普通用户"), ("admin", "管理员")])
    password = forms.CharField(label="初始密码", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password_confirm = forms.CharField(label="确认密码", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, *args, actor, **kwargs):
        super().__init__(*args, **kwargs)
        if actor.role != User.Role.DEVELOPER:
            self.fields["role"].choices = [("user", "普通用户")]
            self.fields["role"].widget = forms.HiddenInput()
            self.fields["role"].initial = "user"


class AccountEditForm(forms.Form):
    display_name = forms.CharField(label="姓名", max_length=60)
    role = forms.ChoiceField(label="角色", choices=[("user", "普通用户"), ("admin", "管理员")])
    is_active = forms.BooleanField(label="启用账号", required=False)


class PasswordResetForm(ConfirmPasswordMixin, forms.Form):
    password = forms.CharField(label="临时密码", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password_confirm = forms.CharField(label="确认密码", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))


class OwnPasswordForm(forms.Form):
    current_password = forms.CharField(label="当前密码", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))
    new_password = forms.CharField(label="新密码", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password_confirm = forms.CharField(label="确认新密码", strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))

    def __init__(self, *args, user, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean_current_password(self):
        value = self.cleaned_data["current_password"]
        if not self.user.check_password(value):
            raise ValidationError("当前密码不正确。")
        return value

    def clean(self):
        data = super().clean()
        if data.get("new_password") and data.get("new_password") != data.get("password_confirm"):
            self.add_error("password_confirm", "两次密码不一致。")
        if data.get("new_password"):
            password_validation.validate_password(data["new_password"], self.user)
            if data["new_password"] == data.get("current_password"):
                self.add_error("new_password", "新密码不能与当前密码相同。")
        return data
