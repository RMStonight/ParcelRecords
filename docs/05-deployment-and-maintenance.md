# 部署与维护

目标：局域网、一个镜像、一个长期运行的容器。以下命令在项目根目录执行，除明确说明外适用于 Linux / macOS，需 Docker Engine 或 Docker Desktop 与 Compose v2。宿主机的 `python3` 只用于准备目录；应用 Python 在镜像内。

## 1. 首次启动

```bash
python3 scripts/prepare.py
```

脚本第一次创建 `.env`，并按 Compose 实际解析出的挂载路径创建三个目录。非 root 用户默认使用当前用户的 UID/GID，避免 Linux 的 bind mount 写权限问题。已有 `.env` 不会被重写。若你提前手动复制了 `.env.example`，请同时检查 `APP_UID`、`APP_GID`。

编辑 `.env`，把示例地址换成服务器的实际局域网 IP。例如：

```dotenv
APP_ALLOWED_HOSTS=localhost,127.0.0.1,192.168.10.20
APP_BIND_IP=0.0.0.0
APP_PORT=8080
DATA_DIR=./var/data
PHOTO_DIR=/srv/parcel/photos
BACKUP_DIR=/srv/parcel/backups
APP_COOKIE_SECURE=false
```

`APP_ALLOWED_HOSTS` 不含 `http://`、端口和路径。相对挂载路径相对于项目目录；照片可指定另一块本地磁盘上的绝对目录。三个目录必须互不嵌套。改完路径后再次运行准备脚本：

```bash
python3 scripts/prepare.py
docker compose config --quiet
docker build -t parcel-records-runtime:2026.11-heif1 .
docker compose up -d --wait
docker compose ps
```

首次启动使用 `--wait`，等迁移完成且健康检查通过后，再执行下面的开发者初始化命令。

如果绝对路径需要系统管理员权限，应由管理员预先创建专用目录并将所有权赋给 `.env` 的 UID/GID，不要对整个磁盘目录执行递归 `chmod 777`。Docker Desktop 需要允许访问所选宿主机路径。SELinux enforcing 的 Linux 可能需要为专用挂载目录配置容器可访问的标签；不要关闭 SELinux 作为常规解决办法。

初始化唯一开发者，交互输入密码，不会在命令行参数中暴露密码：

```bash
docker compose exec app python manage.py bootstrap_developer --username developer --display-name 开发者
```

访问 `http://192.168.10.20:8080`。开发者创建管理员；管理员再创建普通用户。没有公共注册入口，也没有代码写死的账号密码。重复运行初始化命令不会覆盖已有开发者。

## 2. 后续启动和开机恢复

本节用于启动已部署版本。若刚替换代码，请使用第 7 节的 `--force-recreate` 更新命令：Compose 不会通过业务代码内容变化判断是否需要重启。

```bash
docker compose up -d
docker compose logs --tail=100 app
```

`restart: unless-stopped` 会在 Docker 服务恢复后重启原来正在运行的容器。Linux 主机还需让 Docker daemon 随系统启动；Docker Desktop 则需相应的登录启动设置。主动执行 `docker compose stop` 后，Docker 重启不会违背用户意图自动恢复该容器。

本项目只声明 `app` 一个 service。Gunicorn 的主进程、worker 和 Compose 的 init 进程都在同一个容器内；“一个容器”不等于必须只存在一个 Linux 进程。

## 3. 配置说明

| 配置 | 默认值 | 修改时注意 |
| --- | --- | --- |
| APP_PORT | 8080 | 局域网访问使用宿主机端口 |
| APP_BIND_IP | 0.0.0.0 | 可收紧到指定局域网网卡地址 |
| APP_ALLOWED_HOSTS | 示例含 192.168.1.10 | 必须替换为自己的主机地址 |
| DATA_DIR | ./var/data | SQLite 必须放本地磁盘，目录整体持久化 |
| PHOTO_DIR | ./var/photos | 标准化照片和缩略图 |
| BACKUP_DIR | ./var/backups | 一致备份包；另行复制到其他设备可防单机磁盘故障 |
| APP_UID / APP_GID | prepare.py 自动填入 | 必须与挂载目录写权限一致 |
| APP_COOKIE_SECURE | false | 只有通过 HTTPS 使用时才打开 |
| APP_CSRF_TRUSTED_ORIGINS | 空 | 同源 LAN 一般无需填；代理场景写完整 origin |
| APP_SECRET_KEY | 空 | 自动生成 `/data/secret_key`，不要随容器重建改变 |
| RUNTIME_TAG | 2026.11-heif1 | 固定运行依赖镜像版本；仅依赖／基础运行时变更时更新 |

