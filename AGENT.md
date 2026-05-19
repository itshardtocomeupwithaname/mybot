# AGENT.md

## 项目简介

MyBot 现在是一个本地运行的 Python 智能体宿主，既支持原有的交互式 CLI，也支持通过 QQ 官方机器人单聊远程发消息控制本机。

当前能力可以概括为两类：

- **对话与工具智能体**：基于 Anthropic / OpenAI 兼容接口，支持工具调用、会话持久化、上下文压缩、MCP、Skills、Steering。
- **远程消息入口**：支持 `mybot serve` 启动 QQ 官方 botpy WebSocket 服务，把 QQ C2C/私聊消息映射到本地 agent 会话。

## 当前已落地的功能

### 1. CLI 与会话

- `mybot`：进入本地 Rich REPL。
- `mybot init`：交互式写入模型档案（`api_type / model_id / api_key / base_url`）。
- `/model`：进入 REPL 后查看、切换或新增模型档案。
- `mybot serve`：启动远程消息服务，当前只支持 QQ 官方机器人单聊，平台由 `config.json` 中 `server.transport` 决定。
- 多会话持久化：`state_dir/sessions/*.jsonl`
- 历史摘要：`state_dir/history/*.md`

### 2. Agent 主流程

`src/mybot/runtime/agent.py:agent_loop()` 是核心执行循环：

1. 对上下文做 micro compaction
2. 估算 token，必要时 auto compaction
3. 调用模型流式生成
4. 如果模型触发 `tool_use`，执行工具并续写

### 3. 上下文压缩

- `micro`：旧 `tool_result` 占位或截断
- `auto`：超 token 阈值时归并历史并写入 `state_dir/history/`
- `manual`：通过 `compact` 工具触发

### 4. 远程 QQ 服务

当前远程入口实现：

- 传输层：`src/mybot/transports/qq.py`
- 服务入口：`src/mybot/remote/service.py`
- 单条消息路由：`src/mybot/runtime/message_router.py`
- 回复组装：`src/mybot/runtime/message_reply.py`

行为特点：

- 只支持 `server.transport == "qq"`
- 使用 QQ 官方 `qq-botpy` SDK 的 WebSocket 长连接
- 当前 transport 为 QQ 官方 botpy WebSocket，主要处理 C2C/私聊文本消息
- `allowed_users` 为空时进入 openid discovery 模式，会返回 sender openid 方便配置，但不会执行远程指令
- MessageRouter 负责鉴权、session key 生成、远程 slash command 和 agent 调用
- 远程回复支持文本和图片路径结构化返回；具体是否上传图片取决于 transport 能力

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
- `press_keys`
- `scroll`
- `click`
- `screenshot`
- `crop_screenshot`
- `ocr_screenshot`
- `locate_text`
- `click_text`

其中：

- `screenshot` 支持全屏或窗口截图，保存到 `workdir/artifacts/screenshots/`
- `type_text`：ASCII 走键盘输入，非 ASCII 走剪贴板粘贴
- `focus_window` 支持按 `window_id` 或 `title_contains` 定位窗口

### 6. 远程截图返回

- 远程回复链路已支持“文本 + 图片”结构化返回
- `screenshot` 工具的结果会被 `message_router` 自动识别
- QQ 通道会尽量通过 C2C 文件上传发送图片；失败时回退为文本说明图片保存在本地
- 默认最多发送 `server.max_reply_images` 张，当前默认值为 `5`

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

- 支持 stdio / HTTP MCP，管理器在 `src/mybot/remote/mcp_manager.py`
- 支持工作区 skills 与内置 skills
- 启动时同步 bundled skills 和 steering 模板；运行时按需读取工作区中的 `AGENTS.md`，并通过专用工具维护全局 `~/.mybot/USER.md`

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
- 默认工作区：启动 `mybot` 时的当前目录
- 默认项目状态目录：`~/.mybot/projects/<project-id>`

远程服务相关关键配置：

```json
{
  "server": {
    "enabled": true,
    "transport": "qq",
    "remote_safe_mode": true,
    "max_reply_images": 5
  },
  "transports": {
    "qq": {
      "enabled": true,
      "app_id": "...",
      "secret": "...",
      "allowed_users": ["..."]
    }
  }
}
```

## 关键模块

- `src/mybot/cli/commands.py`：本地 CLI、`run-task` 与 `serve` 命令入口
- `src/mybot/remote/service.py`：远程服务启动与 transport 选择
- `src/mybot/runtime/agent.py`：主 agent loop、工具调度、压缩触发
- `src/mybot/app/config.py`：配置加载、默认配置补齐
- `src/mybot/app/prompt.py`：system prompt 构造
- `src/mybot/sessions/manager.py`：会话 JSONL 持久化
- `src/mybot/runtime/message_router.py`：外部消息 -> session -> agent -> 结构化回复
- `src/mybot/runtime/message_reply.py`：回复文本和截图路径提取
- `src/mybot/transports/qq.py`：QQ 官方机器人单聊接入与回消息
- `src/mybot/tools/registry.py`：工具 handler 注册中心
- `src/mybot/tools/schemas.py`：工具 schema 声明
- `src/mybot/tools/desktop/windows.py`：Windows 桌面工具实现
- `src/mybot/runtime/subagent.py`：子任务 agent 管理
- `src/mybot/compaction/`：token 估算、micro/auto/manual compaction

## 重要约束与现状

- 文件系统工具始终限制在 `workdir` 内，禁止 `..` 越界
- 后台 shell 在 Windows 使用 `DETACHED_PROCESS`
- 远程入口当前内置 QQ transport；其他 IM 平台尚未实现
- 桌面工具当前只支持 Windows
- QQ 通道支持文本回复，并会尽量上传图片附件；失败时保留本地路径提示
- 当前仓库没有完整 CI，但本地测试已覆盖核心行为

## 当前测试现状

已覆盖：

- 配置递归补齐
- CLI help / serve help
- agent 基础回复与工具循环
- session 持久化
- compaction
- MCP manager
- QQ transport
- message router / dispatcher
- Windows desktop 工具核心逻辑

## 对 agent 的建议

- 优先做小而正确的修改，避免无必要重构
- 修改前先阅读相关模块，尤其是 `agent.py`、`config.py`、`tools/`、`service.py`、`message_router.py`、`message_dispatcher.py`
- 代码变更优先走 `glob` / `grep` -> `read_file` -> `apply_patch`
- 若涉及远程消息、QQ 回复、截图提示，优先检查：
  - `src/mybot/remote/service.py`
  - `src/mybot/runtime/message_router.py`
  - `src/mybot/runtime/message_reply.py`
  - `src/mybot/transports/qq.py`
- 若涉及桌面工具，优先检查：
  - `src/mybot/tools/desktop/api.py`
  - `src/mybot/tools/desktop/windows.py`
- 若涉及提示词、技能或工作区行为，额外检查 `src/mybot/app/prompt.py`、`src/mybot/app/skills_loader.py`、`src/mybot/app/steering_sync.py` 与 `src/mybot/templates/`
