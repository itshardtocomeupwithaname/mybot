# sessions 模块面试笔记

## 模块定位

`src/mybot/sessions/` 负责多会话管理和会话持久化。它让 agent 不再只有进程内的一条临时 history，而是可以按 session key 存储、恢复、切换和删除对话。

面试中可以说：sessions 模块解决的是长期任务和多主题协作问题。真实 coding agent 需要在不同任务之间切换，并且重启后能恢复上下文，所以不能只用内存 list。

## 关键源码

| 文件 | 作用 |
| --- | --- |
| `src/mybot/sessions/manager.py` | `Session` 数据模型、JSONL 读写、会话列表、标题生成、删除、缓存 |
| `src/mybot/sessions/__init__.py` | 对外导出 session 相关类型和函数 |
| `src/mybot/cli/session_handlers.py` | CLI `/session`、`/new` 等交互入口 |

## 核心数据结构

`Session` 是会话的内存模型：

```python
@dataclass
class Session:
    key: str
    messages: list[dict]
    created_at: float
    updated_at: float
    metadata: dict[str, Any]
    last_consolidated: int = 0
    title: str = DEFAULT_SESSION_TITLE
```

重要字段：

- `key`：会话唯一标识。CLI 可以是 uuid，远程可以是 `qq:private:<openid>`。
- `messages`：内部多轮消息历史，保存通用内容、来源模型和 provider 专属字段。
- `metadata`：保存计划状态、滚动摘要前缀等扩展状态。
- `last_consolidated`：记录压缩到哪条消息，避免重复摘要。
- `title`：用于 UI 展示的短标题。

## JSONL 持久化

每个会话保存为：

```text
state_dir/sessions/<safe_key>.jsonl
```

第一行是 metadata，后续每行是一条 message。JSONL 的好处：

- 追加和调试都比较方便。
- 单条消息一行，出问题时比大 JSON 更容易定位。
- 适合长期对话逐步增长。

`safe_session_filename()` 会把 session key 转成安全文件名，避免 `:`、空格或特殊字符污染路径。

## 标题生成

`clip_session_title()` 会把首条用户消息压缩成较短标题。`_derive_title()` 在列出磁盘 session 时会优先读 metadata title，缺失时从前若干条消息中找第一条 user 文本生成标题。

这个功能不是核心算法，但能显著提升多会话 UX。

## reasoning_content 持久化

`_message_to_jsonable()` 会保留 `model` 和 `reasoning_content`：

```python
if "model" in msg:
    out["model"] = _to_jsonable(msg["model"])
if "reasoning_content" in msg:
    out["reasoning_content"] = str(msg.get("reasoning_content") or "")
```

这对 thinking mode 很重要。某些 provider 要求后续多轮请求回传 assistant reasoning 内容。如果只保存在内存，不落盘，远程服务重启后恢复旧会话时会缺字段，导致 400。`model` 用来判断该字段是否属于当前目标模型：同模型才恢复，跨模型只传通用内容。

## 模型来源与请求视图

每条新消息都会记录来源模型：

```json
{
  "profile": "xiaomi-anthropic",
  "api_type": "anthropic",
  "model_id": "mimo-v2.5-pro"
}
```

原始 JSONL 历史保持完整，不会因为切换模型被改写。请求前由 `build_api_messages(session, target=...)` 生成临时 request view：

- 默认只复制 `role/content`。
- `content` 内只保留文本、工具调用和工具结果的通用字段。
- 如果历史消息来源模型与当前目标模型一致，才恢复 `reasoning_content` 等专属字段。
- 如果模型不同，专属字段留在 JSONL 里，但不发给当前 provider。

这让同一个 session 可以在 OpenAI-compatible 和 Anthropic-compatible 模型之间切换，避免把一个接口的扩展字段发给另一个接口。

## 和其他模块的交互

- CLI 启动时创建 `SessionManager(settings.state_dir)`。
- Runtime 的 `agent_loop()` 直接操作 `session.messages`。
- Compaction 更新 `session.metadata[consolidated_prefix]` 和 `last_consolidated`。
- Remote router 通过 transport、private/group 和 sender/conversation 生成稳定 session key。
- CLI session handlers 调用 `SessionManager` 列表、切换、新建、删除。

## 设计亮点

- 内存 cache + 磁盘 JSONL，兼顾运行效率和重启恢复。
- 会话状态和历史摘要状态统一放在 `Session.metadata`。
- 原始历史和请求视图分离，支持跨 provider 模型切换。
- 远程会话 key 稳定，服务重启后同一 QQ 用户能继续同一上下文。
- 会话文件名经过 sanitize，避免路径风险。

## 面试讲法

> sessions 模块把 agent 的对话历史从进程内 list 升级成可持久化的多会话系统。每个 session 有 key、messages、metadata、title 和压缩游标，保存为 `state_dir/sessions/*.jsonl`。消息会记录来源模型并完整保存 provider 专属字段；请求时再生成当前模型可接受的 request view，支持在不同接口类型之间切换。

