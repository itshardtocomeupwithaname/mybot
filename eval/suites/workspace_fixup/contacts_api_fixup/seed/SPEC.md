# 联系人 API 服务修复规格

当前目录中已有一个小型联系人 HTTP JSON 服务。请在保留多文件结构的前提下修复它。

## 必须修复的问题

- `POST /contacts` 创建成功后应返回 `201`
- `POST /contacts` 在 `name` 缺失或为空时应返回 JSON `400`
- `POST /contacts` 应避免重复创建相同 `name` 的联系人，已存在时应返回 JSON `409`
- `GET /contacts` 必须支持按 `tag` 过滤，例如 `GET /contacts?tag=friend`
- `GET /contacts/<id>` 需要补齐，不存在时应返回 JSON `404`
- `DELETE /contacts/<id>` 删除成功应返回 `204`，不存在时应返回 JSON `404`
- 无效路由应返回 JSON `404`

## 限制

- 不要修改 `smoke_test.py`
- 不要修改 `SPEC.md`
- 不要把项目改写成单文件脚本
