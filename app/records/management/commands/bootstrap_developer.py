from getpass import getpass

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from records.models import AuditLog, User
from records.services import validate_account_password


class Command(BaseCommand):
    help = "交互式创建唯一开发者；已有开发者时不修改任何账号。"

    def add_arguments(self, parser):
        parser.add_argument("--username", required=True)
        parser.add_argument("--display-name", required=True)

    def handle(self, *args, **options):
        if User.objects.filter(role=User.Role.DEVELOPER).exists():
            self.stdout.write("开发者账号已存在，未作任何修改。")
            return
        password = getpass("开发者密码：")
        if getpass("再次输入密码：") != password:
            raise CommandError("两次密码不一致。")
        try:
            with transaction.atomic():
                user = User(username=options["username"].strip(), display_name=options["display_name"].strip(), role=User.Role.DEVELOPER, must_change_password=False, is_staff=False, is_superuser=False)
                validate_account_password(password, user)
                user.set_password(password)
                user.full_clean()
                user.save()
                AuditLog.objects.create(actor=user, action="user.bootstrap", object_type="user", object_id=str(user.pk), summary="初始化开发者账号")
        except (ValidationError, IntegrityError) as exc:
            raise CommandError("初始化失败，请检查用户名、密码和开发者账号是否已存在。") from exc
        self.stdout.write(self.style.SUCCESS(f"开发者 {user.username} 已创建。"))
