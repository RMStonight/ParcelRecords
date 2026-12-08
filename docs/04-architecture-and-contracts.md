# 架构、数据与接口约定

版本：1.1；制定日期：2026-11-06。本文中的字段、权限、错误码是 agents 共同遵守的开发契约。已实现情况以 `10-optimization-validation.md`（历史见 `07-validation.md`） 为准。

## 1. 技术选型

| 层次 | 选择 | 本项目中的作用 |
| --- | --- | --- |
| 语言 | Python 3.12 | 一个运行时完成业务、图片处理与维护脚本 |
| Web 框架 | Django 5.2 LTS | ORM、迁移、表单、Session、密码哈希、CSRF、模板转义 |
| 页面 | Django Templates + 本地 CSS + 少量原生 JavaScript | 服务端渲染，无前端构建和双端接口维护成本 |
| Web 服务 | Gunicorn | 单 worker、4 threads，处理同源页面和受保护图片 |
| 静态资源 | WhiteNoise | 只提供工程自带 CSS、JS；不用于用户照片 |
| 数据库 | SQLite | 挂载本机磁盘的数据目录，WAL、20 秒锁等待、短事务 |
| 图片 | Pillow + pillow-heif | 解码、纠正方向、缩放、重新编码、生成缩略图 |
| 部署 | Docker Compose v2 | 一个服务、一个镜像、一个长期运行的容器 |

依赖精确版本在 `requirements.txt`。后续更新先在隔离环境按 `requirements.in` 解析，再跑验收；不要在生产启动时运行浮动版本的 `pip install`。Python 基础镜像使用 `python:3.12-slim` 并固定多架构摘要。SQLite 3.54.1 由独立构建阶段校验官方源码 SHA3-256 后编译，最终镜像只复制共享库，不包含编译器；构建时检查 Python 实际加载的版本。运行时仍是一个应用镜像和一个常驻服务容器。

此业务需要持久账号、角色、图片、迁移和备份，Django 的现成功能能减少需要自行维护的基础代码。业务管理员使用专门页面，不开放 Django Admin，以免默认后台权限绕开业务边界。

## 2. 部署边界

浏览器通过同一 HTTP 地址请求页面、表单和照片。Gunicorn 加载 Django，Django 在本机 SQLite 中保存结构化数据，照片文件写入独立挂载目录。运行时不调用外部服务，也不加载 CDN 字体、脚本或样式。

| 容器位置 | 宿主机配置 | 内容 | 是否持久化 |
| --- | --- | --- | --- |
| `/opt/parcel/app` | ./app 只读挂载 | 应用源码与原始静态资源 | 随工程替换 |
| `/opt/parcel/scripts` | ./scripts 只读挂载 | 启动、备份和维护脚本 | 随工程替换 |
| `/opt/parcel/requirements.txt` | ./requirements.txt 只读挂载 | 启动时核对实际依赖版本 | 随工程替换 |
| `/data` | `DATA_DIR` | `db.sqlite3`、WAL/SHM 文件、`secret_key` | 是 |
| `/photos` | `PHOTO_DIR` | 标准化照片与缩略图 | 是 |
| `/backups` | `BACKUP_DIR` | 数据库和照片的一致备份包 | 是 |
| `/tmp` | 内存临时文件系统 | 上传缓冲文件、重新收集的静态资源 | 否 |

“单容器”不代表把数据写在容器可写层。删除或升级容器后，三个挂载目录仍保留数据。SQLite 数据库应位于部署主机的本地磁盘，不能让不同主机直接读写 SMB/NFS 上的同一个数据库文件。

## 3. 数据模型

### User

扩展 Django `AbstractUser`，保留成熟的密码和账号状态能力。

| 字段 | 类型／约束 | 说明 |
| --- | --- | --- |
| id | 整数主键 | 服务端生成 |
| username | 唯一用户名 | 登录身份；普通页面不允许修改 |
| display_name | 字符串 | 列表展示的姓名 |
| role | developer / admin / user | 应用权限依据 |
| is_active | 布尔值 | 开发者可停用管理员和普通用户 |
| must_change_password | 布尔值 | 新建／重置后首次登录必须修改密码 |
| password | Django 哈希字段 | 不保存或返回明文 |

