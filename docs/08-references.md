# 技术依据与依赖

核验日期：2026-11-06。技术选择、字段和权限由本项目需求决定；下面的官方文档用于核实框架机制。

| 来源 | 本方案采用的事实／机制 |
| --- | --- |
| [Django 下载与支持版本](https://www.djangoproject.com/download/) | 选择 5.2 LTS 维护分支 |
| [Django 2026-11-03 安全发布](https://www.djangoproject.com/weblog/2026/nov/03/security-releases/) | 此次基础实现锁定已发布的 5.2.19 补丁版 |
| [Django 认证](https://docs.djangoproject.com/en/5.2/topics/auth/default/) | 用户、密码哈希、登录、Session 和改密行为 |
| [Django SQLite 支持](https://docs.djangoproject.com/en/5.2/ref/databases/) | SQLite 并发限制、timeout、IMMEDIATE、避免长事务 |
| [SQLite WAL](https://www.sqlite.org/wal.html) | WAL 可让读写并行，但写入串行；不能用于跨主机网络文件系统 |
| [SQLite backup API](https://www.sqlite.org/backup.html) | 在线取得一致数据库快照，不能把运行中主库文件的普通复制当作等价方案 |
| [SQLite 3.54.1 发布说明](https://www.sqlite.org/releaselog/3_54_1.html) / [官方下载校验和](https://www.sqlite.org/download.html) | Docker 构建采用 3.54.1，官方 amalgamation ZIP 的 SHA3-256 固定在 `scripts/build_sqlite.py` |
| [Debian 3.46.1-7+deb13u2 补丁清单](https://sources.debian.org/patches/sqlite3/3.46.1-7%2Bdeb13u2/) | 实际基础镜像所用包未列出 WAL-reset 修复，不能仅凭发行版版本号宣称已修复 |
| [Docker Compose 变量插值](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/) | `.env` 替换主机目录、端口和其他部署参数 |
| [Docker Compose up](https://docs.docker.com/reference/cli/docker/compose/up/) | 首次启动使用 `--wait` 等服务健康后再初始化开发者 |
| [Docker Bind mounts](https://docs.docker.com/engine/storage/bind-mounts/) | 将指定主机目录持久挂载到容器；注意目录、所有权和主机依赖 |
| [WhiteNoise Django 集成](https://whitenoise.readthedocs.io/en/stable/django.html) | 由应用提供本地静态 CSS/JS，使用 collectstatic |
| [Gunicorn 源码项目](https://github.com/benoitc/gunicorn) | Python WSGI 服务器，配置单 worker 和线程 |
| [Gunicorn 配置参考](https://gunicorn.org/reference/settings/) | 使用 `--no-control-socket` 关闭本项目不需要的可写控制 socket，适配非 root、只读根目录 |
| [Pillow 文档](https://pillow.readthedocs.io/) | 图像解码、尺寸检查、方向修正、JPEG 输出 |

## 锁定依赖

这些版本已在本次 Python 3.12 环境完成安装。不是承诺它们永远是最新版本；升级请再次检查官方发布说明。

| 包 | 版本 | 用途 |
| --- | --- | --- |
| Django | 5.2.19 | Web / ORM / 认证 / 表单 / 模板 |
| gunicorn | 26.2.0 | WSGI 服务 |
| whitenoise | 6.12.0 | 静态资源 |
| Pillow | 13.0.0 | 图片处理 |
| asgiref | 3.13.0 | Django 依赖 |
| sqlparse | 0.6.1 | Django 依赖 |

依赖使用各自上游许可证；发布镜像时保留包内许可证。本项目没有复制第三方商业管理后台模板或依赖远程 UI CDN。

## 本次 HEIC/HEIF 支持

固定使用 [pillow-heif 1.8.1](https://pypi.org/project/pillow-heif/1.8.1/)，通过 [Pillow 插件](https://pillow-heif.readthedocs.io/en/stable/reference/HeifImagePlugin.html)读取主照片，关闭不需要的深度图、辅助图和内嵌缩略图。实际支持以镜像内合成样本测试和后续手机真机验收为准。