`.env` 是 Compose 的配置输入；不能假设所有变量自动进入容器。容器所需变量已经在 `compose.yaml` 的 `environment` 明确列出。用户只改宿主机 `PHOTO_DIR`，容器内固定使用 `/photos`，数据库保存相对路径，因此迁移照片目录不需要批量改数据库。

若 APP_SECRET_KEY 通过环境提供，必须至少 50 个字符，并在恢复时使用相同配置。备份按实际环境优先级识别密钥来源，不会把未使用的旧密钥文件当成当前密钥。新备份包含密钥摘要，恢复时检查匹配；缺少密钥、无效密钥或冲突的环境配置会失败。旧版环境密钥备份没有摘要，仍需操作者确保使用原密钥。默认持久文件方式通常更简单。

## 4. 修改照片目录

1. 停止服务，防止迁移途中出现新写入。
2. 完整复制旧照片目录到新目录，保留所有子目录，包括已软删除但尚未清理的照片。
3. 修改 `.env` 的 `PHOTO_DIR`，运行准备脚本检查权限。
4. `docker compose up -d` 重建容器挂载，抽查历史记录和照片。
5. 确认备份和新目录可用后，再按自己的保留策略处理旧目录。

不要只修改路径然后把“旧照片看不见”当作数据丢失；这往往只是容器挂到了一个空目录。

## 5. 在线一致备份

```bash
docker compose exec -T app python /opt/parcel/scripts/backup.py
```

脚本输出 `/backups/parcel-时间-随机值.tar.gz`；文件对应宿主机的 `BACKUP_DIR`。备份包含数据库、数据库引用的照片与缩略图、持久化密钥（若使用文件方式）和 SHA-256 清单。

一致性来自两个条件：先通过 SQLite backup API 得到完整数据库快照；再按这份快照复制被引用的不可变照片。本版本照片使用新文件名、从不覆盖旧文件、只软删除，因此备份过程中发生新上传或软删除，不会破坏已有引用。备份也包含已删除记录和照片的文件。

**后续新增物理清理功能时必须一起重做备份协调机制。** 若维护者手工删除照片，备份会报告缺失并失败，不会生成一个看似成功的不完整包。

不要在服务运行时只 `cp db.sqlite3`：WAL 中可能还有已提交事务。也不要将数据库和整个照片目录分别复制后就假定它们必然对应同一时刻。

建议按业务损失容忍度确定频率，例如每天一次并保留 7～30 份；这是运维建议，当前交付没有替用户配置计划任务或自动删除旧备份。备份包含账号哈希和业务照片，应只给负责维护的人访问。

## 6. 恢复演练与灾难恢复

恢复脚本只写入空目录，避免误覆盖现有数据。先保留旧目录和旧 `.env`，再使用新目录恢复：

```bash
docker compose stop app
```

修改 `.env`：

```dotenv
DATA_DIR=./var/restored-data
PHOTO_DIR=./var/restored-photos
```

确认 BACKUP_DIR 仍指向备份所在目录：

```bash
python3 scripts/prepare.py
docker compose run --rm --no-deps --entrypoint python app /opt/parcel/scripts/restore.py /backups/实际备份文件名.tar.gz
docker compose up -d
```

临时维护容器使用同一个应用镜像，并在运行服务已停止时执行；平时仍只运行一个服务容器。覆盖 entrypoint 是必要的，防止启动迁移先在空目录创建数据库。

恢复检查清单包括：归档路径安全、文件大小和 SHA-256、稳定密钥来源及匹配、SQLite `integrity_check` 和 `foreign_key_check`、所有照片引用存在。恢复会清空旧 Session，让用户重新登录。数据库最后才安装到目标目录，避免半份数据被应用误用。

恢复后用开发者和一个普通账号登录，抽查记录、原尺寸图片、缩略图和编辑权限。使用配套旧工程和运行镜像恢复旧备份；跨版本升级需先检查迁移兼容性。

## 7. 升级和回滚

运行镜像 `parcel-records-runtime:2026.11-heif1` 只包含 Python、Django、Gunicorn、SQLite 和图片解码依赖。`app/`、`scripts/`、`requirements.txt` 从工程只读挂载。业务代码、模板、CSS、JS、迁移及维护脚本的更新无需构建／导入镜像。

本次从旧版本升级新增了 pillow-heif，因此需先构建一次此镜像，或导入对应架构的离线镜像。旧 `IMAGE_TAG` 不再生效；已有 `.env` 不要覆盖，添加 `RUNTIME_TAG=2026.11-heif1` 即可（缺省值相同）。

