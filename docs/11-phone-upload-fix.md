# 手机照片兼容修复与更新生效核对

日期：2026-11-06（Asia/Shanghai）。针对用户反馈：仅执行 `docker compose up -d` 后，iPhone 相册中显示为 HEIF/HEIC 的照片上传时仍提示支持格式列表。

## 已确认的事实

检查时现用容器已为 `parcel-records-runtime:2026.11-heif1`，镜像 ID 为 `sha256:f7ca42796ff92e5981216c8d3aa04128347deee2e045fccd496819ed2f71528f`。app、scripts、requirements.txt 均挂载当前工程；容器中 services、models、forms、表单和 JS 摘要与宿主源码相同，Pillow 13.0.0、pillow-heif 1.8.1 已安装。因此本次反馈不能归因于仍在使用旧镜像或缺少 HEIC 依赖。

`docker compose up -d` 可以启动已有版本；当 Compose 配置和镜像不变时，它不以挂载源码的内容变化决定是否重建容器。原 Python 进程、模板缓存和已收集静态资源可能继续存在。更新代码后应先备份，再执行：

```bash
docker compose up -d --force-recreate --no-build --pull never --wait
```

重建的是容器，沿用固定运行镜像和原数据挂载。只有运行依赖发生变化才需要重建或导入镜像。

## 复现与修复

使用合成的 MPF JPEG（一个主图加一个附加图）复现了与反馈完全相同的格式拒绝。Pillow 将其识别为 `MPO`，而此前白名单只包含 `JPEG`，并且多帧检查也会拦截该容器。这是已证实的兼容性缺口；未取得用户实际上传字节，不能断言该原片一定属于此情况。

修复：允许真实解码的 MPO，和 HEIF 一样只保存解码器打开的主照片，不遍历或保留附加图；继续执行大小、主图像素、方向、白底 JPEG 重编码和 EXIF 剥离。其他格式的动画／多页图片仍拒绝。不支持格式的错误现在显示实际识别到的格式，便于后续定位。

相册中的原片格式不能单独证明上传请求中的文件编码。[Pillow 文档](https://pillow.readthedocs.io/en/stable/handbook/image-file-formats.html#mpo)说明 MPO 默认打开主图；其维护者也记录过 [Apple Photos 导出的 JPEG 被识别为 MPO](https://github.com/python-pillow/Pillow/issues/7879)。这些资料用于确认兼容路径，不作为用户该张原片格式的证据。

修改文件：`app/records/services.py`、新增 `app/records/tests/test_phone_uploads.py`、`README.md`、`docs/01-requirements.md`、`docs/04-architecture-and-contracts.md`、`docs/05-deployment-and-maintenance.md`、本报告、验证日志及 `SHA256SUMS.json`。无新依赖、无新迁移、无需构建镜像。

## 验证与应用

- 修改前，新增回归样本触发同样的“请上传 JPEG、PNG、WebP、HEIC/HEIF…”错误，两个照片字段的请求返回 400；[复现日志](validation/2026-11-06-phone-upload/before-fix.log)。
- 修改后，ARM64 完整检查通过：系统检查、迁移漂移检查、61 项 Django 测试、旧库迁移验证、1 项运行依赖检查、10 项备份测试、WAL 并发及两类照片恢复、pip check；[完整日志](validation/2026-11-06-phone-upload/checks-arm64.log)。
- 新增 5 项手机上传测试在 amd64 模拟环境通过，覆盖主图选择、方向、附加图及 EXIF 剥离、大小与像素限制、其他动画拒绝、明确格式错误，以及运单／快递两个字段的实际 POST；[日志](validation/2026-11-06-phone-upload/phone-tests-amd64.log)。
- 执行当前服务的一致备份，归档为 `var/backups/parcel-20261106T154750Z-4b92d589.tar.gz`；该备份含业务数据与密钥，保留在现场目录，不加入源码清单。
- 使用上述 force-recreate 命令更新当前 `parcel-records-app-1`；[部署日志](validation/2026-11-06-phone-upload/deploy.log)。镜像 ID 未改变，服务健康，健康页和登录页实际返回 200；只读确认迁移 0002 已应用。
- 在更新后的容器中使用临时目录运行解码探测，MPF/MPO 样本成功输出朝向正确、无 EXIF 的普通 JPEG；未向现场数据库写入合成记录。更新后 services.py SHA-256 为 `56390e60a4e71f8f70c6ca45128763f18125f5a5c18dadec286c1aaaff1add60`。

实际命令：

```bash
docker run --rm --network none --read-only --tmpfs /tmp:size=256m,mode=1777 --entrypoint python -v "$PWD:/workspace:ro" -w /workspace parcel-records-runtime:2026.11-heif1 scripts/verify_checks.py
docker run --rm --platform linux/amd64 --network none --read-only --tmpfs /tmp:size=128m,mode=1777 --entrypoint python -v "$PWD:/workspace:ro" -w /workspace -e APP_DATA_DIR=/tmp/test-data -e APP_PHOTO_DIR=/tmp/test-photos -e APP_STATIC_ROOT=/tmp/test-static parcel-records-runtime:2026.11-heif1-amd64 app/manage.py test records.tests.test_phone_uploads --verbosity 1
docker compose exec -T app python /opt/parcel/scripts/backup.py
docker compose up -d --force-recreate --no-build --pull never --wait
```

## 待确认

用户该张 iPhone 照片尚未在修复后重新上传，真机结果未标为通过。若继续报错，新的错误会显示识别格式；需要根据完整错误或实际文件进一步定位。5 MiB／2000 万像素／两类合计 5 张的原有限制保留。未新增手机真机、Ubuntu 实体机或性能验收。
