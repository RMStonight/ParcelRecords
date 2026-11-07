# 优化前的维护与验证记录

此报告保留优化前的历史证据，不代表当前字段、图片格式或部署方式。当前变更与实测见 [本次优化验证](10-optimization-validation.md)。

日期：2026-11-06（Asia/Shanghai）。目标：当前 Mac 可运行与测试，未来部署在 amd64 Ubuntu。维持 Django + SQLite + 服务端模板、一个应用镜像和一个常驻容器。

原始交付的 44 项 Django／4 项备份测试及其环境记录保存在 [原交付记录](validation/2026-11-06-baseline.md)。原记录中“无 Docker”的结论只适用于当时环境，不代表本机现状。

## 上次维护结果

本机验收已完成：ARM64 镜像在 Mac 的 OrbStack 中运行，amd64 镜像在同一引擎的跨架构模拟环境中构建并验证。两者均实际加载 SQLite 3.54.1。下面的通过结果只覆盖这些环境；Ubuntu 目标主机与手机实机仍待执行。

| 检查 | 实测状态 |
| --- | --- |
| Docker Compose 配置、单 app 服务、空目录迁移及健康启动 | 已通过本机 OrbStack ARM64 实测 |
| 交互创建唯一开发者 | 已通过两次隐藏密码提示；随机测试凭据不进入工程 |
| 原始 Django 44 项 | 已在原始 ARM64 镜像复核通过 |
| 修改后的业务回归 | 最终 ARM64 与 amd64 镜像分别通过全部 46 项 Django 测试 |
| 备份恢复脚本 | 宿主机及两种最终镜像分别通过 10 项，包括校验和正确但外键损坏的恢复包 |
| 首次准备脚本 | 宿主机 3 项通过；使用临时工程副本，未 skip |
| 系统检查、迁移漂移、依赖检查 | 两种最终镜像均通过；没有新增或遗漏迁移、没有依赖冲突 |
| 真实文件 WAL 与并发集成 | 两种最终镜像均通过；独立连接竞争产生一次成功和一次冲突，最终版本 2、更新审计恰好一条 |
| 浏览器流程 | 最终 ARM64 容器上的 Chrome 完整 7 组流程通过，completed=true，未记录 JavaScript 错误；桌面与 375／390／700／701px 检查通过 |
| SQLite 3.54.1、双架构构建 | ARM64 原生和 amd64 模拟构建通过；最终运行库版本核对通过，最终镜像无编译器 |
| Gunicorn／静态资源 | ARM64 Compose 健康启动和浏览器访问通过；amd64 模拟容器的真实 entrypoint、迁移、Gunicorn、健康页、登录 HTML、CSS 均通过 |
| 容器重启、重建、照片迁移 | 已执行并比对业务表、照片和密钥一致；原浏览器会话与照片仍可访问 |
| 在线备份及空目录恢复 | 已执行；完整比对通过，恢复前 8 个 Session、恢复后 0 个，旧会话失效；开发者与普通用户重新登录抽查通过 |
| 非空恢复目标 | 服务停止时再次恢复，明确拒绝；原业务内容未被覆盖 |
| Ubuntu amd64 实体目标机、主机重启 | 未执行，没有该目标主机访问方式；不重启运行其他服务的 Mac／Docker 引擎 |
| iPhone／Android 真机相机与相册上传 | 未执行，没有真实设备；Chrome 视口与合成文件不代替真机 |

## 环境与隔离

- 宿主机：macOS，Darwin 25.3.0 arm64；宿主 Python 3.14.3 仅用于准备／独立脚本。
- Docker CLI／Engine：28.5.2；Compose v2.40.3；context=orbstack；引擎 linux/arm64。
- 容器 Python：3.12.16；Django 5.2.19、Gunicorn 26.2.0、WhiteNoise 6.12.0、Pillow 13.0.0。
- 浏览器：本机 Chrome 156.0.8078.80，Playwright Core 1.65.0，独立临时浏览器上下文；没有读取个人浏览器配置。
- 验收使用 `parcel-acceptance` 项目、`/private/tmp/parcel-acceptance-*` 中的独立挂载和 `127.0.0.1:18080`。8080 已被其他项目占用，未改动该服务。
- 业务回归通过临时数据库／照片目录执行。测试数据全部合成，工程根目录未创建正式 `.env`、数据库、业务照片或开发者密码。
- Compose 内以 UID 501／GID 20 运行；默认独立镜像以 UID 10001 运行。实际检查了代码目录只读、单 app 服务、镜像不含密钥／数据库／`.env`、运行时没有 gcc。镜像构建可有中间阶段，不增加运行服务。
- 验收结束已 `down` 移除 `parcel-acceptance` 容器和网络；验收数据／备份留在临时目录，未作为生产部署。原有两个其他业务容器继续运行。最终两个镜像标签保留在本机，源码包不包含镜像。