**后续依赖不变的更新：**

```bash
docker compose exec -T app python /opt/parcel/scripts/backup.py
docker compose stop app
# 保留旧工程与备份，替换为完整新工程；保留现场 .env 和全部数据目录。
docker compose up -d --force-recreate --no-build --pull never --wait
docker compose exec -T app python /opt/parcel/scripts/verify_checks.py
```

替换范围包含点文件、app、scripts、docs、compose.yaml 和依赖清单；不可把默认 var/data、var/photos、var/backups 当作源码删除。如果工程整体换到新路径，在 `.env` 使用原业务目录的绝对路径；不能让新的相对路径生成一套空数据库。推荐数据目录长期放在工程外。

`--force-recreate` 重新建立绑定，保证整体替换目录（inode 改变）后使用新代码；仅 `restart` 不能保证重新绑定目录。Compose 无 build 配置，设置 `pull_policy: never`，普通更新不会构建或拉取镜像。启动先核对锁定依赖与实际安装版本，不匹配时在访问数据目录前退出；匹配后执行已提交迁移和 `collectstatic --clear`，静态资源输出到 `/tmp/parcel-static`，不会写入只读源码。模板中的 CSS／JS 地址带内容版本，内容更新后浏览器会请求新地址；代码更新仍须重建容器以重启进程。

**依赖或基础运行时变化：** 使用新 `RUNTIME_TAG`，按新的 Dockerfile 构建／导入镜像，再执行同样的升级步骤。启动时不安装依赖；更新依赖版本同样需要新镜像，不能仅以“包已存在”为依据沿用旧版本。

迁移 0002 将旧完整单号保存在 `legacy_tracking_no` 后提取尾号，旧联系人字段保留但退出界面，旧照片归类为快递照片；历史单号不足四位时保留原值，之后编辑须补正为四位。该迁移不提供自动逆迁移：新版本允许同尾号，旧唯一约束可能无法恢复。回滚须使用升级前的一致备份、配套旧工程及旧镜像恢复到新空目录，再切换挂载。保留镜像标签、工程版本、备份文件名和迁移版本，不能只把镜像换回旧版本。

## 8. 开发者忘记密码

拥有服务器维护权限的人可以交互重设开发者密码：

```bash
docker compose exec app python manage.py changepassword developer
```

将用户名换成实际开发者账号。此为主机维护途径，不是给普通管理员的网页功能；不要通过允许管理员重置开发者密码来解决。

## 9. 常见问题

| 现象 | 优先检查 |
| --- | --- |
| 400 Bad Request | APP_ALLOWED_HOSTS 是否包括访问时的 IP／域名 |
| CSRF 验证失败 | 使用地址是否一致、浏览器 Cookie、代理后的 Origin 和 HTTPS 配置 |
| 容器启动退出 | 工程与三个数据目录是否存在、依赖版本是否匹配、UID/GID 是否可写、迁移日志 |
| 照片上传失败 | 格式、5 MiB／张、5 张／记录、2000 万像素限制 |
| 重建容器后像新系统 | DATA_DIR 是否改成了新空目录，是否漏挂载 |
| 图片能看到但不能编辑 | 是否为自己的记录；管理员没有跨用户编辑权 |
| 修改后出现 409 | 有人先更新了记录，重新打开详情并比较再提交 |
| 数据库锁等待明显 | 先查长事务和磁盘，不要只增加 worker |
| unhealthy | 数据库迁移是否完成、数据及照片目录是否可写 |

## 10. 构建和环境边界

第一次构建需要获取 Python 基础镜像、已锁定的 PyPI 包、Debian 构建工具和校验和锁定的官方 SQLite 源码。构建工具只在中间阶段使用，不进入最终镜像；运行时无互联网依赖。若部署主机离线，应预先构建其架构的镜像后 `docker save` / `docker load`，把源码包和镜像包分开传递。源码目录不包含镜像 tar。

目标镜像验收时记录 SQLite 运行库版本：

```bash
docker compose exec app python -c "import sqlite3; print(sqlite3.sqlite_version)"
```

