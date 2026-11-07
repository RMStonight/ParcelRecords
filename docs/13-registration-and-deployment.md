# 登记时间、手机列表与双架构部署更新

日期：2026-11-07（Asia/Shanghai）。本次规则取代上一份列表报告中的“展开内容”及登录用户名展示；以前报告作为对应版本的验证历史保留。

## 完成的修改

- 手机端（≤700px）开始／结束日期输入改为 36px 高、4px 8px 内边距；字体保留 16px，使用原生日期选择器，并调整 WebKit 日期字段内部留白。
- 新增、编辑表单移除收寄时间。服务端自动记录 `created_at`，创建后不变；列表、详情、日期筛选、排序、CSV 全部改为登记时间。每页仍最多 25 条，按登记时间和 UUID 倒序。
- 新增可空 `edited_at`：每次成功保存编辑（包括增减照片）在同一事务中更新它；无编辑时为空。失败、越权、过期版本、删除或恢复不会改它。只在详情页显示“最新编辑时间”。原 `updated_at` 继续承担内部变更时间，不展示到业务记录界面。
- 列表取消展开／收起按钮，仅显示两行备注摘要、照片预览、登记人姓名和登记时间。完整备注、最新编辑时间在独立详情页查看。整行／整卡与照片入口保持可用。
- 记录相关页面及导出不显示登录用户名；空显示名用“未命名用户”，不回退用户名。记录筛选使用登记人姓名。原用户菜单及登录功能保留；管理员仍仅管理普通用户，权限没有扩大。

迁移 `0003_registration_time_and_edit_history` 增加编辑时间、调整登记时间索引；按历史 `parcel.update` 审计的最近时间回填 `edited_at`，不使用可能指向删除／恢复的 `updated_at` 猜测。无编辑审计时保持为空。保留既有登记时间、历史 `occurred_at` 和全部旧记录；`occurred_at` 退出表单和服务写入白名单，旧值不删除。

截图：[手机列表](validation/2026-11-07-registration/list-375.png)、[不再填写时间的表单](validation/2026-11-07-registration/form-375.png)、[编辑后的详情](validation/2026-11-07-registration/edited-detail-375.png)、[桌面列表](validation/2026-11-07-registration/list-1440.png)。截图仅含隔离测试账号和合成图片。

## 实际验证

| 检查 | 结果与证据 |
| --- | --- |
| 改动前 | 原 68 项 Django 回归与完整工程检查通过；[基线](validation/2026-11-07-registration/baseline.log) |
| ARM64 完整检查 | Django check、迁移漂移检查、74 项 Django 测试、旧库迁移、1 项运行依赖检查、10 项备份测试、WAL 并发及照片恢复、pip check 全部通过；[日志](validation/2026-11-07-registration/checks-arm64.log) |
| amd64 完整检查 | 使用既有 amd64 镜像，在本机模拟环境运行相同完整检查通过；[日志](validation/2026-11-07-registration/checks-amd64.log) |
| 新增 6 项时间／展示回归 | 验证创建时间不可改、连续编辑更新时间、过期与越权不改时间、客户端伪造时间无效、照片编辑算编辑、删除恢复不算编辑、旧收寄时间与登记时间相反时排序／上海整日筛选／导出仍正确、用户名不泄露与用户菜单权限 |
| 真实旧库迁移 | 从迁移 0001 的数据库升级至当前；原尾号、历史字段、登记／旧收寄／内部时间、owner、版本、软删除与照片引用均保留；两条历史编辑取较晚值，之后的恢复审计不干扰，无编辑审计不填时间 |
| 浏览器 | Chrome 156.0.8078.80 的 8 组流程全部通过，JS 错误为空；[结果](validation/2026-11-07-registration/browser-results.json)、[日志](validation/2026-11-07-registration/browser.log) |
| 手机布局 | 375／390／700px 实测日期框 36px、内边距 4px 8px；1440／701／700／390／375px 无整页横向溢出；查看了手机列表、表单、编辑详情截图 |
| 核心交互 | 浏览器确认表单无时间字段、列表无展开与用户名、编辑前后登记时间一致且详情出现最新编辑时间；照片预览、私有访问、409、无 JS 流程继续通过 |
| 部署准备脚本 | `python3 scripts/test_prepare.py`，3 项全部通过；[日志](validation/2026-11-07-registration/prepare.log) |

