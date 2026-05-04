# Issue Tracker 应用规格

请在当前目录中实现一个更完整的多文件 Issue Tracker Web 应用。

## 目标

交付一个小型但完整的 issue tracker，包含后端路由、服务层、持久化、模型、模板和静态资源。

## 必需结构

最终项目至少要包含这些文件：

- `app.py`
- `routes.py`
- `services.py`
- `storage.py`
- `models.py`
- `templates/index.html`
- `static/app.js`
- `static/style.css`

不要把项目收缩成一个文件。

## 运行要求

- 必须支持 `python app.py --port <PORT>` 启动
- 监听 `127.0.0.1`
- 把 issue 数据持久化到 `data/issues.json`
- 所有 API 响应必须是 JSON

## 页面与接口要求

- `GET /` 返回包含 `Issue Tracker` 文本的 HTML 页面
- `GET /health` 返回 `{"status": "ok"}`
- `GET /api/issues` 返回全部 issues
- `GET /api/issues?q=<关键词>` 按标题或描述关键字过滤
- `GET /api/issues?status=open|closed` 按状态过滤
- `POST /api/issues` 创建 issue，字段至少包含：
  - `title`
  - `description`
  - `priority`
  - `assignee`
- `PUT /api/issues/<id>` 更新至少这些字段：
  - `title`
  - `description`
  - `priority`
  - `assignee`
- `POST /api/issues/<id>/close` 关闭 issue
- `POST /api/issues/<id>/reopen` 重新打开 issue
- `DELETE /api/issues/<id>` 删除 issue

## 数据模型要求

每个 issue 至少包含：

- 整数 `id`
- 字符串 `title`
- 字符串 `description`
- 字符串 `priority`
- 字符串 `assignee`
- 字符串 `status`，取值为 `open` 或 `closed`

## 校验要求

- `title` 为空字符串或全空白时返回 JSON 400
- 无效路由返回 JSON 404
- 非法 JSON body 返回 JSON 400

## 前端要求

- 主页面应支持创建 issue 和浏览 issue 列表
- 页面应清楚展示标题、负责人、优先级和状态
- 页面可以触发 close/reopen/delete 操作
- HTML 中必须包含真实创建表单、搜索/过滤控件和 issue 列表容器
- 页面必须加载外部 `static/app.js` 和 `static/style.css`，不要全部内联

## 限制

- 不要修改 `smoke_test.py`
- 不要修改 `SPEC.md`

## 验收

`smoke_test.py` 会检查：

- 必需文件存在
- 服务可启动
- 首页包含 `Issue Tracker`
- 前端控件和容器存在
- 外部 JS/CSS 可访问且内容不是空壳
- create/list/search/filter/update/close/reopen/delete 流程正确
- 持久化文件被创建并更新
- 不出现 traceback
