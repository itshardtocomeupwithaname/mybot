# 00 项目总览：从一次用户请求看懂 mybot

## 先记住一句话

`mybot` 是一个本地优先的 AI Coding Agent runtime。它不是把用户输入转发给模型后返回文本，而是让模型在受限工作区内多轮调用工具、读取结果、继续推理，直到完成真实工程任务。

面试中可以这样开场：

> mybot 的核心是一个本地 agent runtime。用户提出任务后，系统会维护 session，构造 system prompt，调用模型；如果模型返回工具调用，runtime 会执行 shell、文件、搜索、patch、web 等工具，再把工具结果回填给模型继续推理。项目重点解决工具编排、工作区安全、长上下文压缩、会话持久化、Plan/Build 和自动 eval。

## 项目主流程

一次本地 CLI 请求可以按 9 步理解：

1. 用户在 REPL 输入任务。
2. CLI 读取配置，拿到 `Settings`、当前 `Session`、LLM client 和工具 registry。
3. CLI 把用户消息追加到 `session.messages`。
4. `system_prompt(settings)` 生成本轮 system prompt，包含工作区、安全规则、模型信息、skills 和用户画像规则。
5. `agent_loop()` 开始执行本轮 agent 状态机。
6. `agent_context` 先做 micro compaction，再检查 token，必要时触发 auto compaction。
7. `agent_stream` 通过统一 `LLMClient.stream_create()` 请求模型。
8. 如果模型返回 `tool_use`，`agent_tools` 查 registry 执行工具，并把 `tool_result` 写回 session。
9. agent 带着工具结果继续请求模型，直到不再需要工具；最后 session 落盘。

远程 QQ 入口和 eval 入口也复用同一套 runtime，只是入口和验收方式不同。

## 架构图

```text
CLI / QQ / Eval
      |
      v
Settings + Session + Tool Registry + LLM Client
      |
      v
runtime.agent_loop
      |
      +--> agent_context: micro/auto compaction, API messages
      |
      +--> agent_stream: streaming LLM request
      |
      +--> agent_tools: execute tool_use, append tool_result
      |
      +--> sessions: JSONL persistence
      |
      `--> token_tracker / tool UI / reply builder

tools.registry
      |
      +--> shell / filesystem / search / patch / web
      +--> skills / user profile / desktop
      +--> compact / run_subagent
      `--> MCP dynamic tools

eval.runner
      |
      v
isolated workspace -> real agent loop -> checks -> report.json/report.md
```

## 模块分工

| 模块 | 在主流程中的角色 | 关键文件 |
| --- | --- | --- |
| `app` | 准备运行环境：配置、prompt、日志、skills、AGENTS 初始化 | `app/config.py`, `app/prompt.py` |
| `cli` | 本地入口：REPL、slash command、Plan/Build、模型/会话切换 | `cli/commands.py` |
| `runtime` | agent 状态机：请求模型、执行工具、远程路由 | `runtime/agent.py` |
| `tools` | 宿主能力：文件、shell、搜索、patch、web、desktop、skills | `tools/registry.py`, `tools/schemas.py` |
| `llm` | provider 适配：Anthropic / OpenAI-compatible 统一接口 | `llm/adapter.py` |
| `sessions` | 多会话持久化与 request view 构造 | `sessions/manager.py` |
| `compaction` | 长上下文治理：micro / auto / manual | `compaction/` |
| `planning` | Plan/Build 双模式和结构化计划 | `planning/`, `cli/plan_handlers.py` |
| `remote` / `transports` | QQ remote 和 MCP 管理 | `remote/`, `transports/` |
| `eval` | task-based 自动评测 | `eval/`, `eval/suites/` |

## 三条关键数据流

### 消息流

```text
user text
 -> session.messages append user
 -> build_api_messages(session)
 -> LLMResponse
 -> session.messages append assistant
 -> if tool_use: append user tool_result
 -> SessionManager.save(session)
```

### 工具流

```text
LLM returns ToolUseBlock(name, input)
 -> runtime.agent_tools
 -> handlers[name](**input)
 -> tool output string
 -> truncate if needed
 -> tool_result block
 -> next LLM request sees result
```

### 压缩流

```text
session.messages
 -> micro_compact old tool_result
 -> count_input_tokens
 -> if over token_threshold: consolidate_session
 -> history markdown + metadata.consolidated_prefix
 -> request model with summary + recent tail
```

## 为什么这个项目不是 ChatBot wrapper

普通 wrapper 的主链路是：

```text
user -> model -> answer
```

`mybot` 的主链路是：

```text
user -> model -> tool_use -> host executes tool -> tool_result -> model -> ... -> final answer
```

差异在于：

- 它有真实工具执行，不只是生成建议。
- 它有 session 持久化，不是一次性 history。
- 它有工作区边界，不靠 prompt 口头约束。
- 它有 compaction，能处理长任务上下文膨胀。
- 它有 eval checks，能验证任务是否真的完成。

## 面试 30 秒版本

> mybot 是一个 local-first AI Coding Agent runtime。CLI 或 QQ 收到用户任务后，会把消息写入 session，然后由 `agent_loop()` 调用统一 LLM adapter。如果模型返回工具调用，runtime 就在受限 `workdir` 内执行文件、搜索、shell、patch、web 等工具，并把结果回填给模型继续推理。为了解决真实工程任务中的长上下文、安全和可验证性问题，我做了 session JSONL 持久化、micro/auto/manual compaction、Plan/Build 模式和 task-based eval。

## 面试 1 分钟版本

> 这个项目的主线是一次工程任务的执行闭环。入口层负责接收用户输入和管理 session；runtime 是状态机，负责请求模型、保存 assistant 响应、执行工具调用并循环；tools registry 把模型可见的 schema 和本地 handler 对齐；llm adapter 屏蔽 Anthropic 和 OpenAI-compatible 差异；sessions 把对话、工具调用和 metadata 保存成 JSONL；compaction 控制长会话 token；eval 在隔离工作区跑真实 agent loop，并用 checks 验证文件、命令和修改范围。它不是聊天壳，而是一个有状态、可约束、可评测的 agent runtime。