本次独立自动化用例共 88 项（74 Django + 10 备份 + 1 运行依赖 + 3 准备脚本），架构重复运行不重复计数；迁移、WAL／恢复与浏览器流程另计。日志中的 400／403／404／409／413 为预期拒绝断言。

## 双架构镜像整理

本机 Docker 架构为 aarch64（ARM64）。现只保留以下两个本项目镜像，均沿用原镜像，无新构建：

| 镜像 | 架构 | 镜像 ID |
| --- | --- | --- |
| `parcel-records-runtime:2026.11-heif1` | linux/arm64 | `sha256:f7ca42796ff92e5981216c8d3aa04128347deee2e045fccd496819ed2f71528f` |
| `parcel-records-runtime:2026.11-heif1-amd64` | linux/amd64 | `sha256:6d5b2b82b1ee86a4f2868734bce163c9676301ee725678bad6d1af47ef1d7584` |

检查所有旧项目镜像的入口均为 `/opt/parcel/scripts/entrypoint.py`、工作目录为 `/opt/parcel/app`，确认无容器引用后，按明确名称／ID 使用 `docker image rm --no-prune` 移除 9 个旧镜像：

- `parcel-records:acceptance-amd64`、`verified-amd64`、`1.0.0`、`verified-arm64`、`ui-check`、`acceptance-20261106`。
- 已核实属于本项目的 3 个无标签镜像：`3545a69c9050…`、`a1fe112ad64d…`、`8e1e1975ad0c…`。

[移除日志](validation/2026-11-07-registration/image-cleanup.log)。没有全局 prune，没有删除其他项目镜像、容器、数据卷或构建缓存。检查后的唯一其他无标签条目为 nginx，不属于本项目，未处理。

## amd64 服务器部署回答

导入 amd64 镜像、复制完整源码并配置 `.env` 后，**准备工作齐全就可以 `docker compose up -d` 启动**。首次还需创建可写的挂载目录和唯一开发者账号；目标机要有 Docker、Compose v2、宿主机 Python 3。无需在目标机重建镜像、安装应用依赖或执行前端构建。

本机导出已存在的 amd64 镜像：

```bash
docker save -o /tmp/parcel-runtime-amd64.tar parcel-records-runtime:2026.11-heif1-amd64
```

服务器解压源码后，在工程根目录执行：

```bash
docker load -i /实际路径/parcel-runtime-amd64.tar
python3 scripts/prepare.py
# 编辑 .env：设置 RUNTIME_TAG=2026.11-heif1-amd64、实际服务器地址、端口和数据目录。
python3 scripts/prepare.py
docker compose up -d --no-build --pull never --wait
docker compose exec app python manage.py bootstrap_developer --username developer --display-name 开发者
```

