# 姓名筛选、公司下拉和列表预览更新

后续更新已移除展开按钮、收寄时间输入和记录页用户名，见 [登记时间更新](13-registration-and-deployment.md)。本文保留此前版本的验证记录。

日期：2026-11-07（Asia/Shanghai）。本报告记录本次实际修改和验证；前次手机格式修复见 [11-phone-upload-fix.md](11-phone-upload-fix.md)。

## 用户可见结果

1. 通用搜索增加登记人姓名／登录用户名匹配；另设“登记人”筛选，支持部分名称、用户名及 ASCII 大小写不敏感匹配，与搜索、类型、全部／我的、日期条件取交集。停用账号的历史有效记录仍然可查。开发者导出复用同一筛选。
2. 快递公司使用原生下拉：顺丰速运、京东快递、跨越速运、中通快递、申通快递、圆通快递、韵达快递、极兔快递、邮政快递、EMS、德邦快递、其他快递。新建时需选择；旧自由文本名称只为当前记录追加“原记录”选项，原样保存不改写。新值在表单和服务层同时校验；服务从数据库重读原值，不相信客户端伪造的历史值。
3. 桌面列表把尾号与公司合为一列，中间显示两行备注摘要及“展开内容”。原地展开可看完整备注、登记／更新时间和登录用户名。运单、快递照片按组显示 48px 缩略图及数量，点击可放大、同组上一张／下一张、新窗口打开；Esc 或关闭按钮回到原列表，焦点返回原入口。卡片／行空白仍进入独立详情。无 JavaScript 时原生 details 与照片新窗口链接仍可用。
4. 快递列表原来和现在均为**每页最多 25 条**，按收寄时间、创建时间、UUID 倒序保持稳定顺序；不会一次返回全部记录。现在页脚明确显示总条数和上限；多页时显示当前页／总页数、上一页／下一页。筛选提交回到第一页，翻页保留条件。非数字页码回到第一页，超出范围的页码取最后一页。

列表只预取当前页有效照片的元数据，缩略图使用懒加载；只有点击预览才请求完整照片。图片仍通过原鉴权路由读取，移除的照片、回收站图片不会出现在列表，也不能绕过原访问规则。完整备注仍转义为纯文本。

为避免更新后浏览器继续使用旧 CSS／JS，模板的静态地址增加根据文件内容计算的版本参数；每个 worker 缓存摘要，容器重建后重新计算。代码不增加 Node 或其他运行依赖。

截图：[桌面列表](validation/2026-11-07-list/list-1440.png)、[375px 手机列表](validation/2026-11-07-list/list-375.png)、[手机照片预览](validation/2026-11-07-list/photo-preview-375.png)、[快递公司表单](validation/2026-11-07-list/form-375.png)。图片和账号均为隔离验收环境的合成数据。

## 实际检查

| 项目 | 实际结果 |
| --- | --- |
| 更新前基线 | 61 项 Django 测试、旧库迁移、运行依赖检查、10 项备份测试、WAL／恢复与依赖检查通过；[日志](validation/2026-11-07-list/baseline.log) |
| 最终工程检查 | 系统检查通过；`makemigrations --check --dry-run` 无变化；68 项 Django 测试、1 项运行依赖拒绝、10 项备份测试全部通过；旧库迁移、文件数据库 WAL 并发、照片恢复、pip check 通过；[日志](validation/2026-11-07-list/checks.log) |
| 新增 7 项回归 | 覆盖姓名／用户名、组合筛选与导出权限、25+1 条分页与排序、公司白名单失败无半提交、旧公司保留及伪造拒绝、列表照片可见性与备注转义、分页后的批量查询 |
| 查询范围 | 合成 26 条记录的列表渲染中，业务查询为 count + 当前页 25 条 + 该页照片，共 3 次；不是逐行查询照片，不代表总请求耗时或容量保证 |
| 浏览器 | Chrome 156.0.8078.80，8 组流程通过；除原有角色／会话／冲突／上传／无 JS 流程外，验证姓名和用户名筛选、公司下拉、内容展开、预览切换、Esc、焦点返回、手机关闭、原生无 JS 看图及带版本的静态资源；[结果](validation/2026-11-07-list/browser-results.json)、[日志](validation/2026-11-07-list/browser.log) |
| 布局 | 1440、701、700、390、375px 均检查无整页横向溢出；已查看桌面、375px 列表与照片预览截图；CSS zoom:2 检查通过，未冒充原生缩放 |
| 原图加载 | 浏览器实际检查：列表初始不请求完整图片，点击预览后发起完整图片请求；所有照片仍是受保护 URL |

本次独立自动化测试共 79 项（68 Django + 10 备份 + 1 运行依赖），迁移、WAL／恢复及浏览器另计。拒绝场景的 400／403／404／409／413 日志是预期断言。应用镜像仍是固定运行镜像，无新依赖、无新迁移。

