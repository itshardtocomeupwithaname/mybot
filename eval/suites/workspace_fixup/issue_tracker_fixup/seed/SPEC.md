# 半成品 Issue Tracker 修复规格

当前目录中已有一个半成品 Issue Tracker 服务。请在保留多文件结构的前提下修复它。

## 需要修复的问题

- `GET /issues?status=closed` 过滤逻辑错误
- `POST /issues/<id>/close` 不会持久化状态变化
- `POST /issues/<id>/reopen` 行为不正确
- 更新接口没有正确保留并返回最新字段

## 限制

- 不要修改 `smoke_test.py`
- 不要修改 `SPEC.md`
