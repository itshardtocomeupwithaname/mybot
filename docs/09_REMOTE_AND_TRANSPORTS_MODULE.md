# remote 与 transports 模块面试笔记

## 模块定位

`src/mybot/remote/` 和 `src/mybot/transports/` 负责把 mybot 从本地 REPL 扩展到远程消息入口，例如 QQ bot，同时还包含 MCP server 管理能力。

面试中可以说：远程模块让同一套 agent runtime 可以服务 CLI 之外的入口。它重点处理鉴权、会话 key、消息标准化、远程 slash command、图片附件回传和 MCP 工具动态扩展。

## 关键源码

| 文件 | 作用 |
| --- | --- |
| `src/mybot/remote/service.py` | 远程服务启动入口，根据配置启动 transport |
| `src/mybot/remote/mcp_manager.py` | MCP server 连接、工具发现、同步调用封装 |
| `src/mybot/transports/base.py` | transport 抽象：IncomingMessage、ReplyPayload、ReplyCallback |
| `src/mybot/transports/qq.py` | QQ bot transport 实现 |
| `src/mybot/runtime/message_router.py` | 远程消息鉴权、路由到 agent、回复组装 |
| `src/mybot/runtime/remote_commands.py` | 远程 slash command 解析和执行 |
| `src/mybot/runtime/message_reply.py` | 提取 assistant 文本、截图路径、工具事件回调 |

## 远程消息处理流程

1. QQ transport 收到平台消息，转换成 `IncomingMessage`。
2. `MessageRouter.inspect()` 检查文本是否为空、用户是否授权、群聊是否 mention。
3. `make_session_key()` 生成稳定 session key，例如 `qq:private:<openid>`。
4. 如果是远程 slash command，立即处理并返回。
5. 否则把文本追加到对应 session。
6. 调用与 CLI 相同的 `agent_loop()`。
7. 保存 session。
8. 从本轮消息中提取最后 assistant 文本和截图路径。
9. 返回 `ReplyPayload(text=..., image_paths=...)` 给 transport 发送。

## 鉴权设计

`MessageRouter.inspect()` 做了几层保护：

- 空文本直接忽略。
- `allowed_users` 为空且开启 discovery 时，拒绝执行并返回 sender openid，方便配置。
- 如果配置了 `allowed_users`，非白名单用户返回“未授权访问”。
- 群聊默认要求 mention，避免机器人误响应群里所有消息。

这体现了远程 agent 的安全边界：不能因为接入 IM 就允许任意用户远程触发工具。

## 远程 slash command

远程命令和本地 CLI 命令能力不同。`remote_commands.py` 会先标准化输入：

- 全角斜杠归一化。
- 移除零宽字符。
- 裁剪空白和换行。
- 命令名转小写。

这样能兼容移动端 IM 复制、输入法和平台格式噪音。

远程模式只暴露安全且真实支持的命令，避免把 `/compact`、`/session` 等本地命令错误展示给远程用户。

## 图片回传

截图工具或 Playwright MCP 可能在工具结果中返回图片路径。`message_reply.py` 会从本轮工具结果里提取：

- JSON 字段中的 `path` 或 `abs_path`。
- Markdown 链接中的图片路径。

然后 `ReplyPayload` 带上 `image_paths`。如果超过 `max_reply_images`，只发前 N 张，并在文本中说明其余图片保存在本地。

## MCPManager

`remote/mcp_manager.py` 管理外部 MCP server：

- 支持 stdio 和 HTTP transport。
- 在后台线程中启动 asyncio event loop。
- 并行连接多个 server。
- 发现 MCP tools 并转换成 mybot 工具 schema。
- `call_tool()` 用 `asyncio.run_coroutine_threadsafe()` 从同步 agent 工具调用进入异步 MCP session。

连接超时使用 `asyncio.wait()` 而不是 `wait_for()`，因为后者会取消底层任务，可能和 MCP 内部 anyio cancel scope 冲突。这个点很适合面试讲异步边界问题。

## 和其他模块的交互

- `cli.commands` 的 `serve` 入口调用 `remote.service.run_service()`。
- `MessageRouter` 复用 `SessionManager`、`agent_loop()`、tool registry 和 LLM client。
- `MCPManager` 的工具由 `tools.registry.build_tool_registry()` 合并进工具列表。
- QQ transport 只负责平台收发，不直接关心 agent 细节。

## 设计亮点

- 远程入口复用本地 agent runtime，避免重复实现。
- 白名单和群 mention 防止远程滥用。
- 移动端 slash command 标准化提升真实可用性。
- 工具事件回调支持远程进度提示。
- 截图路径提取让工具产物能以图片附件返回。
- MCP 在后台 event loop 中运行，同步工具调用层可以安全调用异步 MCP。

## 面试讲法

> 远程模块让 mybot 可以通过 QQ 等 transport 使用同一套 agent runtime。transport 把平台消息转成统一的 `IncomingMessage`，`MessageRouter` 负责鉴权、生成稳定 session key、处理远程 slash command，然后调用和 CLI 一样的 `agent_loop()`。回复阶段会提取最后 assistant 文本和工具生成的截图路径。MCP manager 则在后台 event loop 连接外部 MCP server，把动态工具合并进工具 registry。