## 命令与隔离范围

在工程根目录运行：

```bash
docker run --rm --network none --read-only --tmpfs /tmp:size=256m,mode=1777 --entrypoint python -v "$PWD:/workspace:ro" -w /workspace parcel-records-runtime:2026.11-heif1 scripts/verify_checks.py
node --check app/static/records/app.js
```

工程检查脚本在临时目录执行：

```bash
python app/manage.py check
python app/manage.py makemigrations --check --dry-run
python app/manage.py test records --verbosity 1
python scripts/test_migration.py
python scripts/test_runtime.py
python scripts/test_backup.py
python scripts/verify_integration.py
python -m pip check
```

浏览器使用独立 `parcel-list-qa` Compose 项目、`127.0.0.1:18182` 及 `/tmp/parcel-list-qa-5a518xja` 下的专用数据／照片／备份目录。正式验证前切换到新的空验收目录并重新交互引导；随机测试开发者密码仅保存在该临时目录，不进入报告或工程。测试不向现用数据库写合成记录。

```bash
docker compose -p parcel-list-qa --env-file /tmp/parcel-list-qa-5a518xja/acceptance.env up -d --force-recreate --no-build --pull never --wait
node scripts/verify_browser.mjs --credentials /tmp/parcel-list-qa-5a518xja/credentials.json --uploads /tmp/parcel-list-qa-5a518xja/uploads --output /tmp/parcel-list-qa-5a518xja/evidence/browser-final --playwright /tmp/parcel-acceptance-bnd8voom/browser-tools/node_modules/playwright-core/index.mjs --chrome '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
```

## 当前环境已应用

在当前工程对应的 `parcel-records-app-1` 上，先成功执行一致备份，归档为 `var/backups/parcel-20261106T165538Z-b27ab73e.tar.gz`（归档名使用 UTC；本地时间为 11 月 7 日）。备份含业务数据及稳定密钥，保留在现场目录，不进入交付清单。

随后执行以下命令，当前容器于 2026-11-07 00:56（Asia/Shanghai）重建成功并健康。镜像仍为 `parcel-records-runtime:2026.11-heif1`，ID `sha256:f7ca42796ff92e5981216c8d3aa04128347deee2e045fccd496819ed2f71528f`，没有构建或拉取镜像。

```bash
docker compose exec -T app python /opt/parcel/scripts/backup.py
docker compose up -d --force-recreate --no-build --pull never --wait
```

[部署日志](validation/2026-11-07-list/deploy.log)和[只读检查结果](validation/2026-11-07-list/deployment-check.json)：健康页与登录页返回 200；实际返回的两个静态资源版本与文件内容匹配；当前容器识别到登记人字段与 12 项公司下拉。未通过真实账号写入或修改现用业务记录，现场数据、照片与密钥挂载继续保留。

已执行 `docker compose -p parcel-list-qa --env-file /tmp/parcel-list-qa-5a518xja/acceptance.env down`，仅关闭本次验收项目；[清理日志](validation/2026-11-07-list/cleanup.log)。

## 修改文件

- 业务：新增 `app/records/constants.py`；更新 `forms.py`、`services.py`、`views.py`。数据模型、所有权限与并发语义不变。
- 页面：`app/templates/records/list.html`、`includes/pagination.html`、新增 `includes/photo_preview.html`、`base.html`、`app/static/records/app.css`／`app.js`、新增 `app/records/templatetags/record_assets.py` 及包初始化。
- 测试：新增 `app/records/tests/test_list_enhancements.py`；已有 `test_views.py`、`test_services.py`、`test_improvements.py`、`test_phone_uploads.py` 与 `scripts/verify_integration.py` 的正常录入样本改用固定选项；`scripts/verify_browser.mjs` 扩展可复现验收。
- 文档：README、需求、UI、架构契约、部署、验收与复验步骤、本报告、截图／日志及 `SHA256SUMS.json`。

## 未执行与限制

- 本次运行 ARM64 固定镜像与本机 Chrome；未重复 amd64、Ubuntu 实体机、iPhone／Android 真机、Safari 或读屏验收。375px 模拟与合成图片不能代表手机原生相册和触控行为。
- 未执行负载、容量、主机重启或断电验证；没有性能保证。图片原有限制与数据库／文件系统的崩溃一致性边界不变。
- 无 JS 或不支持 dialog 的浏览器在新窗口查看单张照片，不提供弹层同组切换；列表上的每张照片均有原生入口。
- 未重新输出源码压缩包或镜像 tar；无新增镜像构建，更新文件与校验清单可供后续交付使用。

实现参考：[Django QuerySet／Prefetch](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#prefetch-related)、[原生 dialog 的行为与可访问性](https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/dialog)。通过状态以本报告的实际测试和截图为依据。