共有 **59 个独立测试用例**（46 Django + 10 备份 + 3 准备脚本）。相同用例在两种架构重复执行，不重复计数；WAL 集成、浏览器和运维演练另列。

## 发现并处理的问题

| 问题与复现 | 处理 |
| --- | --- |
| SHA256SUMS 中列有 `.env.example`、`.dockerignore`、`.gitignore`，实际目录缺失；`python3 scripts/prepare.py` 抛 FileNotFoundError | 补回配置示例和排除规则，增加隔离首次准备测试；交付须包含点文件 |
| 默认 Python 基础镜像实际加载 SQLite 3.46.1，包为 3.46.1-7+deb13u2；其官方补丁清单无 WAL-reset 修复 | 固定基础镜像多架构摘要，在构建阶段校验官方源码 SHA3-256 后编译 SQLite 3.54.1，最终镜像只复制共享库并检查 Python 实际加载版本 |
| 密钥文件丢失或过短仍可生成备份；环境密钥被旧文件错误覆盖；恢复缺少稳定密钥仍继续 | 明确文件／环境来源，验证有效长度及摘要；环境冲突或缺失直接失败；旧环境备份无摘要时仍需维护者保证原配置 |
| SQLite integrity_check 不验证外键，旧脚本未做 foreign_key_check | 备份与恢复均检查外键；恢复拒绝发生在安装数据库／照片之前 |
| 无 JavaScript 时点击删除立即执行，缺少确认步骤 | 首次 POST 显示服务端确认页，最终 `confirm=yes` 保留原版本并再次授权；取消不改动数据，过期确认返回 409 |
| 重置页缺少目标显示名及旧会话失效后果 | 明确目标姓名、用户名、强制改密和旧会话失效 |
| 上传截断后丢失可保留文本；第六张图片触发通用 400 | 流式处理器拒绝第六张，整次保存失败并返回 413 表单；保留已解析字段、提示重新选择照片 |
| 字段没有可见必填标记和字段错误摘要 | 补充必填标记及可跳转到字段的错误摘要 |
| 390px 用户页溢出到 489px | 为表格滚动容器建立定位上下文；修复隐藏表头绝对定位逃逸 |
| 701px 桌面断点长单位挤成单字竖排；手机筛选选项被压缩 | 桌面表格设置最小宽度并局部滚动；手机筛选换行，详情单列，表单控件 16px、主按钮至少 44px |

备份新增回归曾在原始实现上复现 5 处失败（含两个子场景），修复后通过。SQLite 第一次替换共享库时仍加载系统库，构建版本断言拦截了该镜像；修正动态库搜索路径后，两种最终镜像均实际加载 3.54.1。浏览器脚本曾因匹配未转大写的运单号失败，已修正测试定位；产品的运单规范化规则未放松。

