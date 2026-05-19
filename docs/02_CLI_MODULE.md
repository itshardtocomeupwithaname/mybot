# 02 cli 模块：本地用户如何进入 agent runtime

## 在主流程中的位置

CLI 是本地产品入口。它不负责具体推理，也不直接实现工具能力，而是把用户输入转换成 runtime 可以执行的 session、settings、tools 和 agent loop 调用。

主流程位置：

```text
user input in REPL
 -> cli parses slash command or normal message
 -> append to current Session
 -> call runtime.agent_loop
 -> save Session
```

## CLI 负责什么

- 启动 `mybot` REPL。
- 首次配置模型档案。
- 处理 `/help`、`/status`、`/model`、`/session`、`/compact`、`/init` 等 slash command。
- 管理 Plan/Build 模式。
- 管理当前 session。
- 创建 LLM client、tool registry、MCP manager、TokenTracker。
- 调用 `agent_loop()` 执行普通用户任务。
- 启动 `mybot serve` 远程服务。
- 提供 `run-task` headless 入口用于 benchmark。

## 关键文件

| 文件 | 职责 |
| --- | --- |
| `src/mybot/cli/commands.py` | Typer 命令、REPL 主循环、run-task、serve |
| `src/mybot/cli/config_wizard.py` | `mybot init` 交互式模型配置 |
| `src/mybot/cli/slash_commands.py` | `/help`、`/status`、`/mcp` 文案格式化 |
| `src/mybot/cli/session_handlers.py` | `/session`、`/new` 会话管理 |
| `src/mybot/cli/plan_handlers.py` | Plan/Build 模式切换、计划生成和批准 |
| `src/mybot/cli/_console.py` | Rich console 单例 |

## REPL 启动流程

`_run_repl()` 可以分成三段：

### 启动前准备

1. 确保 config 文件存在。
2. 如果模型档案不完整，交互式运行配置向导。
3. 加载 `Settings`。
4. 创建 `workdir` 和 `state_dir`。
5. 同步 steering 模板和 bundled skills。
6. 初始化日志。

### runtime 对象创建

1. 根据 settings 创建 LLM client。
2. 如果配置了 MCP，启动 `MCPManager`。
3. 调用 `build_tool_registry()` 得到工具 handlers 和 schema。
4. 创建 `SessionManager` 和当前 session。
5. 创建 `TokenTracker`。

### 输入循环

1. 读取用户输入。
2. 如果是 slash command，由 CLI 直接处理。
3. 如果处于 plan mode，生成计划，不改代码。
4. 如果是普通 build 消息，追加到 session 并调用 `agent_loop()`。
5. 保存 session。

## Slash command 为什么在 CLI 层

slash command 是 runtime 控制命令，不应该交给模型猜。例如：

- `/status` 显示当前模型、session、remote、MCP 状态。
- `/model` 切换模型档案。
- `/session` 切换会话。
- `/compact` 手动触发压缩。
- `/plan` 和 `/build` 切换模式。

这些命令必须稳定、可预测，所以由 CLI 直接处理。

## `/model` 切换为什么要重建 runtime

切模型不是只改一个字符串。`_reload_model_runtime()` 会重新创建：

- `Settings`
- LLM client
- tool handlers
- tools schema
- `TokenTracker`

原因：

- client 依赖 API key、base URL、api_type。
- `run_subagent` 持有 client。
- tools 列表可能合并 MCP 工具。
- token tracker 要按当前模型统计。

## Plan/Build 在 CLI 中如何工作

Plan/Build 是用户交互模式，不侵入 `agent_loop()`。

- `plan`：只生成方案，保存到 session metadata，状态是 draft。
- `/build` 或 Tab：批准计划，切回 build。
- `build`：把已批准计划注入 system prompt，执行真实工具调用。

这样主 agent loop 仍然只处理“消息 -> 模型 -> 工具 -> 结果”的稳定闭环。

## 异常恢复

如果用户消息已经追加到 session，但 `agent_loop()` 因 provider、网络或工具异常失败，CLI 会回滚本轮 user message，避免 session 中留下没有 assistant 回复的失败上下文。

这相当于一次轻量 transaction：本轮 agent 成功才提交本轮对话状态。

## 面试讲法

> CLI 模块是本地入口层。它启动时加载 Settings、创建 LLM client、工具 registry、SessionManager 和 TokenTracker，然后进入 Rich REPL。用户输入如果是 slash command，就由 CLI 直接处理；如果是普通任务，就写入当前 session 并调用 runtime 的 `agent_loop()`。Plan/Build、模型切换和会话切换都放在 CLI 层，是为了让主 agent loop 保持纯粹的模型工具状态机。

## 常见追问

### 为什么 slash command 不交给模型？

因为这些是确定性的运行时控制命令。让模型理解 `/status` 或 `/model` 会不稳定，也会污染自然语言会话。

### 为什么 Plan/Build 不放进 runtime？

因为 Plan/Build 是交互策略和用户确认流程。runtime 应该只关心模型响应、工具执行和状态循环。

### CLI 和 remote 最大区别是什么？

CLI 是可信本地用户，有 Rich UI、流式输出和更多本地命令；remote 必须做鉴权、能力收敛和消息格式适配。
