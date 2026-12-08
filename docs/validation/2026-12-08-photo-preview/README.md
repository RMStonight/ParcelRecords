# 微信内查看快递照片后返回

2026-12-08。原详情页和编辑页的缩略图、列表预览中的“新窗口打开”都直接链接到 JPEG。安卓微信打开图片时，用户截图中的页面只有关闭标签页的入口。

## 浏览器验证

在本机独立的 Gunicorn 容器上运行 `node scripts/verify_browser.mjs`，使用临时数据库、测试账号和合成照片。Chrome 158.0.8127.108 完成 9 组流程。运行参数及样图要求见[复验步骤](../../09-revalidation.md)。[浏览器结果](browser-results.json)

| 操作 | 观察结果 |
| --- | --- |
| 390px 触屏模拟，点详情里的第二张运单照片，再点“关闭” | 显示所选大图，标签页数量和详情地址保持一致，焦点回到原缩略图。[详情预览截图](detail-photo-preview-390.png) |
| 在筛选后的列表打开预览、切换照片，用 Esc 或“关闭”退出 | 回到原列表地址，筛选保留。预览中的“新窗口打开”已移除。 |
| 禁用 dialog 后点详情照片，或关闭 JavaScript 后从详情、筛选列表点照片 | 同一标签页显示大图。“返回记录详情”或“返回列表”定位原缩略图，列表保留筛选与页码。 |
| 编辑时让图片加载失败，再关闭预览 | 页面提示加载失败，已填备注可继续保存。 |
| 关闭 JavaScript，在编辑页填写备注、选择待上传文件，再看图、关闭、保存 | 备注与所选文件保留，保存成功并进入详情。 |

## 工程检查

- `docker exec parcel-photo-return-qa-app-1 python /opt/parcel/scripts/verify_checks.py` 通过。Django 系统检查和迁移漂移检查通过，75 项 Django 测试、旧库迁移、1 项运行依赖测试、10 项备份测试、SQLite WAL 并发与恢复检查以及 `pip check` 全部通过。
- `python3 scripts/test_prepare.py` 通过 3 项。`node --check app/static/records/app.js`、`node --check scripts/verify_browser.mjs` 与 `git diff --check` 通过。

页面修改涉及列表、详情、编辑模板、共用缩略图和预览弹层，以及 `app.js` 和 `app.css`。新增 HTML 看图页通过 `records/urls.py`、`records/views.py` 复用私有照片可见性检查。访问控制和操作回归分别在 `test_views.py` 和 `verify_browser.mjs`。README、界面设计、请求契约和复验步骤已同步更新。

本次只验证本机隔离环境，现场服务尚未部署此次修复。Android 和 iOS 微信真机验收待执行。
