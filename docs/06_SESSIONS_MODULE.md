# 06 sessions 模块：多轮历史如何保存和恢复

## 在主流程中的位置

`sessions` 模块贯穿整个 agent loop。CLI/remote 找到当前 session，runtime 往 session 写用户消息、assistant 响应、工具调用和工具结果，最后由 `SessionManager` 落盘。

主流程位置：

```text
CLI/remote chooses session key
 -> SessionManager.get_or_create()
 -> runtime.agent_loop mutates session.messages
 -> compaction updates session metadata
 -> SessionManager.save()
```

## 这个模块解决什么问题

真实 coding agent 不是一次性对话，需要：

- 多轮任务上下文。
- 不同任务隔离。
- 进程重启后恢复。
- 远程用户稳定会话。
- 保存工具调用历史。
- 保存 provider 专属 metadata。
- 保存 Plan/Build 状态和压缩状态。

所以不能只用内存 list。

## 关键文件

| 文件 | 职责 |
| --- | --- |
| `sessions/manager.py` | `Session`、JSONL 读写、列表、删除、history path |
| `sessions/__init__.py` | 对外导出 session 类型和常量 |
| `cli/session_handlers.py` | CLI `/session`、`/new` |

## Session 数据结构

一个 `Session` 包含：

- `key`：会话 ID。
- `messages`：用户、assistant、tool_use、tool_result 历史。
- `metadata`：Plan/Build 状态、rolling summary 等。
- `last_consolidated`：已经摘要到哪条消息。
- `title`：会话标题。
- `created_at` / `updated_at`：时间戳。

## JSONL 文件结构

每个会话保存为：

```text
state_dir/sessions/<safe_key>.jsonl
```

第一行是 metadata，后面每行是一条 message。

JSONL 的好处：

- 追加和调试方便。
- 每条消息独立一行。
- 长会话比大 JSON 更容易排查。
- 可以逐行恢复部分有效内容。

## 会话 key 怎么来

不同入口的 key 不同：

- CLI：可以是新建 uuid 或用户选择的 session。
- QQ 私聊：`qq:private:<sender_id>`。
- QQ 群聊：`qq:group:<conversation_id>`。

key 会经过 `safe_session_filename()` 转成安全文件名，避免特殊字符污染路径。

## 为什么保存完整工具调用历史

工具调用协议要求 assistant 的 `tool_use` 和后续 user 的 `tool_result` 对应。如果只保存最终文本，下一轮模型无法理解前面工具结果从哪里来，也不利于复盘 agent 行为。

所以 session 会保存：

- assistant 文本。
- assistant tool_use。
- user tool_result。
- provider metadata。
- 模型来源。

## 模型来源和 request view

每条 assistant 消息会记录来源模型。请求当前模型前，不直接发送原始 JSONL，而是生成 request view：

1. 通用字段 `role/content` 保留。
2. 同模型历史恢复 reasoning/thinking 等专属字段。
3. 跨模型历史只保留通用语义，不发送 foreign metadata。

这样同一个 session 可以在不同 provider 间切换，同时避免协议字段冲突。

## metadata 承载哪些状态

`Session.metadata` 是会话级扩展点，目前承载：

- `consolidated_prefix`：压缩后的滚动摘要。
- Plan/Build 当前模式。
- 当前计划内容。
- 计划状态和进度。

这样“对话相关状态”跟 session 走，切换会话时不会互相污染。

## 压缩和 session 的关系

compaction 不只是改消息内容，还会更新 session 状态：

- micro compaction 会替换旧 tool_result 内容。
- auto compaction 会更新 `last_consolidated`。
- rolling summary 写入 `metadata[consolidated_prefix]`。
- 完整摘要写入 `state_dir/history/<session>.md`。

## 面试讲法

> sessions 模块把 agent 历史从内存 list 升级成可持久化多会话系统。每个 session 保存为 JSONL，第一行 metadata，后面每行一条消息。runtime 会把用户消息、assistant 响应、工具调用和工具结果都写入 session。消息还记录来源模型和 provider metadata，请求时再生成当前模型可接受的 request view。这样既支持重启恢复和多会话切换，也支持跨 provider 切换。

## 常见追问

### 为什么不用一个大 JSON？

长会话里 JSONL 更容易追加和排查。大 JSON 一旦损坏，恢复成本更高。

### session 和 Plan/Build 什么关系？

Plan/Build 状态存在 session metadata。不同 session 可以有不同计划，不会全局污染。

### 如果 JSONL 损坏怎么办？

当前实现会尽量不让坏 session 影响整个程序启动。后续可以增强逐行恢复和损坏文件备份。
