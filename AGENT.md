# AGENT.md

## 项目简介

MyBot 现在是一个本地运行的 Python 智能体宿主，既支持原有的交互式 CLI，也支持通过钉钉机器人远程发消息控制本机。

当前能力可以概括为两类：

- **对话与工具智能体**：基于 Anthropic / OpenAI 兼容接口，支持工具调用、会话持久化、上下文压缩、MCP、Skills、Steering。
- **远程消息入口**：支持 `mybot serve` 启动钉钉 Stream 服务，把手机消息映射到本地 agent 会话。

## 当前已落地的功能

### 1. CLI 与会话

- `mybot`：进入本地 Rich REPL。
- `mybot init`：交互式写入 `provider / model_id / api_key / base_url`。
- `mybot serve`：启动远程消息服务，当前只支持钉钉 Stream，平台由 `config.json` 中 `server.transport` 决定。
- 多会话持久化：`workdir/sessions/*.jsonl`
- 历史摘要：`workdir/history/*.md`

### 2. Agent 主流程

`src/mybot/agent.py:agent_loop()` 仍是核心执行循环：

1. 对上下文做 micro compaction
2. 估算 token，必要时 auto compaction
3. 调用模型流式生成
4. 如果模型触发 `tool_use`，执行工具并续写

### 3. 上下文压缩

- `micro`：旧 `tool_result` 占位或截断
- `auto`：超 token 阈值时归并历史并写入 `workdir/history/`
- `manual`：通过 `compact` 工具触发

### 4. 远程钉钉服务

当前远程入口实现：

- 传输层：`src/mybot/transports/dingtalk.py`
- 服务入口：`src/mybot/service.py`
- 单条消息路由：`src/mybot/message_router.py`
- 并发/排队：`src/mybot/message_dispatcher.py`

行为特点：

- 只支持 `server.transport == "dingtalk"`
- 只支持 `mode == "stream"`
- `allowed_users` 不能为空，否则服务拒绝启动
- `require_at` 默认 `true`，群聊需 `@机器人` 才处理
- 同一 session：**一个队列 + 一个 worker**，严格 FIFO
- 不同 session：可并行
- 第一条消息会先回复：`mybot 正在思考...`
- 队列中的后续消息会先回复：`已收到，当前会话还有任务在处理中...`

### 5. Windows 桌面工具

当前已实现 **Windows-only** 桌面工具，代码在：

- `src/mybot/tools/desktop/api.py`
- `src/mybot/tools/desktop/windows.py`

已注册工具：

- `open_app`
- `open_url`
- `list_windows`
- `focus_window`
- `type_text`
- `screenshot`

其中：

- `screenshot` 当前支持全屏截图，保存到 `workdir/artifacts/screenshots/`
- `type_text`：ASCII 走键盘输入，非 ASCII 走剪贴板粘贴
- `focus_window` 支持按 `window_id` 或 `title_contains` 定位窗口

### 6. 钉钉图片返回

- 远程回复链路已支持“文本 + 图片”结构化返回
- `screenshot` 工具的结果会被 `message_router` 自动识别
- 本轮生成的截图会尝试跟随最终回复返回给钉钉
- 默认最多发送 `server.max_reply_images` 张，当前默认值为 `5`

注意：

- 当前钉钉图片回传走的是 **互动卡片/图片卡片** 路径，不是普通聊天图片消息
- 因此图片可以显示，但体验上**不像普通图片消息那样天然支持点击放大**

### 7. 现有通用工具

原有完整工具集仍保留：

- `bash`
- `read_file`
- `write_file`
- `replace_in_file`
- `apply_patch`
- `glob`
- `grep`
- `web_search`
- `web_fetch`
- `compact`
- `run_subagent`
- MCP 动态工具

### 8. MCP / Skills / Steering

- 支持 stdio / HTTP MCP，管理器在 `src/mybot/mcp_manager.py`
- 支持工作区 skills 与内置 skills
- 启动时同步并读取 `SOUL.md / AGENTS.md / TOOLS.md / USER.md`

## 安装与启动

推荐：

```bash
conda create -n mybot python=3.11 -y
conda activate mybot
python -m pip install -U pip
python -m pip install -e . --no-build-isolation
```

说明：

- 某些环境下 `pip install -e .` 可能因为 build isolation 重新联网拉 `setuptools` 而失败
- 当前仓库建议优先使用：`python -m pip install -e . --no-build-isolation`

常用命令：

```bash
mybot
mybot init
mybot serve
python -m mybot.cli
```

## 配置重点

- 默认配置文件：`~/.mybot/config.json`
- 默认工作区：`~/.mybot/workspace`

远程服务相关关键配置：

```json
{
  "server": {
    "enabled": true,
    "transport": "dingtalk",
    "remote_safe_mode": true,
    "max_reply_images": 5
  },
  "transports": {
    "dingtalk": {
      "enabled": true,
      "mode": "stream",
      "client_id": "...",
      "client_secret": "...",
      "robot_code": "...",
      "allowed_users": ["..."],
      "require_at": true
    }
  }
}
```

## 关键模块

- `src/mybot/cli.py`：本地 CLI 与 `serve` 命令入口
- `src/mybot/service.py`：远程服务启动与 transport 选择
- `src/mybot/agent.py`：主 agent loop、工具调度、压缩触发
- `src/mybot/config.py`：配置加载、system prompt、默认配置补齐
- `src/mybot/session.py`：会话 JSONL 持久化
- `src/mybot/message_router.py`：外部消息 -> session -> agent -> 结构化回复
- `src/mybot/message_dispatcher.py`：每个 session 一个队列 + 一个 worker
- `src/mybot/transports/dingtalk.py`：钉钉 Stream 接入与回消息
- `src/mybot/tools/definitions.py`：工具 schema 与 handler 注册中心
- `src/mybot/tools/desktop/windows.py`：Windows 桌面工具实现
- `src/mybot/subagent.py`：子任务 agent 管理
- `src/mybot/compaction/`：token 估算、micro/auto/manual compaction

## 重要约束与现状

- 文件系统工具始终限制在 `workdir` 内，禁止 `..` 越界
- 后台 shell 在 Windows 使用 `DETACHED_PROCESS`
- 远程入口当前只支持钉钉，不支持 QQ / 企业微信 / Telegram
- 桌面工具当前只支持 Windows
- 截图回传当前走钉钉卡片通道，体验不是普通图片消息
- 当前仓库没有完整 CI，但本地测试已覆盖核心行为

## 当前测试现状

已覆盖：

- 配置递归补齐
- CLI help / serve help
- agent 基础回复与工具循环
- session 持久化
- compaction
- MCP manager
- 钉钉 transport
- message router / dispatcher
- Windows desktop 工具核心逻辑

## 对 agent 的建议

- 优先做小而正确的修改，避免无必要重构
- 修改前先阅读相关模块，尤其是 `agent.py`、`config.py`、`tools/`、`service.py`、`message_router.py`、`message_dispatcher.py`
- 代码变更优先走 `glob` / `grep` -> `read_file` -> `apply_patch`
- 若涉及远程消息、钉钉回复、截图回传，优先检查：
  - `src/mybot/service.py`
  - `src/mybot/message_router.py`
  - `src/mybot/message_dispatcher.py`
  - `src/mybot/transports/dingtalk.py`
- 若涉及桌面工具，优先检查：
  - `src/mybot/tools/desktop/api.py`
  - `src/mybot/tools/desktop/windows.py`
- 若涉及提示词、技能或工作区行为，额外检查 `skills_loader.py`、`steering_sync.py` 与 `src/mybot/templates/`
