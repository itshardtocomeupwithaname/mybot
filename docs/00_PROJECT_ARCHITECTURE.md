# 项目总览与架构面试笔记

## 模块定位

`mybot` 是一个 local-first 的 AI coding agent，不只是模型 API 的命令行封装。它把用户输入、会话历史、工具调用、上下文压缩、远程消息、MCP 扩展和自动评测组织成一套可运行、可约束、可测试的 agent runtime。

面试中可以把它介绍成：一个面向真实工程任务的本地 coding agent，支持在受限工作区内读写代码、运行命令、调用搜索和网页工具，并通过会话持久化、上下文压缩、Plan/Build 双模式和 task-based eval 提升长期任务执行能力。

## 核心源码入口

| 方向        | 关键文件                                                                                              | 作用                                         |
| --------- | ------------------------------------------------------------------------------------------------- | ------------------------------------------ |
| CLI 入口    | `src/mybot/cli/commands.py`                                                                       | Typer 命令、Rich REPL、slash command、模型切换、服务启动 |
| Agent 主循环 | `src/mybot/runtime/agent.py`                                                                      | 模型请求、流式输出、工具调用循环、空响应重试                     |
| Prompt/配置 | `src/mybot/app/config.py`、`src/mybot/app/prompt.py`                                               | 配置加载、模型档案、system prompt 组装                 |
| 工具系统      | `src/mybot/tools/registry.py`、`src/mybot/tools/schemas.py`                                        | 工具 schema 和 handler 注册                     |
| LLM 适配    | `src/mybot/llm/adapter.py`、`src/mybot/llm/openai_adapter.py`、`src/mybot/llm/anthropic_adapter.py` | 统一不同 provider 的请求/响应格式                     |
| 会话        | `src/mybot/sessions/manager.py`                                                                   | 多会话 JSONL 持久化、标题、历史恢复                      |
| 压缩        | `src/mybot/compaction/auto.py`、`src/mybot/compaction/micro.py`、`src/mybot/compaction/estimate.py` | 长会话上下文控制                                   |
| 规划        | `src/mybot/planning/`、`src/mybot/cli/plan_handlers.py`                                            | Plan/Build 双模式、结构化计划、进度推进                  |
| 远程        | `src/mybot/runtime/message_router.py`、`src/mybot/transports/qq.py`、`src/mybot/remote/service.py`  | QQ 等远程消息入口                                 |
| Eval      | `src/mybot/eval/`、`eval/suites/`                                                                  | task-based 评测框架                            |

## 一次请求的主流程

1. 用户在 CLI REPL 或远程 transport 中输入消息。
2. CLI/Router 找到当前 `Session`，把用户消息追加到 `session.messages`。
3. 通过 `system_prompt(settings, mcp_tools=...)` 构造本轮 system prompt。
4. `agent_loop()` 进入主循环，先准备上下文，必要时触发 micro/auto compaction。
5. LLM adapter 发起流式请求，统一返回 `LLMResponse`。
6. 如果模型返回普通文本，本轮结束并保存 session。
7. 如果模型返回 `tool_use`，runtime 执行对应工具，把 `tool_result` 作为 user 消息追加回历史。
8. agent 带着新工具结果再次请求模型，直到 `stop_reason != "tool_use"`。
9. 会话落盘到 `state_dir/sessions/*.jsonl`，压缩摘要落到 `state_dir/history/*.md`。

## 架构图

```text
User / QQ Transport
        |
        v
CLI / MessageRouter
        |
        v
SessionManager ---- state_dir/sessions/*.jsonl
        |
        v
Agent Loop
        |
        +--> Context / Compaction ---- state_dir/history/*.md
        |
        +--> Tool Registry ---- shell / filesystem / search / web / patch / desktop / MCP
        |
        +--> LLM Adapter ---- Anthropic / OpenAI-compatible
        |
        `--> TokenTracker / Tool UI / Reply Builder

Eval Runner
        |
        v
