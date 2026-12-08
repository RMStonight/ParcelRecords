# 本机与 Ubuntu 复验步骤

本文件给出复验步骤。实际结果见[照片预览返回验证](validation/2026-12-08-photo-preview/README.md)、[登记时间更新验证](13-registration-and-deployment.md)与历史验证报告。测试数据库、照片和账号必须与现场挂载隔离。

## 1. 工程回归

运行容器使用与业务一致的 Python、Pillow 和 SQLite。以下脚本自动使用 `/tmp` 中的新目录，不改动现场挂载：

```bash
docker compose exec -T app python /opt/parcel/scripts/verify_checks.py
python3 scripts/test_prepare.py
```

第一条包含 AGENTS.md 要求的五项检查、旧数据迁移回归、启动依赖拒绝检查及 `pip check`。第二条在宿主机临时工程副本中检查首次 `.env` 创建、重复执行不覆盖配置、自定义照片路径和嵌套路径拒绝。不要把宿主机缺少 Docker CLI 时产生的 skip 记为通过。

## 2. 隔离容器与浏览器

创建专用临时目录和单独的 Compose env 文件，设置绝对的 DATA_DIR、PHOTO_DIR、BACKUP_DIR；不得使用正式路径。设置 APP_BIND_IP=127.0.0.1、一个未占用端口、APP_ALLOWED_HOSTS=localhost,127.0.0.1 和本机 UID/GID。三个数据挂载目录须存在且可写；先构建或导入固定运行镜像 `parcel-records-runtime:2026.11-heif1`。

```bash
docker compose -p parcel-acceptance --env-file /绝对路径/acceptance.env config --quiet
docker compose -p parcel-acceptance --env-file /绝对路径/acceptance.env up -d --force-recreate --no-build --pull never --wait
docker compose -p parcel-acceptance --env-file /绝对路径/acceptance.env exec app python manage.py bootstrap_developer --username qa_developer --display-name 验收开发者
```

在最后的交互命令中设置一次性随机测试密码，不要放到命令参数、工程文件、报告或截图中。浏览器自动化只接受 loopback 地址和 `qa_` 开头的开发者账号。它会新建使用单字符测试密码的合成 admin/user、记录和照片，因此仅在上面的隔离环境运行。

在工程外安装可选 QA 驱动；应用镜像和生产依赖不需要 Node：

```bash
npm install --prefix /tmp/parcel-browser-tools playwright-core@1.65.0 --no-audit --no-fund
```

用本地权限为 600 的临时 JSON 文件保存以下结构；实际密码由操作者填写，不提交该文件：

```json
{"base_url":"http://127.0.0.1:18080","developer":{"username":"qa_developer","password":"填写本次随机测试密码"}}
```

用 Pillow 创建合成文件，放入独立上传样本目录：`orientation.jpg` 为含 Orientation=6 的横向 JPEG；`transparent.png` 为透明 PNG；`sample.webp` 为静态 WebP；`sample.heic`、`sample.avif`、`sample.tiff` 为对应格式静态图片；`fake.jpg` 为非图片文本。不要使用业务照片。

```bash
node scripts/verify_browser.mjs \
  --credentials /绝对路径/credentials.json \
  --uploads /绝对路径/uploads \
  --output /绝对路径/browser-evidence \
  --playwright /tmp/parcel-browser-tools/node_modules/playwright-core/index.mjs \
  --chrome '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
```

Ubuntu 将 `--chrome` 改为实际安装的 Chrome/Chromium 可执行文件。脚本使用独立浏览器上下文，不读取个人浏览器配置。它会更新临时凭据文件以便后续恢复抽查；此文件和浏览器会话文件均不得进入交付包。

验收包含公司下拉、姓名筛选、自动登记时间、详情编辑时间、列表摘要、紧凑日期框、照片预览切换／焦点返回、内容版本静态资源、三角色登录与强制改密、管理员窄权限、普通用户跨归属拒绝、图片上传、筛选、双窗口 409、无效图片／第六张上传、密码重置后旧会话失效、无 JavaScript 核心流程以及桌面／375／390／700／701px 截图。缩放测试使用 CSS `zoom:2`，不能冒充原生浏览器 200% 缩放。只有退出码 0 且 `browser-results.json` 中 `completed=true` 才算整套通过。

## 3. 持久化、照片迁移与恢复

在隔离环境建立带照片记录后，记录业务表内容、各引用图片 SHA-256、密钥摘要和 Session 数量。摘要留在临时目录，报告只记录比对是否一致，不保存密钥或会话内容。

1. `docker compose ... restart app`，等健康后检查记录、完整图、缩略图和原登录会话。
2. `docker compose ... up -d --force-recreate --wait`，重复上述检查；核对业务表、文件和密钥未改变。
3. 停止该隔离服务，完整复制照片目录（含软删除对象）到新的独立目录，修改其 env 文件的 PHOTO_DIR，再 `up -d --wait`。抽查原照片链接。
4. 在线执行 `docker compose ... exec -T app python /opt/parcel/scripts/backup.py`，记录生成的实际归档文件名。
5. `docker compose ... stop app`。将 DATA_DIR 和 PHOTO_DIR 改为新的空目录，保持 BACKUP_DIR 不变。
6. 按真实归档名执行：

```bash
docker compose -p parcel-acceptance --env-file /绝对路径/restored.env run --rm --no-deps --entrypoint python app /opt/parcel/scripts/restore.py /backups/实际备份文件名.tar.gz
```

7. 保持服务停止，用同一个归档再次向已恢复目录执行恢复，须明确失败，已有业务内容不变。再比对业务表、照片 SHA-256、密钥；在重新登录之前，恢复库 Session 应为 0。
8. 执行 `docker compose -p parcel-acceptance --env-file /绝对路径/restored.env up -d --wait`。旧浏览器会话必须跳转登录。分别重新登录开发者和普通用户，检查照片与编辑权限。
9. 完成后关闭验收容器；保留或移除自己创建的隔离临时目录，不清理现场照片或所谓孤儿文件。

本机模拟的 linux/amd64 容器只证明该架构镜像在模拟环境可运行。目标 Ubuntu 上仍要重新执行本节，并另测主机重启；不能为了测试重启当前有其他业务的 Mac 或 Docker 引擎。

## 4. 真实手机验收（待有设备后执行）

使用目标 Ubuntu 的局域网地址，在隔离测试数据上分别记录设备型号、系统和浏览器版本：

- iPhone Safari、Android Chrome：登录、初次改密、筛选、日期时间与中文键盘。
- Android 与 iOS 微信内各打开一条带照片的记录，点缩略图、切换同组照片并点“关闭”，确认回到同一条详情。再从已筛选的列表预览并关闭，核对列表位置和筛选条件。
- 相册 JPEG／PNG／WebP／HEIC、多选、相机实际拍照；横竖照片显示方向正确。HEIC/HEIF 主照片应转换成功（仍受文件大小与像素上限约束），同时检查 AVIF 和两类多选上传。
- 超 5 MiB、超过 2000 万像素、第六张照片：错误可理解，未写入半条记录；重新选择后可保存。
- 普通用户／管理员查看他人记录及照片，但不能编辑；网络中断后不能误显示保存成功。
- 375～390px、横屏、原生 200% 缩放、键盘焦点与读屏。每项记录通过／失败／未执行；桌面模拟不替代真机结果。
