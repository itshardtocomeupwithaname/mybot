# 09 remote 与 transports：QQ 如何复用本地 agent runtime

## 在主流程中的位置

remote/transports 是 CLI 之外的入口层。它把 QQ 等平台消息转换成统一消息对象，然后交给和 CLI 相同的 `agent_loop()`。

主流程位置：

```text
QQ platform event
 -> transports.qq parses IncomingMessage
 -> runtime.message_router validates user and session
 -> agent_loop executes
 -> message_reply builds ReplyPayload
 -> QQ transport sends text/images
```

## 这个模块解决什么问题

远程入口不是简单换一个输入框。因为 agent 能读写文件、运行命令、操作桌面，所以远程入口必须处理：

- 用户鉴权。
- 群聊 mention 过滤。
- 稳定 session key。
- 远程 slash command 安全子集。
- 长任务进度提示。
- 图片路径回传。
- 异步 QQ/MCP 协议与同步 agent loop 的桥接。

## 关键文件

| 文件 | 职责 |
| --- | --- |
| `remote/service.py` | `mybot serve` 入口，启动 transport |
| `remote/mcp_manager.py` | MCP server 连接、工具发现、同步调用封装 |
| `transports/base.py` | `IncomingMessage`、`ReplyPayload`、回调抽象 |
| `transports/qq.py` | QQ botpy WebSocket transport |
| `runtime/message_router.py` | 鉴权、session key、调用 agent |
| `runtime/remote_commands.py` | 远程 slash command |
| `runtime/message_reply.py` | 提取最后文本、截图路径和工具事件 |

## QQ 远程消息流程

1. QQ botpy 收到消息。
2. `parse_qq_message()` 转成 `IncomingMessage`。
3. `MessageRouter.inspect()` 检查空文本、allowed_users、discovery、群聊 mention。
4. `make_session_key()` 生成稳定 session key。
5. 如果是远程 slash command，直接处理。
6. 普通消息追加到 session。
7. 调用同一套 `agent_loop()`。
8. 保存 session。
9. 从本轮消息中提取 assistant 文本和截图路径。
10. 构造 `ReplyPayload(text, image_paths)`。
11. QQ transport 发送文本和图片。

## 鉴权设计

远程入口默认更保守：

- 文本为空直接忽略。
- `allowed_users` 为空时进入 openid discovery 模式，只返回 sender openid，不执行 agent。
- 配置了 `allowed_users` 后，非白名单用户拒绝。
- 群聊可要求 mention，避免机器人响应所有群消息。

这避免把本机 agent 能力暴露给任意 QQ 用户。

## 远程 session key

远程会话要稳定，服务重启后同一个用户仍进入同一上下文。

示例：

```text
private: qq:private:<sender_id>
group:   qq:group:<conversation_id>
```

这样私聊按用户隔离，群聊按群隔离。

## 远程 slash command

远程命令会先标准化：

- 全角斜杠归一化。
- 移除零宽字符。
- 裁剪空白。
- 命令名转小写。

远程只暴露安全且真实支持的命令，不展示 CLI 专属的 `/session`、`/compact` 等能力，避免帮助信息误导。

## 图片回传

截图工具或 Playwright MCP 可能在工具结果中返回图片路径。`message_reply.py` 只扫描本轮新增消息，从 JSON 字段或 Markdown 链接中提取图片路径。

如果图片数量超过 `server.max_reply_images`，只发前 N 张，并在文本中说明其余文件保存在本地。

QQ transport 会尝试 C2C 图片上传；失败时回退为文本说明。

## MCPManager 在这里的作用

MCP 是外部工具扩展协议。`MCPManager`：

- 读取 `settings.mcp_servers`。
- 支持 stdio 和 HTTP transport。
- 在后台线程中运行 asyncio event loop。
- 并行连接多个 server。
- 发现 MCP tools，并转换成 mybot schema/handler。
- 用 `run_coroutine_threadsafe()` 让同步工具 handler 调异步 MCP。

## 面试讲法

> remote 模块让 QQ 等入口复用同一套本地 agent runtime。transport 只负责平台消息收发，MessageRouter 负责鉴权、session key、远程命令和调用 agent。普通远程消息最终也会进入 `agent_loop()`，执行完成后通过 `ReplyPayload` 返回文本和图片路径。因为 agent 有本机文件和命令能力，所以远程入口必须有 allowed_users、discovery mode 和命令能力边界。

## 常见追问

### 为什么 remote 一定要鉴权？

因为 agent 能执行 shell、读写文件和操作桌面。没有白名单就等于把本机自动化能力暴露给外部用户。

### MCP 为什么用后台线程？

主 agent 工具调用是同步 handler，MCP 是异步协议。后台 event loop 可以桥接两者，而不重构整个 agent loop。

### remote 和 CLI 最大区别是什么？

CLI 是可信本地用户，能力更完整；remote 是非本地入口，必须收敛命令、鉴权，并把结果压缩成 IM 可发送的文本/图片。
