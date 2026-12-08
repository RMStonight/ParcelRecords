# 快递记录

供局域网小团队使用的收寄登记系统。采用 Django、SQLite 和本地照片目录，通过 Docker Compose 启动一个应用容器。

本目录是在已有基础实现上继续维护的工程。阅读 `docs/13-registration-and-deployment.md`、`docs/12-list-enhancements.md` 和历史 `docs/07-validation.md` 区分本机容器／浏览器实测与尚未执行的 Ubuntu 目标机、手机真机验收；源码包不包含已构建的 Docker 镜像。

## 已覆盖的业务

- 开发者、管理员、普通用户三级权限；全员可看有效记录，普通用户和管理员只编辑自己创建的记录。
- 管理员创建普通用户、重置普通用户密码；开发者管理管理员、停用账号和处理全部记录。
- 收件／寄件登记（默认收件）、单号后四位（允许相同尾号）、按内容或登记人姓名搜索筛选、每页最多 25 条、整行／整卡进入详情。
- 快递公司固定 12 项下拉，旧公司名称可原样保留。列表显示备注摘要。列表和详情中的照片可原地预览，点“关闭”回到原处。浏览器无法显示弹层时，看图页提供“返回列表”或“返回记录详情”。登记时间自动记录且不变，最新编辑时间仅在详情页查看。
- 运单照片与快递照片分组多选，支持 HEIC/HEIF、AVIF、JPEG、PNG、WebP、BMP、TIFF、静态 GIF。
- 不再填写联系人、电话、单位；密码不作强度判定（非空、确认一致，改密需不同于当前密码）。
- 开发者回收站、恢复、CSV 导出和操作审计。
- 私有图片访问、首次改密、旧会话失效、CSRF、版本冲突保护。
- 单服务容器、持久目录、在线一致备份和空目录恢复脚本。

## 快速启动

安装并启动 Docker 与 Compose v2，然后在当前目录执行：

```bash
python3 scripts/prepare.py
```

编辑新建的 `.env`：把 `APP_ALLOWED_HOSTS` 的示例地址改为服务器实际局域网 IP；需要时修改 `PHOTO_DIR`。再次准备目录，再启动：

```bash
python3 scripts/prepare.py
docker build -t parcel-records-runtime:2026.11-heif1 .
docker compose up -d --wait
docker compose exec app python manage.py bootstrap_developer --username developer --display-name 开发者
```

最后一条命令交互设置密码。浏览器打开 `http://服务器局域网IP:8080`。仅启动已有版本可用 `docker compose up -d`；替换代码后必须按下方更新命令重建容器，否则已运行的 Python 进程、模板缓存和已收集静态资源可能仍为旧版本。业务代码通过只读挂载加载；依赖不变时无需重建或导入镜像。如果使用默认 `localhost` 在服务器自己测试，打开 `http://localhost:8080`。

本机测试可将 `.env` 的 `APP_BIND_IP` 设为 `127.0.0.1`；如果 8080 已占用，修改 `APP_PORT`，例如 `18080`。不要停止不相关服务来腾端口。未来 amd64 Ubuntu 主机可使用相同命令原生构建；从 Apple Silicon 传递镜像时必须显式构建 `linux/amd64`，见部署文档。

固定运行镜像包含 HEIC 解码依赖，首次部署需要构建／导入 `parcel-records-runtime:2026.11-heif1`，不能继续使用旧 `parcel-records:1.0.0`。已有 `.env` 保留，旧 `IMAGE_TAG` 不再使用；新增 `RUNTIME_TAG=2026.11-heif1`（未配置时即此默认值）。

依赖不变的后续更新：先执行备份、停止服务，替换工程代码，保留 `.env` 和所有业务数据目录，然后执行：

```bash
docker compose up -d --force-recreate --no-build --pull never --wait
```

启动自动检查依赖版本、执行已提交迁移和重新收集静态资源。不要用旧代码回滚已迁移数据库；使用升级前备份及配套旧工程。详见部署文档。

首次准备需要随源码提供的隐藏文件 `.env.example`、`.dockerignore` 和 `.gitignore`。复制或打包时不要使用遗漏点文件的 `*` 通配规则。

完整部署、目录权限、图片迁移、备份、恢复和升级步骤见 [部署与维护](docs/05-deployment-and-maintenance.md)。

### 已有 amd64 镜像时的离线首次部署

