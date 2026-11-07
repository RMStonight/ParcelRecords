# 本次功能优化与验证

后续手机上传兼容修复及当前服务应用情况见 [11-phone-upload-fix.md](11-phone-upload-fix.md)。下文保留该次优化的历史验证范围。

日期：2026-11-06（Asia/Shanghai）。本报告对应当前源码；[07-validation.md](07-validation.md) 是优化前的历史证据。现用 `parcel-records-app-1` 容器及现场数据未改动；所有检查使用临时数据库、照片目录和合成账号／图片。

## 用户可见变化

- 不再填写、展示、搜索或导出联系人、电话、单位。数据库历史列保留，服务层拒绝写入这些字段。
- 密码不再做长度、常见密码、纯数字和用户信息相似度判定；允许单字符和中文等任意非空密码。保留确认一致、新旧密码不同、强制改密、旧会话失效及原角色权限。
- 收件／寄件都可选择，新建默认收件。
- 单号明确只填后四位，允许同方向相同尾号，保留前导零。UUID 仍为记录标识；版本冲突仍返回 409。
- 运单照片、快递照片各自支持多选，并按类别展示／移除；两类合计最多 5 张，每张 5 MiB、2000 万像素。
- 支持真实 JPEG、PNG、WebP、HEIC/HEIF、AVIF、BMP、TIFF、静态 GIF。HEIF 仅保存主照片；其他格式的动画／多页图片拒绝。继续校正方向、合成白底、重编码 JPEG、去除 EXIF，保留私有鉴权。
- 列表整行、手机整卡均可进入详情，再按原权限编辑；原生链接支持键盘和关闭 JavaScript 的场景。

## 迁移与运维变化

提交迁移 `app/records/migrations/0002_simplify_parcels_and_classify_photos.py`：移除完整单号唯一约束，先将旧单号保存到 `legacy_tracking_no`，再提取尾号。保留联系人历史列、UUID、owner、version、时间、软删除状态和照片路径；旧照片默认归为“快递照片”。历史单号不足四位时保留原值，后续编辑须补正为四位。不自动合并、删除或清理业务数据。

本次新增 pillow-heif 1.8.1，需要第一次构建／导入新的运行镜像。默认镜像为 `parcel-records-runtime:2026.11-heif1`；镜像只含固定运行依赖。`app/`、`scripts/` 和 `requirements.txt` 只读挂载，Compose 无 build 配置且禁止自动拉取。