应使用已修复上游 WAL-reset 问题的 SQLite（例如 3.51.3 或更新版本，或发行版已确认回移补丁的构建）。参考 [SQLite 官方 WAL 文档第 11 节](https://www.sqlite.org/wal.html)。此次发现基础镜像实际加载 3.46.1，且其 Debian 补丁清单未包含该修复，因此 Dockerfile 固定编译 SQLite 3.54.1。不能仅根据 Python 版本或系统包版本推断 Python 实际加载的 SQLite；升级基础镜像或源码版本后需重新检查。

当前验证范围见 `13-registration-and-deployment.md`，优化前记录见 `07-validation.md`，原交付记录保留在 `validation/2026-11-06-baseline.md`。本机跨架构模拟不等于 Ubuntu 主机实测；375px Chrome 视口和合成图片上传也不等于真实手机相机／相册验收。

## 11. 从 Mac 转交 amd64 Ubuntu

本机保留两个固定运行镜像，代码不在镜像中：

| 用途 | 完整镜像名 | 架构 |
| --- | --- | --- |
| 当前 Apple Silicon Mac | `parcel-records-runtime:2026.11-heif1` | linux/arm64 |
| amd64 服务器 | `parcel-records-runtime:2026.11-heif1-amd64` | linux/amd64 |

已经有上述 amd64 镜像时，直接导出，无需再次构建：

```bash
docker image inspect parcel-records-runtime:2026.11-heif1-amd64 --format '{{.Os}}/{{.Architecture}}'
docker save -o /tmp/parcel-runtime-amd64.tar parcel-records-runtime:2026.11-heif1-amd64
```

仅依赖或基础运行时变化、确实需要重新构建时才运行以下命令。使用独立 amd64 标签，避免覆盖当前 ARM64 标签：

```bash
docker buildx build --platform linux/amd64 --load -t parcel-records-runtime:2026.11-heif1-amd64 .
```

目标服务器需要 Docker Engine、Compose v2 和宿主机 Python 3（只用于目录准备），不需要另装应用 Python 依赖。将镜像 tar 与完整源码分别传入服务器。源码须保留点文件 `.env.example`、`.dockerignore`、`.gitignore` 和迁移文件，排除本机 `.env`、var、数据库、现场照片、密钥、缓存。

在解压后的工程根目录执行：

```bash
docker load -i /实际路径/parcel-runtime-amd64.tar
python3 scripts/prepare.py
```

编辑自动生成的 `.env`，至少确认：

```dotenv
RUNTIME_TAG=2026.11-heif1-amd64
APP_ALLOWED_HOSTS=localhost,127.0.0.1,服务器实际局域网IP
APP_BIND_IP=0.0.0.0
APP_PORT=8080
DATA_DIR=./var/data
PHOTO_DIR=./var/photos
BACKUP_DIR=./var/backups
```

`APP_UID`／`APP_GID` 保留准备脚本按目标机生成的值；自选目录需保证该 UID/GID 可写。然后：

```bash
python3 scripts/prepare.py
docker compose config --quiet
docker compose up -d --no-build --pull never --wait
docker compose exec app python manage.py bootstrap_developer --username developer --display-name 开发者
```

最后一条只用于全新空库，交互设置密码。已恢复的数据库有开发者时不重复创建。准备完成后，`docker compose up -d` 足以启动现有版本；首次推荐 `--wait`，确保迁移和健康检查完成。

如果以后替换源码，先备份并停止服务，保留现场 `.env` 和数据目录，再运行 `docker compose up -d --force-recreate --no-build --pull never --wait`，使新进程、挂载和静态资源生效。仅修改业务代码无需重建／导入镜像。

**如果要把现有账号、记录、照片一起迁移：** 原环境执行第 5 节的一致备份，把备份独立传递，按第 6 节恢复到目标机的新空目录，再启动。不要把运行中的 `db.sqlite3` 当普通源码复制；使用环境密钥时，必须单独保全并在目标环境配置相同密钥。源码包本身不携带业务数据。

目标 Ubuntu 仍需按 [复验步骤](09-revalidation.md) 检查持久化、备份恢复和局域网手机访问。本机 amd64 模拟测试不等于 Ubuntu 实体机或手机真机验收。Docker 对镜像与标签的导出／导入行为见 [save](https://docs.docker.com/reference/cli/docker/image/save/) 和 [load](https://docs.docker.com/reference/cli/docker/image/load/)，容器重建规则见 [compose up](https://docs.docker.com/reference/cli/docker/compose/up/)。

## 12. 镜像整理

2026-11-07 已按用户要求，仅保留本项目当前 ARM64 和 amd64 两个运行镜像；删除了 6 个旧标签镜像与 3 个已确认项目入口相同、且无容器引用的旧无标签镜像。其他项目镜像、容器、数据卷及构建缓存未做全局清理。未来只在依赖变化时构建新的运行镜像，不为每次业务代码变更新建镜像标签。

检查命令：

```bash
docker image ls --filter reference='parcel-records*'
```

不要使用全局 `docker system prune -a` 来代替项目范围检查。详细移除清单及保留镜像 ID 见本次验证报告。