最后一条仅用于全新空库，交互设置密码。已有业务要迁移时，另做一致备份并按 [维护文档](05-deployment-and-maintenance.md#6-恢复演练与灾难恢复)恢复到新空目录；已有开发者不要再次初始化。源码必须包含 `.env.example` 等点文件，不能把本机 `.env`、现场数据库、照片和密钥混入源码包。完整步骤、UID/GID、局域网地址配置见 [第 11 节](05-deployment-and-maintenance.md#11-从-mac-转交-amd64-ubuntu)。

以后替换代码使用 `docker compose up -d --force-recreate --no-build --pull never --wait`。本次需要应用已提交的数据库迁移 0003，但依赖不变，因此仍不用重建／重新导入镜像。

## 主要修改文件与命令

- 模型／业务：`app/records/models.py`、`services.py`、`forms.py`、`views.py`、新增迁移 `0003_registration_time_and_edit_history.py`。
- 页面：`app/templates/records/list.html`、`detail.html`、`app/static/records/app.css`。沿用现有照片预览及静态内容版本机制。
- 回归：新增 `app/records/tests/test_registration_time.py`，调整已有视图／列表／上传测试的当前需求样本；`scripts/test_migration.py`、`verify_browser.mjs`。
- 部署／文档：`.env.example`、README、需求／UI／契约／维护／验收／复验说明、本报告、证据与 SHA256SUMS。

```bash
docker run --rm --network none --read-only --tmpfs /tmp:size=256m,mode=1777 --entrypoint python -v "$PWD:/workspace:ro" -w /workspace parcel-records-runtime:2026.11-heif1 scripts/verify_checks.py
docker run --rm --platform linux/amd64 --network none --read-only --tmpfs /tmp:size=256m,mode=1777 --entrypoint python -v "$PWD:/workspace:ro" -w /workspace parcel-records-runtime:2026.11-heif1-amd64 scripts/verify_checks.py
python3 scripts/test_prepare.py
node --check scripts/verify_browser.mjs
```

工程检查脚本依次执行 `python app/manage.py check`、`makemigrations --check --dry-run`、`test records`、旧库迁移／运行依赖／备份测试、`python scripts/verify_integration.py` 与 `pip check`，全部使用临时目录。

浏览器使用 `parcel-time-qa` 独立 Compose 项目、`127.0.0.1:18183`、`/tmp/parcel-time-qa-vay4qwij` 下的数据和照片；随机测试凭据只在临时文件中：

```bash
docker compose -p parcel-time-qa --env-file /tmp/parcel-time-qa-vay4qwij/acceptance.env up -d --force-recreate --no-build --pull never --wait
node scripts/verify_browser.mjs --credentials /tmp/parcel-time-qa-vay4qwij/credentials.json --uploads /tmp/parcel-time-qa-vay4qwij/uploads --output /tmp/parcel-time-qa-vay4qwij/evidence/browser --playwright /tmp/parcel-acceptance-bnd8voom/browser-tools/node_modules/playwright-core/index.mjs --chrome '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
```

## 当前环境与交付

已为当前服务创建一致备份 `var/backups/parcel-20261107T044108Z-0ef0523d.tar.gz`，随后短暂停服，核对原记录时间／归属／版本及照片引用，再用原镜像重建容器。迁移 0003 已应用，当前容器于 2026-11-07 12:41（Asia/Shanghai）恢复健康；未向现场数据库写入合成测试记录。

只读核对确认：历史登记／旧收寄／内部变更时间、owner、版本、删除标记及照片引用与停服时一致；SQLite 完整性和外键检查通过。健康页及登录页为 200，实际 CSS／JS 内容与版本匹配，表单／服务不再接受手填收寄时间。证据：[部署日志](validation/2026-11-07-registration/deploy.log)、[检查结果](validation/2026-11-07-registration/deployment-check.json)、[历史元数据对比](validation/2026-11-07-registration/live-check.log)。

已关闭专用 `parcel-time-qa` 验收容器和网络；[清理日志](validation/2026-11-07-registration/cleanup.log)。当前业务容器和其他项目服务保持运行。

已按校验清单生成源码包 `ParcelRecords-2026-11-07-registration.tar.gz`，包内顶层目录为 `ParcelRecords/`，包含全部源码、迁移、点文件示例、脚本、文档及校验清单；排除现场 `.env`、var、数据库、照片、密钥、缓存和 Docker 镜像 tar。归档逐项核对文件名与 SHA-256；压缩包外另附 `.sha256`。这份包用于源码交付，不替代业务备份。

## 未执行与边界

- 未连接 Ubuntu 实体机或真实 iPhone／Android；amd64 为本机模拟，浏览器为桌面 Chrome。WebKit 日期样式已提供，Safari 真机外观仍待确认。
- 缩放测试是 CSS zoom:2，不是浏览器原生缩放；无读屏、压力／容量、断电、宿主机重启测试。
- 本次未执行镜像 tar 导出／跨机导入；提供的是现有镜像及准确命令，不把文档步骤计为已验证操作。
- 图片限制、权限、私有存储、事务和文件系统崩溃一致性边界均保留。

技术依据：[Docker save](https://docs.docker.com/reference/cli/docker/image/save/)、[load](https://docs.docker.com/reference/cli/docker/image/load/)、[Compose up](https://docs.docker.com/reference/cli/docker/compose/up/)、[按指定镜像删除](https://docs.docker.com/reference/cli/docker/image/rm/)。本次通过结论以实际日志和截图为准。