SQLite 依据：[官方 WAL-reset 说明](https://www.sqlite.org/wal.html#walreset)、[Debian 对应补丁清单](https://sources.debian.org/patches/sqlite3/3.46.1-7%2Bdeb13u2/)、[SQLite 3.54.1](https://www.sqlite.org/releaselog/3_54_1.html)、[官方下载校验和](https://www.sqlite.org/download.html)。没有把实际数据库测试通过当作该上游竞态已被触发或完全故障注入证明。

## 执行命令与证据

执行方式及未来目标机复验见 [09-revalidation.md](09-revalidation.md)。本次验收目录为 `/private/tmp/parcel-acceptance-bnd8voom`，核心调用如下（省略日志重定向，构建命令以等价复验形式列出）；这里记录的是一次性 QA 环境，不是现场配置：

```bash
docker buildx build --platform linux/arm64 --load -t parcel-records:verified-arm64 .
docker buildx build --platform linux/amd64 --load -t parcel-records:verified-amd64 .
docker compose -p parcel-acceptance --env-file /private/tmp/parcel-acceptance-bnd8voom/acceptance.env up -d --force-recreate --wait
docker compose -p parcel-acceptance --env-file /private/tmp/parcel-acceptance-bnd8voom/acceptance.env exec -T app python /opt/parcel/scripts/verify_checks.py
python3 scripts/test_prepare.py
node scripts/verify_browser.mjs --credentials /private/tmp/parcel-acceptance-bnd8voom/credentials.json --uploads /private/tmp/parcel-acceptance-bnd8voom/uploads --output /private/tmp/parcel-acceptance-bnd8voom/browser-final --playwright /private/tmp/parcel-acceptance-bnd8voom/browser-tools/node_modules/playwright-core/index.mjs --chrome '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
docker compose -p parcel-acceptance --env-file /private/tmp/parcel-acceptance-bnd8voom/acceptance.env restart app
docker compose -p parcel-acceptance --env-file /private/tmp/parcel-acceptance-bnd8voom/acceptance.env exec -T app python /opt/parcel/scripts/backup.py
docker compose -p parcel-acceptance --env-file /private/tmp/parcel-acceptance-bnd8voom/acceptance.env stop app
docker compose -p parcel-acceptance --env-file /private/tmp/parcel-acceptance-bnd8voom/restored.env run --rm --no-deps --entrypoint python app /opt/parcel/scripts/restore.py /backups/parcel-20261106T113037Z-54bd2684.tar.gz
docker compose -p parcel-acceptance --env-file /private/tmp/parcel-acceptance-bnd8voom/restored.env up -d --wait
docker compose -p parcel-acceptance --env-file /private/tmp/parcel-acceptance-bnd8voom/restored.env down
```

`verify_checks.py` 对应 `manage.py check`、`makemigrations --check --dry-run`、`test records`、`scripts/test_backup.py`、`scripts/verify_integration.py` 和 `pip check`；内部临时目录避免写入现场挂载。amd64 检查通过 `docker run --rm -i --platform linux/amd64 --network none --read-only --tmpfs /tmp:size=128m,mode=1777 --entrypoint python parcel-records:verified-amd64 -` 执行临时 Python 验收程序：先运行相同检查，再在临时数据目录启动真实 entrypoint 与 Gunicorn，探测健康、登录和 CSS，最后停止子进程。未使用开发服务器。

最终镜像 ID：

- `parcel-records:verified-arm64`：`sha256:efc1cd7088f6a069baad271fa1d2cd2c0d050c7d4b0b2169e140ee604b8cbed9`
- `parcel-records:verified-amd64`：`sha256:3b971085974fb2495fd4928b99a0bb743d4d28b5b1e60c05fccd37bf3f18b6f1`

对应 [ARM64 构建](validation/2026-11-06/build-arm64-verified.log)、[amd64 构建](validation/2026-11-06/build-amd64-verified.log)、[ARM64 工程检查](validation/2026-11-06/checks-arm64.log)、[amd64 工程与 Gunicorn 检查](validation/2026-11-06/checks-amd64.log)。检查日志中的预期 403／404／409／413 是拒绝场景测试，以末尾测试汇总和进程退出码判定，不把预期拒绝当作服务故障。

已观察的浏览器行为：三角色登录、创建管理员／普通用户、强制改密、全部／搜索列表、自己编辑、跨用户 403、三种图片上传及鉴权读取、双窗口 409、无效图片／第六张拒绝、管理员重置后另一个浏览器会话失效、无 JavaScript 的上传／编辑／取消删除／确认删除／恢复／退出。浏览器上传后另核对了 EXIF 旋转的尺寸、透明区域白底合成、JPEG 输出和 EXIF 剥离。

[浏览器结果](validation/2026-11-06/browser-results.json)；恢复后的 [抽查结果](validation/2026-11-06/restore-browser.log) 和 [截图／CSV／照片访问边界检查](validation/2026-11-06/capture-evidence.log)。已逐张检查最终 [桌面列表](validation/2026-11-06/desktop-list.png)、[375px 列表](validation/2026-11-06/mobile-list-375.png)、[375px 表单](validation/2026-11-06/mobile-form-375.png) 和 [390px 用户页](validation/2026-11-06/mobile-users-390.png)。用户页宽表可在容器内横向滚动，页面本身没有横向溢出。截图中的长单位名和账号为合成测试数据。

## 持久化与恢复比对

容器重建后比对业务表、照片、密钥及会话一致。完成最终浏览器回归后，再执行容器重启与照片目录迁移：停服复制完整照片目录，切换 PHOTO_DIR，重启后原照片链接和会话仍有效。在线备份时应用健康，归档含 32 个清单文件：数据库、密钥、15 张照片对应的 30 个原图／缩略图文件。

| 比对项 | 备份来源 | 恢复到新空目录后 |
| --- | --- | --- |
| 用户／记录／照片／审计行数 | 9／11／15／47 | 相同，四张业务表的内容摘要一致 |
| 照片文件 | 30 个引用文件 | 30 个逐一 SHA-256 一致 |
| 稳定密钥 | 文件方式 | 一致 |
| Session | 8 | 0（重新登录前），旧会话不能继续使用 |
| 数据库检查 | 完整备份快照 | integrity_check=ok，外键违规 0 |

恢复后重新登录开发者与普通用户，记录、原图和缩略图可访问，普通用户自己的编辑页可访问、用户管理被拒绝。未启动服务前向非空目录再次恢复被明确拒绝，后续比对仍一致。证据：[比对结果](validation/2026-11-06/operations-results.json)、[恢复输出](validation/2026-11-06/restore.log)、[非空目标拒绝](validation/2026-11-06/restore-nonempty.log)、[验收服务关闭记录](validation/2026-11-06/cleanup.log)。原始目录没有被覆盖或物理清理。

## 修改文件

- 启动与构建：`.env.example`、`.dockerignore`、`.gitignore`、`Dockerfile`、`scripts/build_sqlite.py`。
- 备份与验收：`scripts/backup.py`、`scripts/restore.py`、`scripts/test_backup.py`、`scripts/test_prepare.py`、`scripts/verify_checks.py`、`scripts/verify_browser.mjs`。
- 后端与回归：`app/parcel_project/settings.py`、`app/parcel_project/uploads.py`、`app/records/views.py`、`app/records/tests/test_views.py`。
- 页面：`app/static/records/app.css`，`app/templates/accounts/form.html`，`app/templates/includes/field.html`、`form_errors.html`，`app/templates/records/confirm_delete.html`、`detail.html`、`form.html`、`list.html`。
- 文档与证据：`README.md`、`docs/04-architecture-and-contracts.md`、`docs/05-deployment-and-maintenance.md`、`docs/07-validation.md`、`docs/08-references.md`、`docs/09-revalidation.md`、`docs/validation/`、`SHA256SUMS.json`。

权限服务、模型、迁移、生产 Compose 拓扑未改动。交付清单包含点文件和本次证据；不含临时账号凭据、会话、数据库、照片挂载、真实密钥和 Docker 镜像。

## 未执行与边界

- 未登录未来 Ubuntu 实体主机，未测其真实磁盘权限、LAN、防火墙、主机重启及预期多人负载。Mac 的 amd64 模拟结果已单独标明，不能替代目标机验收。
- 无 iPhone／Android 真机相机、相册、横竖切换、原生键盘、读屏和网络中断验收。CSS `zoom:2` 只代表该缩放方式，不等于浏览器原生 200% 缩放。
- 未做性能容量、p95、长期内存、磁盘满、断电和宿主机故障注入，不承诺用户数或响应时间。
- 未演练不兼容数据库迁移的跨版本回滚；无新增业务迁移。
- 文件系统与 SQLite 仍有崩溃一致性边界；不提供孤儿文件清理或物理删除。
- 管理员仍只能新建普通用户、重置普通用户密码，对记录只可编辑自己的记录；没有修改角色矩阵、owner 规则或默认后台路由。
