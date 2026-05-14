# cli 模块面试笔记

## 模块定位

`src/mybot/cli/` 是本地用户入口，负责 Typer 命令、Rich REPL、slash command、配置向导、Plan/Build 模式、session 切换、模型切换和远程服务启动。

面试中可以说：CLI 模块不是简单 input/output，而是 agent 产品体验层，负责把用户交互转换成 runtime 能消费的 session、settings、tools 和 agent loop 调用。

## 关键源码

| 文件 | 作用 |
| --- | --- |
| `src/mybot/cli/commands.py` | Typer 主命令、REPL 主循环、slash command 处理、模型切换、MCP 状态、serve 入口 |
| `src/mybot/cli/config_wizard.py` | `mybot init` 交互式配置模型档案 |
| `src/mybot/cli/slash_commands.py` | `/help`、`/status` 等帮助文本和状态格式化 |
| `src/mybot/cli/session_handlers.py` | `/session`、`/new` 等会话切换逻辑 |
| `src/mybot/cli/plan_handlers.py` | Plan/Build 模式切换、计划生成、批准、清空和推进 |
| `src/mybot/cli/_console.py` | Rich console 单例 |
| `src/mybot/cli/__main__.py` | `python -m mybot.cli` 入口 |

## REPL 启动流程

`commands.py` 的 `_run_repl(cfg_path)` 是主入口，核心流程：

1. `ensure_config_file(cfg_path)` 确保配置文件存在。
2. `credentials_configured()` 检查当前模型档案是否完整。
3. 如果缺配置且是交互终端，运行 `run_interactive_config()`。
4. `load_settings()` 加载配置，创建 `workdir` 和 `state_dir`。
5. 同步 steering 模板和 bundled skills。
6. `setup_logging()` 初始化日志。
7. 根据配置启动 `MCPManager`。
8. 创建 LLM client、tool registry、SessionManager、TokenTracker。
9. 进入 REPL 循环，处理 slash command 或调用 `agent_loop()`。

## Slash command 设计

CLI 支持本地专属命令：

- `/help`：展示当前模式可用命令。
- `/status`：显示模型、会话、配置等状态。
- `/init`：创建或刷新 `AGENTS.md`。
- `/mcp`：查看 MCP server 状态和工具。
- `/compact`：手动触发会话压缩。
- `/model`：查看、添加或切换模型档案。
- `/session`、`/new`：会话管理。
- `/plan`、`/build`、`/clear-plan`：Plan/Build 模式。

这里有一个重要边界：`format_slash_help(mode="cli")` 和远程模式帮助不同，避免远程用户看到本地才支持的命令。

## 模型切换流程

`/model` 对应 `_handle_slash_model()`：

1. 读取配置文件并列出模型档案表格。
2. 用户输入序号时，更新 `active_model` 并写回配置。
3. 调用 `_reload_model_runtime()`。
4. 重新加载 `Settings`。
5. 重建 LLM client、tool handlers、tools、TokenTracker。

面试可以强调：切换模型不是只改字符串，因为 client、工具注册、token tracker 都依赖当前模型配置，必须整体刷新运行时对象。

## Plan/Build 交互

CLI 的输入前缀会显示当前模式：

- `BUILD`：默认执行模式，可以调用工具、改代码、运行测试。
- `PLAN`：只生成计划，不执行修改。

Plan mode 的设计价值：复杂工程任务可以先拆解和确认，降低 agent 直接动手带来的误改风险。批准计划后，build 模式会把计划注入 system prompt，作为执行指南。

## 异常恢复

REPL 调用 `agent_loop()` 时会捕获异常。如果本轮 agent 失败，CLI 会回滚刚追加的 user message，避免失败请求污染会话历史。这体现了产品层面的容错：单轮失败不应该打崩整个 REPL。

## 和其他模块的交互

- 使用 `app.config` 加载 `Settings`。
- 使用 `llm.client.create_llm_client()` 创建模型 client。
- 使用 `tools.definitions.build_tool_registry()` 创建工具。
- 使用 `sessions.SessionManager` 管理当前对话。
- 使用 `runtime.agent.agent_loop()` 执行主循环。
- 使用 `remote.service.run_service()` 启动远程服务。
- 使用 `remote.mcp_manager.MCPManager` 连接外部 MCP 工具。

## 设计亮点

- Typer 负责命令声明，Rich 负责终端体验。
- 首次配置向导降低 onboarding 成本。
- slash command 和普通聊天共存，但处理顺序清晰。
- 本地 CLI 和远程命令帮助隔离，避免能力边界误导。
- 运行中模型切换会完整刷新运行时依赖。

## 面试讲法

> CLI 模块承担了本地产品入口的职责。它启动时会加载配置、同步技能、连接 MCP、创建 LLM client 和工具注册表，然后维护一个 REPL 循环。用户输入如果是 slash command，就走本地命令处理；否则会追加到当前 session，调用 agent loop。比较有工程价值的是 `/model` 和 Plan/Build：模型切换会重建 client、tools 和 token tracker，Plan 模式则把复杂任务拆成先规划再执行的交互流程。

## 常见追问