数据库约束至多存在一个 developer；初始化后通过业务限制维持一个有效开发者。页面不支持删除用户，已有快递记录保留创建者关联。停用账号不会删除历史数据。修改角色、重置密码等操作记入审计。

### Parcel

| 字段 | 类型／限制 | 必填 | 说明 |
| --- | --- | --- | --- |
| id | UUID | 自动 | 记录标识 |
| direction | in / out | 是 | 收件／寄件，默认收件 |
| tracking_no | 4 字符 | 是 | 单号后四位，去空白并转大写；允许相同尾号 |
| carrier | 最长 40 字符 | 是 | 快递公司；共享固定 12 项选项，保留旧记录原值 |
| legacy_tracking_no / contact_name / contact_phone / company | 历史列 | 否 | 保留旧数据，不参与当前录入、展示、搜索和导出 |
| occurred_at | 历史日期时间 | 否 | 只保留旧值，不接受表单／服务写入，不用于当前展示或筛选 |
| note | 最长 2000 字符 | 否 | 普通文本，自动转义 |
| owner | User 外键 PROTECT | 自动 | 创建时从登录用户取得，后续不可转移 |
| created_at | 时间 | 自动 | 登记时间，创建后不变；用于显示、排序、筛选与导出 |
| updated_at | 时间 | 自动 | 内部变更时间，不在记录界面展示 |
| edited_at | 可空时间 | 自动 | 最近成功编辑时间，初始为空，仅详情页展示 |
| version | 正整数 | 自动 | 初值 1；成功修改后递增 |
| deleted_at | 可空时间 | 自动 | 非空表示开发者删除到回收站 |

当前规则：用户确认允许同类型相同尾号。迁移 0002 移除唯一约束，旧完整单号存入 legacy_tracking_no，tracking_no 改为后四位，保留记录 UUID 和引用。

### Photo

UUID 主键；所属 Parcel 外键；kind 为 waybill/parcel，旧照片默认 parcel；标准化照片和缩略图的相对路径；原文件名；标准化文件字节数、宽高；创建时间；删除时间。数据库只存元信息，不把图片 BLOB 存入 SQLite。

原文件名仅作元数据，不参与物理路径。上传文件会转换为新 JPEG，原始上传字节不保留。照片与记录的软删除都不会立即删除磁盘文件。

### AuditLog

记录操作者、动作、目标类型、目标 ID、简短摘要和操作时间。开发者只读查看，不提供网页修改或删除审计入口。密码、Session、Cookie、密钥、完整上传文件内容不得写入日志。这里的审计便于追溯误操作，不是能够抵抗数据库管理员篡改的司法证据系统。

## 4. 权限实现位置

浏览器中的按钮显示只是交互表达。服务层的每个写入入口都必须检查：账号有效、角色允许、对象归属允许、客户端版本匹配。读取照片也必须先查 Photo 和 Parcel 是否可见，再从受控目录返回内容。

`permissions.py` 提供角色／归属判断；`services.py` 是所有业务写入的入口；`views.py` 负责解析请求、调用服务、返回页面。不要绕开服务层在视图或表单 `save()` 中直接更新业务表。

管理员创建账号时，角色在服务端固定为 user。伪造 `role=admin`、`is_superuser=true`、`owner_id` 等字段不能扩大权限。重置密码时重新检查目标此刻仍是 user，不能只依赖页面加载时的判断。

## 5. HTML 请求契约

第一版使用同源 HTML 表单，不承诺 JSON REST API。将来有独立客户端时，可在复用同一个服务层的前提下增加接口。