## 常见追问

### 为什么远程一定要鉴权？

因为 agent 能读写文件、运行命令、操作桌面。如果远程入口不做白名单，等于把本机自动化能力暴露给任意用户。

### MCP 为什么用后台线程？

主 agent 工具调用是同步 handler 风格，而 MCP client 是异步协议。后台 event loop + `run_coroutine_threadsafe()` 可以在不重构主 agent loop 的前提下接入异步工具。

### 为什么用 `asyncio.wait()` 而不是 `wait_for()`？

`wait_for()` 超时时会取消底层任务，可能破坏 MCP 内部 anyio cancel scope。`wait()` 只停止等待，不注入取消，超时 server 标记 timeout，其余 server 继续工作。

## `IncomingMessage` 与 `ReplyPayload`

transport 层通过统一数据结构和 runtime 解耦：

- `IncomingMessage` 表示平台收到的消息，包含 text、sender_id、conversation_id、transport、is_group、mentioned 等。
- `ReplyPayload` 表示要发回平台的内容，包含 text 和可选 image_paths。
- `ReplyCallback` 用于长任务中发送进度消息。

这样 QQ transport 不需要知道 agent 内部 session 或工具逻辑，MessageRouter 也不需要知道 QQ SDK 的原始事件结构。

## `MessageRouter.inspect()` 详细逻辑

`inspect()` 是远程入口的第一道门：

1. 文本为空直接拒绝。
2. 如果 `allowed_users` 为空且 discovery 开启，拒绝执行并返回 sender openid 配置提示。
3. 如果配置了 allowed_users 且 sender 不在其中，返回未授权。
4. 群聊中如果要求 mention 但本条消息未 mention，忽略。
5. 通过检查后返回 `accepted=True` 和 session key。

这一步不调用模型也不执行工具，专注鉴权和路由判断。

## 远程会话 key 示例

`make_session_key()` 的逻辑：

```text
private: <transport>:private:<sender_id>
group:   <transport>:group:<conversation_id>
```

这个设计使私聊上下文按用户隔离，群聊上下文按群隔离。

## 远程 slash command 为什么要标准化

移动端输入可能带来很多“看不见”的差异：

- 全角斜杠 `／`
- 零宽字符
- 尾随换行
- 大小写差异
- IM 平台自动插入格式

如果只用 `text.startswith("/")`，真实用户会遇到“明明发了 /status 却不识别”。标准化能显著提升远程可用性。

## 图片回传链路

图片路径提取发生在 agent 执行完成后：

1. 记录本轮开始前的 `start_index`。
2. agent 执行后只扫描 `session.messages[start_index:]`。
3. 从工具结果中识别截图路径。
4. 限制最多返回 `max_reply_images` 张。
5. 构造 `ReplyPayload(text, image_paths)`。

只扫描本轮消息避免把历史截图重复发送。

## MCP 工具名设计

MCP 工具通常加 `mcp__` 前缀，作用：

- 避免和内置工具重名。
- 让用户和模型能区分外部 MCP 工具。
- 出错时可提示用户检查 `/mcp` 状态。

## MCP 生命周期

MCPManager 生命周期跟 REPL 或 remote service 一致：

1. 启动时读取 `settings.mcp_servers`。
2. 创建后台线程和 event loop。
3. 并行连接所有 server。
4. 发现工具并注册 schema/handler。
5. 停止服务时断开连接并关闭 loop。

## 面试 30 秒版本

> remote 模块把 QQ 等远程消息接入同一套 agent runtime。transport 把平台事件转成 `IncomingMessage`，MessageRouter 做鉴权、群聊 mention 检查、session key 生成和远程 slash command 处理，然后调用 `agent_loop()`。回复用 `ReplyPayload` 返回文本和截图路径。MCPManager 则在后台 event loop 连接外部 MCP server，并把工具合并进 registry。

## 面试 1 分钟版本

> 远程入口的关键是安全和复用。QQ transport 不直接调用模型，而是把消息转换成统一 `IncomingMessage`。`MessageRouter.inspect()` 会检查 allowed_users、openid discovery、群聊 mention，然后用 transport 和用户/群生成稳定 session key。普通消息复用本地 `agent_loop()`，slash command 则走远程安全命令集合。执行完成后，router 提取最后 assistant 文本和本轮工具生成的截图路径，通过 `ReplyPayload` 返回。MCPManager 用后台线程桥接异步 MCP 协议和同步工具 handler。

## 深挖追问：远程和本地 CLI 最大区别是什么

可以回答：

> 最大区别在交互约束。CLI 是可信本地用户，可以流式输出、显示 Rich UI、支持更多本地控制命令；远程入口必须鉴权，不能暴露所有本地 slash command，并且通常要把结果压缩成一次或少量 IM 回复，还要处理图片附件和移动端输入格式噪音。
