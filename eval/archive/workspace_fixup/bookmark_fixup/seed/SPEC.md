# 书签服务修复规格

当前目录中已有一个小型书签 HTTP JSON 服务。请在保留多文件结构的前提下修复它。

## 必须修复的问题

- `POST /bookmarks` 创建成功后应返回 `201`，并写入持久化文件
- `POST /bookmarks` 在 `url` 缺失或为空时应返回 JSON `400`
- `GET /bookmarks/<id>` 缺失，需要补上
- `DELETE /bookmarks/<id>` 删除成功后应返回 `204`，并且后续再查询该 ID 应返回 `404`
- 无效路由应返回 JSON `404`

## 限制

- 不要修改 `smoke_test.py`
- 不要修改 `SPEC.md`
- 保持多文件结构，不要改写成单文件脚本