### 为什么要有 slash command？

因为有些操作不是自然语言任务，而是 runtime 控制命令，例如切模型、切会话、查看 MCP、手动 compact。slash command 能提供明确、可预测的控制入口。

### 为什么 agent 异常要回滚 user message？

如果模型请求失败还把用户消息留在历史里，下次请求会带着一条没有 assistant 回复的失败上下文，可能造成语义混乱。回滚能让用户重试时更干净。

### 为什么 Plan/Build 放在 CLI 而不是 agent loop？

因为它主要是交互模式和用户确认流程，不应该污染主 agent loop。agent loop 保持稳定地处理“消息 -> 模型 -> 工具 -> 结果”闭环。

## `_run_repl()` 更详细启动链路

`_run_repl(cfg_path)` 是理解本地运行的最好入口。可以按“启动前准备 -> runtime 对象创建 -> 输入循环”三段理解。

启动前准备：

1. 确保配置文件存在。
2. 如果凭证未配置，交互式运行配置向导。
3. 加载 `Settings`。
4. 创建 `workdir` 和 `state_dir`。
5. 同步 steering 模板和 bundled skills。
6. 初始化 logging。

runtime 对象创建：

1. 如果配置了 MCP，启动 `MCPManager`。
2. 创建 LLM client。
3. 调用 `build_tool_registry()` 得到 handlers 和 tools。
4. 创建 `SessionManager`。
5. 创建当前 session 和 `TokenTracker`。

输入循环：

1. 读取用户输入。
2. 优先判断 slash command。
3. Plan mode 下可能生成计划而不是执行。
4. Build mode 下追加用户消息并调用 `agent_loop()`。
5. 保存 session。

## slash command 分发顺序

CLI slash command 的分发设计重点是“控制命令优先于模型”。例如用户输入 `/status` 时，不应该发给模型理解，而是由 CLI 直接处理。

常见处理顺序：

```text
raw user input
  -> /help?
  -> /status?
  -> /init?
  -> /mcp?
  -> /compact?
  -> /model?
  -> /session or /new?
  -> /plan /build /clear-plan?
  -> normal agent message
```

这样的好处：

- runtime 控制命令不会污染自然语言会话。
- 响应更稳定，不依赖模型理解。
- 本地命令和远程命令可以分开维护能力边界。

## 模型切换为什么要重建多个对象

`_reload_model_runtime()` 会重新创建：

- `Settings`
- LLM client
- tool handlers
- tools schema
- `TokenTracker`

原因：

- client 依赖 API key、base URL、api_type。
- tools 中的 subagent manager 持有 client。
- MCP 合并后的工具列表可能和当前 runtime 绑定。
- token tracker 要按当前模型重新统计。

所以 `/model` 不是“把模型名变量改掉”，而是一次局部 runtime reload。

## Plan/Build 状态如何放入 session

Plan/Build 的状态不放在全局变量里，而是放在当前 session metadata 中。这样不同 session 可以有不同计划状态，切换会话时不会互相污染。

常见 metadata key：

- 当前模式。
- 当前计划内容。
- 计划状态，例如 draft、approved、consumed。
- 当前执行到的 step index。

这是一个可面试表达的设计点：交互状态和会话绑定，而不是绑定进程。

## CLI 异常恢复详细说明

当用户消息已经 append 进 `session.messages`，但 `agent_loop()` 因网络、provider 或工具错误失败时，CLI 会检查尾部消息是否正是本轮 user message，如果是就 pop 掉。

这样避免两类问题：

- 下次重试时历史里多了一条没有 assistant 回复的失败用户消息。
- session 保存后长期污染后续上下文。

这个逻辑体现了 transaction 思路：本轮 agent 成功才提交本轮用户消息和 assistant/tool 结果。

## 面试 30 秒版本

> CLI 模块是本地产品入口，负责启动配置、创建 LLM client、工具注册表、MCP manager、SessionManager，然后进入 Rich REPL。输入优先按 slash command 处理，比如 `/model`、`/session`、`/compact`，否则追加到当前 session 并调用 `agent_loop()`。它还支持 Plan/Build 模式，plan 只生成方案，build 才真正执行工具。

## 面试 1 分钟版本

> `_run_repl()` 启动时会确保 config 存在，必要时运行配置向导，然后加载 Settings，创建 workdir/state_dir，启动 MCP，构建 LLM client 和工具注册表。REPL 中 slash command 由 CLI 直接处理，避免发给模型。例如 `/model` 会更新 active_model，并重建 settings、client、tools 和 token tracker。普通用户消息则写入 session 后进入 runtime agent loop。为了鲁棒性，如果本轮 agent 报错，会回滚刚追加的用户消息，避免失败上下文污染 session。

## 深挖追问：为什么 CLI 要承担这么多状态管理

可以回答：

> CLI 是本地交互产品层，它需要管理用户可见状态，比如当前 session、当前模型、当前 plan mode、MCP 状态。这些不是 LLM 推理逻辑，所以不放进 agent loop。agent loop 保持纯粹地处理模型和工具闭环，CLI 负责把正确的 session、settings、tools 传进去。