依赖不变时，按[部署步骤](05-deployment-and-maintenance.md#7-升级和回滚)先备份、停服、保留旧工程和现场 `.env`／业务目录，替换完整工程，再执行：

```bash
docker compose up -d --force-recreate --no-build --pull never --wait
```

启动核对实际依赖版本；缺失或版本不符时在访问数据目录前拒绝启动。正常启动执行已提交迁移，并在 `/tmp/parcel-static` 重新收集静态资源。整体替换目录后使用 force-recreate 重新建立挂载，不能仅依赖 restart。

0002 不提供自动逆迁移；允许重复尾号后不能保证还原旧唯一约束。回滚使用升级前备份、配套旧工程和旧镜像，在空目录恢复后切换。

## 实际通过的检查

| 检查 | 结果／证据 |
| --- | --- |
| 修改前基线 | 46 项 Django、10 项备份测试、WAL 并发与恢复通过 |
| 最终工程检查 | ARM64 原生、amd64 模拟均通过 check、迁移漂移检查、56 项 Django 测试及 pip check；[ARM64](validation/2026-11-06-optimization/checks-arm64.log)、[amd64](validation/2026-11-06-optimization/checks-amd64.log) |
| 旧版本迁移 | 实际迁移 0001 → 0002；同尾号记录不合并，旧完整单号／联系人、归属、版本、时间、删除状态和照片引用保留 |
| 新图片格式 | 8 种解码格式均实际转为 JPEG；验证 HEIF 主照片选择、HEIF/JPEG 方向、透明白底、元数据剥离、伪 HEIC／动画拒绝，以及两类数量上限、移除和过期提交 |
| 账号与权限 | 单字符创建／重置／强制改密／开发者引导通过；空密码拒绝；原权限、CSRF、会话失效与唯一开发者测试保留 |
| 启动依赖检查 | 1 项测试含缺失包和版本不符两个场景；均在创建数据／照片／备份目录之前退出 |
| 备份恢复 | 两架构各 10 项测试；真实文件 WAL 集成另验证两类照片、4 个 JPEG 文件、稳定密钥、完整性／外键检查和恢复后会话清空 |
| 准备脚本 | 宿主 3 项通过，无 skip；只准备数据挂载，不修改只读代码目录；[日志](validation/2026-11-06-optimization/prepare.log) |
| 固定运行镜像 | ARM64、amd64 构建均成功；[ARM64 构建](validation/2026-11-06-optimization/build-arm64.log)、[amd64 构建](validation/2026-11-06-optimization/build-amd64.log) |
| Gunicorn 启动 | ARM64 Compose 单 app 容器，真实 entrypoint、迁移、静态收集、健康检查通过；[启动](validation/2026-11-06-optimization/startup.log) |
| 不重建镜像更新 | 停止隔离容器，整体替换 app/scripts 目录（不同 inode），在新目录放置仅用于 QA 的 Python／模板／CSS 标记；原镜像 ID 启动后 3 类响应均更新。业务表、会话、密钥和全部照片摘要与更新前一致；[结果](validation/2026-11-06-optimization/runtime-swap-results.json)、[启动日志](validation/2026-11-06-optimization/runtime-swap.log) |
| 浏览器 | Chrome 156.0.8078.80 完整 7 组流程 completed=true，无 JS 错误；包含两类上传、HEIC/AVIF、整行／整卡坐标点击、键盘进入详情、409、重置失效、无 JS 上传／编辑／删除／恢复；[结果](validation/2026-11-06-optimization/browser-results.json)、[日志](validation/2026-11-06-optimization/browser.log) |
| 视觉检查 | 已查看桌面列表、375px 列表及表单截图；375／390／700／701／1440px 无整页横向溢出；[桌面](validation/2026-11-06-optimization/list-1440.png)、[手机列表](validation/2026-11-06-optimization/list-375.png)、[手机表单](validation/2026-11-06-optimization/form-375.png) |
| 清理 | 仅关闭本次隔离验收容器与网络；未操作现场容器；[日志](validation/2026-11-06-optimization/cleanup.log) |

最终共有 70 项独立测试用例（56 Django + 10 备份 + 1 运行依赖拒绝 + 3 准备脚本）；迁移、真实文件并发／恢复和浏览器另计。架构重复运行不重复计数。测试中的预期 403／404／409／413 为拒绝场景断言。

验证过程中，HEIF 朝向测试曾失败：合成样本使用 `Image.Exif` 对象时，pillow-heif 编码器未正确生成旋转属性。改为 EXIF 字节生成有效样本后，解码输出为正确朝向；未添加会导致真实 HEIC 重复旋转的补丁。整行覆盖链接使 Playwright 的单元格 locator 点击被链接拦截；改用单元格中心的真实鼠标坐标验证，点击后实际进入对应详情，未使用强制跳转代替测试。

## 环境与复现命令

本机 macOS／OrbStack，Docker 28.5.2。镜像使用 Python 3.12、SQLite 3.54.1 和 requirements.txt 的固定依赖；amd64 为 Mac 上模拟环境。应用不增加 Node 依赖，浏览器驱动沿用工程外的 Playwright Core 1.65.0。

本次镜像 ID：

- ARM64 `parcel-records-runtime:2026.11-heif1`：`sha256:f7ca42796ff92e5981216c8d3aa04128347deee2e045fccd496819ed2f71528f`
- amd64 `parcel-records-runtime:2026.11-heif1-amd64`：`sha256:6d5b2b82b1ee86a4f2868734bce163c9676301ee725678bad6d1af47ef1d7584`

```bash
docker buildx build --platform linux/arm64 --load -t parcel-records-runtime:2026.11-heif1 .
docker buildx build --platform linux/amd64 --load -t parcel-records-runtime:2026.11-heif1-amd64 .
docker run --rm --network none --read-only --tmpfs /tmp:size=256m,mode=1777 --entrypoint python -v "$PWD:/workspace:ro" -w /workspace parcel-records-runtime:2026.11-heif1 scripts/verify_checks.py
docker run --rm --platform linux/amd64 --network none --read-only --tmpfs /tmp:size=256m,mode=1777 --entrypoint python -v "$PWD:/workspace:ro" -w /workspace parcel-records-runtime:2026.11-heif1-amd64 scripts/verify_checks.py
python3 scripts/test_prepare.py
```

`verify_checks.py` 实际依次执行：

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

上述脚本自动隔离数据目录。浏览器、固定镜像更换测试使用 `/tmp/parcel-improvement-qa-t5ovhlq5/source` 工程副本、相邻独立挂载、`parcel-improvement-qa` Compose 项目和 `127.0.0.1:18181`。临时账号凭据未进入工程／验证证据。主要调用：

```bash
docker compose -f /tmp/parcel-improvement-qa-t5ovhlq5/source/compose.yaml -p parcel-improvement-qa --env-file /tmp/parcel-improvement-qa-t5ovhlq5/acceptance.env up -d --force-recreate --no-build --pull never --wait
node scripts/verify_browser.mjs --credentials /tmp/parcel-improvement-qa-t5ovhlq5/credentials.json --uploads /tmp/parcel-improvement-qa-t5ovhlq5/uploads --output /tmp/parcel-improvement-qa-t5ovhlq5/evidence/browser-final --playwright /tmp/parcel-acceptance-bnd8voom/browser-tools/node_modules/playwright-core/index.mjs --chrome '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
docker compose -f /tmp/parcel-improvement-qa-t5ovhlq5/source/compose.yaml -p parcel-improvement-qa --env-file /tmp/parcel-improvement-qa-t5ovhlq5/acceptance.env down
```

## 修改文件

- 业务与迁移：`app/records/models.py`、`services.py`、`forms.py`、`views.py`、`management/commands/bootstrap_developer.py`、`migrations/0002_simplify_parcels_and_classify_photos.py`、`app/parcel_project/settings.py`。
- 页面：`app/templates/records/list.html`、`form.html`、`detail.html`、`app/templates/includes/field.html`、`app/static/records/app.css`、`app.js`。
- 镜像与部署：`Dockerfile`、`compose.yaml`、`.dockerignore`、`.env.example`、`requirements.in`、`requirements.txt`、`scripts/entrypoint.py`、`scripts/prepare.py`。
- 验证：`app/records/tests/test_models.py`、`test_services.py`、`test_views.py`、`test_improvements.py`；`scripts/test_prepare.py`、`test_migration.py`、`test_runtime.py`、`verify_checks.py`、`verify_integration.py`、`verify_browser.mjs`。
- 文档：`README.md`、`docs/01`～`10` 的相应需求／部署／验证文档、`agents/backend.md`、`frontend.md`、`qa.md`、本次 `docs/validation/2026-11-06-optimization/` 证据、`SHA256SUMS.json`。

## 未执行与限制

- 未升级现用服务、未对现场数据库运行迁移；没有生成或覆盖现场密码／密钥。上线需按维护文档备份后执行。
- 未访问 Ubuntu 实体目标机，也未重启主机、做负载／容量／断电／磁盘满测试；无相应性能保证。
- 没有 iPhone／Android 真机验收；合成 HEIC 转换和桌面浏览器测试不能代表所有机型。苹果高分辨率原片可能超过保留的 5 MiB／2000 万像素限制；Live Photo 视频不作为照片接收。
- 缩放验收使用 CSS zoom:2，不是浏览器原生 200% 缩放；未做读屏与手机原生相册／相机选择器验收。
- amd64 执行了镜像构建与完整工程检查，本次浏览器和固定镜像更换测试使用 ARM64 Gunicorn 容器。
- 未演练跨版本回滚；0002 明确要求通过升级前备份恢复。文件系统与数据库仍存在崩溃一致性边界，没有物理照片清理。
- 本次更新了工程及校验清单，未重新输出压缩包或镜像 tar；镜像仅保留在本机 Docker，源码目录不含业务数据交付副本。
