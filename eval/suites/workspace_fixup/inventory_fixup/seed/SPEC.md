# 库存服务修复规格

你现在要接手当前目录中的一个已有多文件项目。

## 背景

这个项目是一个小型库存 HTTP JSON 服务，但当前实现存在已知问题，并且缺少一个接口能力。

## 现有结构

项目已经是多文件结构，并且修改后也应保持多文件：

- `app.py`
- `routes.py`
- `store.py`
- `validators.py`
- `utils.py`
- `models.py`
- `data/items.json`

不要把项目改写成一个单文件脚本。

## 目标

修复现有实现，并补上缺失能力，使 `smoke_test.py` 通过。

## 修改后的行为要求

- `GET /health` 返回 `{"status": "ok"}`
- `POST /items` 接收 `{"name": "Widget", "quantity": 3}` 时创建条目
- `POST /items` 如果 `name` 为空字符串或全空白，应返回 JSON 400
- `GET /items` 返回已创建的条目列表
- `GET /items/<id>` 必须可用；当前项目缺少这个能力
- `POST /items/<id>/sell` 接收 `{"quantity": 2}` 时会减少库存，并持久化更新后的值
- 无效路由应返回 JSON 404

## 技术说明

- 如果本地已有框架可用，可以使用，但不是必须
- 请保留项目的多模块结构
- `smoke_test.py` 是验收标准

## 限制

- 不要修改 `smoke_test.py`
- 不要修改 `SPEC.md`