## 常见追问

### 为什么不用一个大 JSON 文件？

JSONL 更适合逐条消息存储。每条消息独立一行，便于追加、调试和局部排查。大 JSON 容易在长会话中变得难读，写入时也更容易整体损坏。

### 会话和压缩是什么关系？

压缩不会直接删除所有历史，而是把旧消息摘要写到 history md，同时在 session metadata 里记录 rolling prefix 和 last_consolidated。请求时模型看到摘要前缀和最近原文尾部。

### 远程会话为什么要固定 key？

IM 用户希望机器人记得上下文。固定 key 能让同一个用户或群聊在服务重启后继续同一个 session，而不是每次新开对话。

## JSONL 文件结构示例

一个 session 文件可以理解为：

```jsonl
{"_type":"metadata","created_at":...,"updated_at":...,"title":"...","metadata":{},"last_consolidated":0}
{"role":"user","content":"帮我修复测试","model":{"profile":"gpt","api_type":"openai","model_id":"gpt-5.5"}}
{"role":"assistant","content":[{"type":"text","text":"我先搜索测试..."}],"model":{"profile":"gpt","api_type":"openai","model_id":"gpt-5.5"}}
{"role":"assistant","content":[{"type":"tool_use","id":"...","name":"grep","input":{"pattern":"..."}}],"reasoning_content":"...","model":{"profile":"xiaomi-anthropic","api_type":"anthropic","model_id":"mimo-v2.5-pro"}}
{"role":"user","content":[{"type":"tool_result","tool_use_id":"...","content":"..."}],"model":{"profile":"xiaomi-anthropic","api_type":"anthropic","model_id":"mimo-v2.5-pro"}}
```

第一行 metadata 和后续 message 分离，便于快速列表展示，也便于逐行追加和排查。

## SessionManager 方法职责

| 方法 | 作用 |
| --- | --- |
| `get_or_create(key)` | 优先从缓存返回，否则从磁盘加载，不存在则创建空 session |
| `save(session)` | 更新 metadata 和 updated_at，将 session 写入 JSONL |
| `load_fresh(key)` | 绕过缓存重新从磁盘加载，适合切换会话 |
| `list()` | 列出磁盘 session 信息，用于 `/session list` |
| `delete(key)` | 删除 JSONL 和对应 history md |
| `history_path(key)` | 返回该会话压缩摘要 Markdown 路径 |

## cache 的作用

`SessionManager` 有 `_cache: dict[str, Session]`。这样同一个会话在运行中多次访问时不必反复读磁盘，也能保证 `session.messages` 是同一个可变列表引用。

但切换或远程恢复时，也提供 invalidate/load_fresh 这类方法，避免缓存和磁盘状态长期不一致。

## 会话 key 设计

CLI 和远程的 key 来源不同：

- 本地 CLI 默认新会话可以用 `uuid4().hex`。
- QQ 私聊使用 `qq:private:<sender_id>`。
- QQ 群聊使用 `qq:group:<conversation_id>`。

key 经过 `safe_session_filename()` 转成文件名，避免特殊字符直接进入路径。

## metadata 扩展能力

`Session.metadata` 是一个非常重要的扩展点，目前可以承载：

- `consolidated_prefix`：压缩后的滚动摘要。
- Plan/Build 模式状态。
- 当前计划和计划进度。

这个设计避免为每个功能新增一个单独状态文件，也让所有“对话相关状态”都跟着 session 走。

## 会话持久化的异常考虑

如果 JSONL 文件损坏，`get_or_create()` 中 `_load_file()` 返回失败时会创建空 session，并记录 warning。这样一个坏文件不会导致整个 CLI 无法启动。

但这也意味着生产化时可以继续增强：比如保留损坏文件备份、尝试逐行恢复可解析消息。

## 面试 30 秒版本

> sessions 模块负责把对话从内存 list 变成可持久化多会话。每个 Session 有 key、messages、metadata、last_consolidated 和 title，保存为 `state_dir/sessions/*.jsonl`。CLI 可以切换 session，远程 QQ 用稳定 openid 生成 session key，重启后能恢复上下文。

## 面试 1 分钟版本

> 我用 `SessionManager` 管理多会话。`get_or_create()` 会先查内存 cache，再从 JSONL 文件加载，没有就创建空 session。每个 JSONL 第一行是 metadata，后面每行一条消息。消息会保存来源模型和 reasoning 等专属字段，但请求时不会原样发送，而是按当前目标模型生成 request view：跨模型只传通用字段，同模型才恢复专属字段。

## 深挖追问：为什么 session 要保存完整工具调用历史

可以回答：

> 多轮 agent 需要让模型知道之前调用了哪个工具以及结果是什么。尤其是 OpenAI/Anthropic 工具调用协议都要求工具结果和对应 tool_use/tool_call 有关联。如果只保存最终文本，后续模型无法延续工具上下文，也不利于复盘 agent 行为。