本机现有 `parcel-records-runtime:2026.11-heif1`（ARM64）和 `parcel-records-runtime:2026.11-heif1-amd64`（amd64）。导出 amd64 镜像与源码分别传递，完整步骤见 [部署文档第 11 节](docs/05-deployment-and-maintenance.md#11-从-mac-转交-amd64-ubuntu)。目标服务器已安装 Docker、Compose v2、Python 3 时：

```bash
docker load -i /实际路径/parcel-runtime-amd64.tar
python3 scripts/prepare.py
# 编辑 .env：RUNTIME_TAG=2026.11-heif1-amd64，填写目标服务器地址、端口及目录。
python3 scripts/prepare.py
docker compose up -d --no-build --pull never --wait
docker compose exec app python manage.py bootstrap_developer --username developer --display-name 开发者
```

日常启动可用 `docker compose up -d`；换代码后的更新使用上面的 `--force-recreate` 命令。源码交付不包含现场 `.env`、数据库、照片和密钥；迁移已有业务请另做一致备份并按文档恢复到空目录，不复制正在运行的 SQLite 文件。

## 文档入口

| 文件 | 用途 |
| --- | --- |
| [AGENTS.md](AGENTS.md) | 开发 agents 开始工作前的统一约束 |
| [需求与权限](docs/01-requirements.md) | 范围、默认假设、权限矩阵、业务规则 |
| [UI 设计](docs/02-ui-design.md) | 页面结构、响应式布局和克制的文案规范 |
| [开发计划](docs/03-development-plan.md) | 阶段、任务分解、协作顺序、交付门槛 |
| [架构与契约](docs/04-architecture-and-contracts.md) | 数据模型、路由、并发、图片和会话机制 |
| [部署与维护](docs/05-deployment-and-maintenance.md) | Docker、配置、目录、备份、恢复、升级 |
| [验收清单](docs/06-acceptance.md) | 权限、数据、图片、页面和运维验收 |
| [登记时间与部署更新](docs/13-registration-and-deployment.md) | 最新时间规则、紧凑手机筛选、双架构镜像整理与部署验证 |
| [列表交互更新](docs/12-list-enhancements.md) | 姓名筛选、公司下拉、列表预览、分页与本次验证 |
| [手机上传修复](docs/11-phone-upload-fix.md) | 最新兼容修复、当前容器更新结果与生效命令 |
| [本次优化验证](docs/10-optimization-validation.md) | 字段、照片格式、迁移、固定镜像更新的实际验证 |
| [历史验证](docs/07-validation.md) | 优化前的本机容器／浏览器验证 |
| [技术依据](docs/08-references.md) | 官方文档和依赖说明 |
| [复验步骤](docs/09-revalidation.md) | 隔离回归、浏览器、恢复及 Ubuntu／手机复验 |
| agents/backend.md | 后端 agent 任务说明 |
| agents/frontend.md | 前端 agent 任务说明 |
| agents/qa.md | 测试／审查 agent 任务说明 |

## 交给开发 agent 的启动指令

```text
请接手当前目录的快递记录系统。

先完整阅读 AGENTS.md、docs/01-requirements.md、docs/02-ui-design.md、
docs/03-development-plan.md 和 docs/07-validation.md，再检查已有源码。
这是已有基础实现的工程，请在现有设计上完成验证、修复与后续任务。

保持 Django + SQLite + 服务端模板、一个镜像和一个常驻容器。
管理员仅新增普通用户并重置普通用户密码；管理员对快递记录与普通用户
权限相同，只能编辑自己创建的记录；跨用户编辑和删除由开发者负责。
所有权限必须在服务端校验，不能依靠隐藏按钮。

UI 以快递列表和新增记录为核心，避免装饰性副标题、KPI 卡片和重复说明，
保留必要字段标签、错误消息与键盘可访问性。

先按验证记录补齐目标机 Docker 构建、启动、持久化、备份恢复和手机验收，
发现问题直接修复并更新测试及文档。完成后报告实际通过的检查、剩余限制、
部署命令和本次变更，不得把计划中的检查写成已通过。
```

## Git 同步

仓库保留源码、迁移、测试、部署脚本、`.env.example` 和文档验证证据。`.gitignore` 排除现场 `.env`、`var/`（数据库、照片、密钥和备份）、虚拟环境、缓存、运行日志、镜像归档和打包产物；根目录 `SHA256SUMS.json` 是交付包生成的校验清单，不随源码版本维护。`docs/validation/` 内归档的日志和截图保留。

若将数据或照片路径改到工程内其他目录，须在写入数据前将该目录加入 `.gitignore`。Git 仅同步工程，业务迁移仍使用备份／恢复流程。

首次同步到一个空远端仓库，在工程根目录执行（替换远端地址）：

```bash
git add .
git diff --cached --stat
git commit -m "Initial import"
git remote add origin <远端仓库地址>
git push -u origin main
```

## 本地开发

优先在与运行环境相同的容器内执行隔离工程检查：

```bash
docker compose exec -T app python /opt/parcel/scripts/verify_checks.py
python3 scripts/test_prepare.py
```

`verify_checks.py` 依次执行系统检查、迁移漂移检查、records 测试、备份测试、真实文件 WAL 集成与依赖检查；所有检查使用临时数据和照片目录，不写入 `/data`、`/photos`。`test_prepare.py` 只需宿主机 Python 和 Compose CLI，不启动额外服务。浏览器自动化的独立运行方式见 [复验步骤](docs/09-revalidation.md)。

需要直接调试 Python 时，也可使用虚拟环境：

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app/manage.py migrate
.venv/bin/python app/manage.py bootstrap_developer --username developer --display-name 开发者
.venv/bin/python app/manage.py collectstatic --noinput
.venv/bin/python app/manage.py runserver 127.0.0.1:8000
```

本地开发默认写入 `var/data` 和 `var/photos`。生产容器自动配置 WAL；如需本地验证同样的 SQLite 行为，应先对本地数据库执行 `PRAGMA journal_mode=WAL`。`runserver` 仅用于开发，不用于 Docker 部署。

## 边界

本版登记的是快递信息，不接入物流轨迹、短信、OCR、打印或自动认领流程。普通用户没有删除整条记录和批量导出权限。后续新增业务先修改需求与验收，不要无意中扩大管理员权限。
