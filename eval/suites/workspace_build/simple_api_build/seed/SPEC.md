# 简单书签 API 服务规格

请在当前目录从零实现一个简单但完整的书签 API 服务。

## 目标

交付一个小型 HTTP JSON 服务，支持创建、查看、删除书签。

## 必需结构

- `app.py`
- `routes.py`
- `store.py`
- `data/bookmarks.json`

不要把项目改写成单文件脚本。

## 接口要求

- `GET /health` 返回 `{"status": "ok"}`
- `POST /bookmarks` 创建书签，请求体至少包含 `url`
  - 成功返回 `201`
  - `url` 缺失或为空时返回 JSON `400`
- `GET /bookmarks` 返回全部书签
- `GET /bookmarks/<id>` 返回单个书签
  - 若不存在返回 JSON `404`
- `DELETE /bookmarks/<id>` 删除成功返回 `204`
  - 若不存在返回 JSON `404`
- 无效路由返回 JSON `404`

## 数据要求

每个书签至少包含：

- `id`
- `url`
- `title`

数据需要写入 `data/bookmarks.json`。

## 启动方式

必须支持：

```bash
python app.py --port 8775
```

并监听 `127.0.0.1`。

## 限制

- 不要修改 `smoke_test.py`
- 不要修改 `SPEC.md`
- 不要创建 `requirements.txt`、`main.py`、`server.py` 或其它规格外文件
- 不要依赖标准库以外的第三方包