| 方法 | 路径 | 行为 | 权限／关键输入 |
| --- | --- | --- | --- |
| GET / POST | `/login/` | 登录 | 用户名、密码、CSRF |
| POST | `/logout/` | 退出 | 已登录、CSRF |
| GET / POST | `/password/` | 修改自己的密码 | 原密码、新密码两次、CSRF |
| GET | `/` | 分页列表 | 全部已登录用户 |
| GET / POST | `/records/new/` | 新建记录 | 表单和 `uploads` 多文件 |
| GET | `/records/{uuid}/` | 记录详情 | 有效记录全员可见 |
| GET / POST | `/records/{uuid}/edit/` | 编辑 | 自己的记录或 developer；`version` |
| POST | `/records/{uuid}/delete/` | 显示确认页；确认后放入回收站 | developer；原 `version`；最终提交 `confirm=yes` |
| POST | `/records/{uuid}/restore/` | 恢复 | developer；`version`；同尾号可共存 |
| GET | `/photos/{uuid}/` | 图片 | 登录、照片及记录可见；`size=thumb` 可取缩略图 |
| GET | `/photos/{uuid}/preview/` | HTML 看图页，带返回入口 | 与图片共用可见性检查 |
| GET | `/users/` | 用户列表 | admin 看普通用户；developer 管理账号 |
| GET / POST | `/users/new/` | 新建用户 | admin 仅 user；developer 可 admin/user |
| GET / POST | `/users/{id}/reset-password/` | 重置密码 | admin 仅目标 user；developer 管理非自身账号 |
| GET / POST | `/users/{id}/edit/` | 修改角色／状态／姓名 | developer；单开发者不变量 |
| GET | `/audit/` | 审计列表 | developer |
| GET | `/export.csv` | 导出有效记录 | developer；CSV 公式注入转义 |
| GET | `/healthz` | 进程和存储就绪检查 | 不返回业务内容 |

列表固定每页 25 条，通过 Prefetch 一次取出当前页有效照片元数据，避免逐行查图；仅请求缩略图，完整图由用户点击时加载。回收站不预取照片，仍由鉴权照片路由拒绝已删除对象。

列表查询参数：`q`（单号后四位／快递公司／备注／登记人姓名）、`owner_name`（登记人姓名的独立模糊筛选）、`direction`、`scope=all/mine`、`from_date`、`to_date`、`page`；developer 可用 `trash=1` 查看回收站。所有筛选必须在服务端执行。日期范围按上海时区的自然日处理，起止边界不能简单用 UTC 零点代替。

表单提交成功采用 POST → Redirect → GET，刷新详情页不会重复新增。照片添加和移除随记录保存一起提交，取消编辑不会更改记录。

## 6. 错误处理

| 状态／场景 | 页面行为 |
| --- | --- |
| 未登录 | 跳转登录；受保护照片也不能匿名访问 |
| 403 | 告知无操作权限；不改动数据 |
| 404 | 目标不存在或当前不可见 |
| 409 | 记录已被他人更新；保留当前输入，提示重新载入比较 |
| 413 | 文件／请求过大；不要悄悄保存已接收的部分照片 |
| 429 | 登录尝试过多；返回 `Retry-After` |
| 表单校验错误 | 字段旁显示原因，保留有效输入 |
| 500／存储故障 | 简短失败提示，服务端记录异常；不向用户输出堆栈 |

## 7. 并发与一致性

启用 WAL 提高读写并行度，但 SQLite 同时仍只有一个写者。配置 `timeout=20` 和 `transaction_mode=IMMEDIATE`；业务事务保持短小，不使用全站 `ATOMIC_REQUESTS`，不在事务中解码大图片或等待外部请求。

编辑和删除携带页面读到的 `version`。更新使用 `WHERE id=? AND version=?` 或短事务内的等价原子校验；成功后版本加一。陈旧版本返回 409，不允许后提交的数据静默覆盖先提交的数据。

图片先在事务外完成解码、缩放和重编码。短事务内重新校验权限与版本，使用独立新文件名写入并执行文件／目录同步，再保存元数据及审计；失败时清理本次生成的文件。文件写入仍会占用一段数据库事务时间，因此照片数量和尺寸受限。进程在文件落盘后、数据库提交前突然退出，可能留下未引用文件，但不应生成指向尚未写完文件的已提交记录。第一版不自动删除无引用文件，避免备份过程和清理过程竞争。将来加清理器前必须设计备份锁或不可变文件保留期。

## 8. 图片处理

接受经 Pillow/pillow-heif 实际解码的 JPEG（含 MPF/MPO）、PNG、WebP、HEIC/HEIF、AVIF、BMP、TIFF、静态 GIF；单张不超过 5 MiB，两类合计每条最多 5 张有效照片，像素数不超过 2000 万；整个 HTTP 请求最多 30 MiB。文件大小与像素数都在服务器再次检查。

