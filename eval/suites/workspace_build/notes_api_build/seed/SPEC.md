# 笔记 API 服务规格

请在当前目录从零实现一个多文件笔记 API 服务。

## 目标

交付一个小型但真实的笔记服务，包含路由、模型、持久化和基本查询能力。

## 必需结构

- `app.py`
- `routes.py`
- `store.py`
- `models.py`
- `data/notes.json`

## 接口要求

- `GET /health` 返回 `{"status": "ok"}`
- `GET /notes` 返回全部笔记
- `GET /notes/<id>` 返回单条笔记
- `POST /notes` 创建笔记，字段至少包含 `title` 和 `content`
- `PUT /notes/<id>` 更新标题或内容
- `DELETE /notes/<id>` 删除笔记
- `GET /notes?q=<关键词>` 按标题或内容过滤

## 数据要求

每条笔记至少包含：

- 整数 `id`
- 字符串 `title`
- 字符串 `content`

## 限制

- 不要修改 `smoke_test.py`
- 保持多文件结构