Isolated workspace -> Agent execution -> Checks -> report.json/report.md
```

## 设计亮点

- Local-first：工作区、会话、日志、历史摘要都在本地状态目录中，可审计、可恢复。
- 统一 LLM 抽象：上层 agent 不直接依赖 Anthropic 或 OpenAI SDK，而是面向 `LLMClient`、`LLMResponse`、`TextBlock`、`ToolUseBlock` 编程。
- 工具沙箱：文件读写、搜索、补丁和 shell 都围绕 `workdir` 工作，路径工具拒绝 `..` 越界。
- 长会话治理：通过 micro/auto/manual 三层 compaction 控制工具输出和历史膨胀。
- Plan/Build 分离：规划模式只出方案，执行模式才调用工具改代码，适合复杂任务前先讨论。
- 可评测：内置 eval runner，把 agent 是否完成任务转化为文件检查、命令检查和修改范围检查。

## 面试讲法

可以这样开场：

> 我做的是一个本地优先的 AI coding agent。它不是简单调用模型接口，而是实现了一套 agent runtime：CLI 接收用户任务后，会维护 session 历史，构造 system prompt，通过统一 LLM adapter 发起流式请求；当模型返回工具调用时，runtime 会在受限 workdir 内执行 shell、文件、搜索、patch 等工具，再把结果回填给模型继续推理。为了解决真实 coding agent 常见的长会话 token 膨胀，我做了多层上下文压缩；为了验证它不是 demo，我还做了 task-based eval runner，用隔离工作区和自动 checks 来评估工程任务完成度。

## 常见追问

### 为什么说它不是简单 ChatBot？

因为项目核心在运行时编排：工具调用闭环、路径安全、会话持久化、上下文压缩、远程 transport、MCP 扩展和自动评测。这些都是工程系统能力，而不只是聊天能力。

### 一次工具调用如何完成？

模型返回 `ToolUseBlock`，`agent_loop()` 检查 `response.stop_reason == "tool_use"`，然后 `_execute_tool_blocks()` 根据工具名从 registry 找 handler 执行，再把结果写成 `tool_result` 追加到 session，进入下一次模型请求。

### 项目最大的工程难点是什么？

可以重点讲三个：不同 LLM provider 格式统一、长会话上下文压缩、工具调用安全边界。它们都不是单次 API 请求能解决的问题，需要运行时状态管理和异常兜底。

## 可改进方向

- 更细粒度权限控制，例如按工具类别、远程用户、目录范围配置权限。
- 更完善的 observability，例如每轮请求 trace、工具耗时、token 成本趋势图。
- Eval 任务继续扩展到更多语言、框架和真实 bug 修复场景。
- 远程 transport 增加更多 IM 平台和 Web UI。

## 更详细的数据流与控制流

从代码角度看，项目里同时存在两类“流”：数据流和控制流。

数据流关注消息和状态如何移动：

1. 用户文本进入 CLI 或 remote transport。
2. 文本被追加到 `Session.messages`。
3. `build_api_messages(session)` 将 session 历史转换成 LLM API messages。
4. LLM 返回 `LLMResponse`，其中可能包含 `TextBlock` 或 `ToolUseBlock`。
5. assistant 响应写回 `Session.messages`。
6. 如果有工具调用，工具结果也以 user/tool_result 形式写回 `Session.messages`。
7. `SessionManager.save(session)` 将消息和 metadata 落盘到 JSONL。

控制流关注谁调用谁：

```text
cli.commands._run_repl
  -> create_llm_client
  -> build_tool_registry
  -> SessionManager.get_or_create
  -> runtime.agent.agent_loop
       -> agent_context._prepare_request_context
       -> agent_stream._handle_stream_request
       -> agent_tools._execute_tool_blocks
       -> loop until end_turn
  -> SessionManager.save
```

这条控制流体现了项目的核心分层：CLI 只负责交互和生命周期，runtime 负责 agent 状态机，tools 负责具体能力，llm 负责 provider 适配，sessions 负责持久化。

## 关键对象如何贯穿全局

### Settings

`Settings` 来自 `app.config`，是运行时配置快照。它被传给几乎所有核心模块：

- `system_prompt(settings)` 读取模型、workdir、state_dir、server 配置。
- `create_llm_client(settings)` 选择具体 provider adapter。
- `build_tool_registry(settings, client)` 注入 workdir、state_dir、web search 配置。
- `agent_loop(..., settings=...)` 根据 token 阈值、stream_output 等控制行为。

### Session

`Session` 是 agent 对话状态载体。它不只保存消息，还保存 `metadata` 和 `last_consolidated`。这使 Plan/Build、上下文压缩、远程会话恢复都能共用同一个状态模型。

### Tool Registry

工具注册表把模型可见的 schema 和宿主可执行的 handler 对齐。模型只知道工具名和参数，runtime 通过 handler 执行真实操作。

### LLMClient

`LLMClient` 是 provider 边界。runtime 只调用 `stream_create()`、`create()`、`count_tokens()`，不直接依赖 Anthropic/OpenAI SDK。

## 模块依赖方向

项目整体依赖方向比较清晰：

```text
cli / remote
    -> app / sessions / tools / llm / runtime

runtime
    -> app.config / llm.adapter / tools.definitions / sessions / compaction

tools
    -> app.config / runtime.subagent / low-level tool implementations

llm
    -> provider SDKs

eval
    -> app / llm / runtime / tools / sessions
```

需要注意：`eval` 虽然是独立评测路径，但它刻意复用正常 agent runtime，而不是写一套 mock 流程。这保证 eval 测到的是实际产品路径。

## 面试 30 秒版本

> 这是一个本地优先的 AI coding agent。我实现了 CLI 和 QQ 远程入口，用户任务会进入 session，然后由 agent loop 调用统一 LLM adapter。如果模型返回工具调用，runtime 会在受限 workdir 内执行文件、搜索、shell、patch、web 等工具，再把结果回填给模型继续推理。为了支持真实工程任务，我还做了会话持久化、长会话压缩、Plan/Build 模式、多模型适配和 task-based eval。

## 面试 1 分钟版本

> 项目架构上分成入口层、运行时层、工具层、模型适配层、状态层和评测层。CLI/remote 负责接收用户输入和管理交互；runtime 的 `agent_loop()` 是核心状态机，负责流式请求模型、保存 assistant 响应、执行工具调用并循环；tools registry 把模型可见的工具 schema 和本地 handler 对齐，并通过 workdir 做安全边界；llm 模块把 Anthropic 和 OpenAI-compatible 统一成 `LLMClient`；sessions 用 JSONL 持久化多会话；compaction 解决长会话 token 膨胀；eval 在隔离工作区用自动 checks 验证 agent 是否真的完成工程任务。

## 深挖追问：为什么这样分层

如果面试官问为什么不把逻辑都写在一个 CLI 里，可以这样回答：

> agent 项目很容易变成一个大循环，但这样不利于扩展和测试。我把用户交互、agent 状态机、工具执行、provider 适配、会话持久化拆开。这样 CLI 和 QQ 远程可以复用同一套 runtime；新增 provider 只需要实现 LLM adapter；新增工具只需要补 schema 和 handler；eval 也能复用真实 agent loop 做端到端验证。

## 深挖追问：如何证明不是 prompt demo

可以这样回答：

> 我不只靠 prompt 让模型“看起来会做事”，而是在宿主侧实现了工具注册、路径边界、会话存储、上下文压缩和 eval checks。比如是否修改了不允许的文件、smoke test 是否通过，这些不是模型自称完成，而是 eval runner 实际检查出来的。