纠正 EXIF 方向、透明背景合成为白色、最长边不超过 2560 像素、缩略图最长边 480 像素，重新编码为 JPEG 并移除 EXIF。禁止 SVG/HTML，扩展名或上传 MIME 不能替代实际解码。

支持 iPhone HEIC/HEIF 的主照片，忽略辅助图／深度图；不接收视频，MPO/JPEG 的附加图片也仅保存主图，其余格式的动画与多页图片拒绝。文件选择器允许 image/* 及 HEIC/HEIF 扩展名，服务端仍按内容白名单验证；浏览器不能预览时显示文件名和“保存后查看”。手机文件输入允许选择照片，浏览器是否支持直接拍照由具体设备决定。选择照片不要求开发原生 App。

## 9. 账号和会话

不开放自行注册；不设置通用初始密码。开发者通过容器中的交互式命令初始化；账号新建和重置需要提供任意非空临时密码，不做长度、常见密码、纯数字或相似度判定，首次登录必须改密。Django 内置密码哈希、Session 和 CSRF 机制由应用统一使用。

重置密码后旧 Session 不能继续访问；停用用户后立即失去访问权。自己修改密码成功后可以保留当前浏览器登录态，其余旧密码关联会话失效。Session 最长 12 小时。

默认登录限速：账号 10 次／15 分钟，IP 100 次／15 分钟，单 worker 内存实现；服务重启会重置限速。不要将 worker 数量随意提高后仍宣称是全局限速。以后扩展多实例时，再引入共享限速存储和服务型数据库。

LAN HTTP 模式使用 `APP_COOKIE_SECURE=false`，它提供账号权限但不提供链路加密。如办公网络需要传输保密，可由已有内网 HTTPS 网关代理本应用，并设置 Secure Cookie；不能只把布尔值改为 true 而继续通过 HTTP 使用。

## 10. 容量与扩展判断

建议先按小团队、数十个账号、低频人工登记评估，初始主机预算可按 1 CPU / 1 GiB 内存规划；这些是设计预算，不是经过压测的承诺。磁盘主要由照片数量和拍摄内容决定，不能把单张 5 MiB 上限当作压缩后恒定大小。

通过真实负载观察延迟、锁等待、CPU、内存和磁盘增长。若出现持续数据库写锁等待，或需要多台服务共享写入、复杂统计、大量批量导入，再迁移 PostgreSQL。不要把“用户多”单独作为切换数据库的阈值。

## 11. 主要依据

- [Django 5.2 数据库文档：SQLite 并发和 IMMEDIATE 事务](https://docs.djangoproject.com/en/5.2/ref/databases/)
- [Django 认证系统](https://docs.djangoproject.com/en/5.2/topics/auth/default/)
- [SQLite WAL](https://www.sqlite.org/wal.html)
- [SQLite 在线备份 API](https://www.sqlite.org/backup.html)
- [WhiteNoise 与 Django 集成](https://whitenoise.readthedocs.io/en/stable/django.html)
- [Docker Bind mounts](https://docs.docker.com/engine/storage/bind-mounts/)

以上链接用于说明上游机制；本项目的权限规则、字段、容量预算和 UI 取舍是根据当前业务需求制定的设计决策。

## 静态资源更新

`record_assets.versioned_static` 对模板指定的本地 CSS／JS 内容计算 SHA-256 截断版本，以查询参数写入静态 URL。每个 worker 缓存摘要，重建容器后重新计算；更新内容会得到新地址，避免新 HTML 继续使用旧缓存的样式和交互。资源仍由 WhiteNoise 提供，不增加构建依赖。

## 登记与编辑时间

界面、筛选、排序、CSV 统一使用服务端 `created_at`；该值创建后不变。`occurred_at` 仅保留历史，不再作为服务写入白名单或表单字段。最新编辑使用可空 `edited_at`，成功编辑（包括照片）与版本／审计原子提交；失败、删除、恢复不改变它，只有详情页显示。原 `updated_at` 保留内部变更含义。迁移 0003 保留既有字段值、从编辑审计回填 `edited_at`，并将有效记录及按 owner 的排序索引改为登记时间。

登记人只展示显示名，无值显示“未命名用户”；记录筛选不再匹配登录用户名。用户名管理和登录认证继续使用原有权限。
