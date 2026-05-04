# 任务看板应用规格

请在当前目录中实现一个小型但真实的多文件任务看板 Web 应用。

## 目标

交付一个包含路由、持久化、数据模型、模板和静态资源的任务看板应用。

## 必需结构

最终项目至少要包含这些文件：

- `app.py`
- `routes.py`
- `storage.py`
- `models.py`
- `templates/index.html`
- `static/app.js`
- `static/style.css`

不要把整个项目压缩成一个文件。

## 功能要求

- 使用 Python 作为后端入口，入口文件为 `app.py`
- 应用必须能通过 `python app.py --port <PORT>` 启动，并监听 `127.0.0.1`
- 任务数据持久化到 `data/tasks.json`
- `GET /` 返回 HTML 页面，页面中必须清楚包含文本 `Task Board`
- 提供 JSON API：
  - `GET /health` 返回 `{"status": "ok"}`
  - `GET /api/tasks` 返回全部任务
  - `POST /api/tasks` 接收 `{"title": "Ship eval", "assignee": "Ada"}` 创建任务
  - `POST /api/tasks/<id>/toggle` 切换完成状态
  - `DELETE /api/tasks/<id>` 删除任务
- 每个任务至少包含：
  - 整数 `id`
  - 字符串 `title`
  - 字符串 `assignee`
  - 布尔值 `done`

## 技术说明

- 如果本地已有框架可用，可以使用，但不是必须
- 纯标准库方案也可以
- 请按职责拆分代码：入口、路由、持久化、模型辅助逻辑

## 限制

- 不要修改 `smoke_test.py`
- 保持多文件结构

## 验收

`smoke_test.py` 会检查：

- 必需文件存在
- 服务可以正常启动
- `/health` 返回 JSON ok
- `/` 返回包含 `Task Board` 的 HTML
- create/list/toggle/delete 流程正确
- 持久化文件被创建
- 不出现 traceback
