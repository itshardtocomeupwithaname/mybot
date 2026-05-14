# runtime 模块面试笔记

## 模块定位

`src/mybot/runtime/` 是项目最核心的 agent 运行时，负责把 session、system prompt、LLM client、tools 和 UI/远程事件串成完整的工具调用闭环。

面试中可以把它称为 agent orchestration layer：它不关心具体 provider SDK，也不关心具体 CLI 表现，而是负责编排模型请求、流式输出、工具执行、上下文压缩、subagent 和远程消息路由。

## 关键源码

| 文件 | 作用 |
| --- | --- |
| `src/mybot/runtime/agent.py` | 主 agent loop，处理模型响应、空响应重试、工具调用循环 |
| `src/mybot/runtime/agent_context.py` | 构造 API messages，触发 micro/auto compaction，处理历史摘要前缀 |
| `src/mybot/runtime/agent_stream.py` | 流式请求、thinking 状态、文本增量输出、最终响应获取 |
| `src/mybot/runtime/agent_tools.py` | 执行工具块、截断工具结果、处理 compact 工具、发出工具事件 |
| `src/mybot/runtime/subagent.py` | 独立子 agent，用于隔离探索型任务 |
| `src/mybot/runtime/message_router.py` | 远程消息鉴权、会话 key、调用 agent、组装回复 |
| `src/mybot/runtime/message_reply.py` | 提取最后 assistant 文本、工具事件回调、截图路径提取 |
| `src/mybot/runtime/remote_commands.py` | 远程 slash command 标准化和处理 |
| `src/mybot/runtime/token_tracker.py` | request 数、token usage 和成本统计 |
| `src/mybot/runtime/tool_ui.py` | CLI 工具调用状态展示 |

## agent_loop 核心逻辑

`agent.py` 中的 `agent_loop()` 是主循环：

```python
while True:
    response, interrupted = _handle_stream_request(...)
    tracker.add(response.usage)
    if response.content:
        messages.append(assistant_msg)
    elif not interrupted:
        retry once or raise
    if response.stop_reason != "tool_use":
        return
    _execute_tool_blocks(...)
```

它的职责非常清晰：

1. 向模型发起请求。
2. 把非空 assistant 响应写入会话。
3. 如果模型结束，本轮返回。
4. 如果模型要求工具调用，执行工具并继续循环。
5. 对 provider 偶发空响应做一次重试。

## 工具调用闭环

工具调用不是一次性操作，而是多轮循环：

1. 模型返回 `ToolUseBlock`，`stop_reason == "tool_use"`。
2. `_execute_tool_blocks()` 遍历工具块。
3. 根据工具名从 `tool_handlers` 找到对应 handler。
4. 执行工具并得到字符串结果。
5. 工具结果被包装成 `tool_result` 追加到 `session.messages`。
6. 下一轮请求模型时，模型能看到工具结果并继续推理。

这个闭环是 agent 和普通聊天模型最大的区别。

## 上下文准备

`agent_context.py` 负责在发请求前准备上下文：

- 把 `session.messages` 转成 provider 所需 API messages。
- 把 `session.metadata[consolidated_prefix]` 作为滚动摘要前缀注入。
- 调用 micro compaction 缩短较旧的大型工具结果。
- 调用 token 估算或 provider count_tokens。
- 超过阈值时触发 auto compaction。

这样 `agent_loop()` 可以保持简洁，不需要直接处理压缩细节。

## 流式请求

`agent_stream.py` 使用统一的 `LLMClient.stream_create()`。它消费 `stream.text_stream`，边生成边输出到 Rich console 或远程场景的无 console 模式，最后调用 `get_final_response()` 得到完整 `LLMResponse`。

设计重点：流式输出只是 UI 体验，最终仍要拿到完整 response 写入历史并判断工具调用。

## 远程消息路由

`MessageRouter` 把 QQ 等远程消息转换成和 CLI 类似的 agent 调用：

- `inspect()` 做鉴权、群聊 mention 检查、openid discovery。
- `make_session_key()` 把 transport、private/group、sender/conversation 组合成稳定 session key。
- `handle_message()` 追加用户消息、调用 agent、保存 session、提取回复。
- `extract_screenshot_paths()` 能把工具结果中的截图路径作为附件回传。

这让本地 REPL 和远程 IM 共用同一套 agent runtime。

## subagent

`subagent.py` 提供隔离子任务能力。主 agent 可以通过 `run_subagent` 把探索型任务交给子 agent，避免大量搜索和读取结果污染主会话。子 agent 通常不暴露会修改主线程状态的工具，适合代码调研、日志分析等场景。

## 设计亮点

- 主循环很小，复杂逻辑拆到 context、stream、tools，便于测试和维护。
- 空 assistant 响应区分用户中断和 provider 异常，避免错误写入空历史。
- 工具事件回调支持远程进度消息，例如工具开始和结束通知。
- `message_router` 让远程入口复用本地 agent 能力，而不是另写一套逻辑。

## 面试讲法

> runtime 模块是 agent 的大脑和调度器。`agent_loop()` 每轮调用 LLM 流式接口，拿到文本或工具调用。如果是文本就写入 session 并结束；如果是工具调用，就通过 registry 执行工具，把结果作为 `tool_result` 追加回历史，然后继续请求模型。为了控制长会话，发请求前会通过 context 层做工具结果压缩和自动摘要；为了支持 QQ 等远程入口，message router 会把远程消息映射成 session key，然后复用同一套 agent loop。

## 常见追问

### 为什么 agent_loop 不直接写所有逻辑？

因为主循环最重要的是状态机：请求模型、保存响应、判断工具、执行工具、继续循环。上下文准备、流式处理和工具执行拆出去后，主循环更容易理解和测试。

### 如果模型一直调用工具怎么办？

本地 CLI 和 eval 可通过 `max_requests` 和 `TokenTracker` 控制请求上限。工具失败也会返回错误结果给模型，prompt 要求不要盲目重试。

### 空 assistant 响应为什么要处理？

实际 provider 可能偶发返回空内容。如果直接写入历史，OpenAI-compatible 下一轮可能因为 assistant content 为空报 400。现在逻辑会重试一次，仍为空才报错，用户中断场景不写空历史。

## `agent_loop()` 状态机逐行理解

可以把 `agent_loop()` 理解成一个小型状态机：

```text
START
  -> CHECK request limit
  -> START thinking UI
  -> STREAM request to LLM
  -> STOP thinking UI
  -> RECORD usage
  -> APPEND assistant response if non-empty
  -> IF empty and not interrupted: retry once or raise
  -> IF stop_reason != tool_use: END
  -> EXECUTE tools
  -> LOOP
```

每个分支都有明确目的：

- request limit 防止 eval 或异常模型无限循环。
- thinking UI 让用户知道请求仍在进行。
- response usage 进入 token tracker。
- 非空响应才写历史，避免非法 assistant message。
- `tool_use` 分支进入工具执行，否则本轮自然结束。

## `_handle_stream_request()` 的职责边界

流式处理经常容易和主循环耦合。项目将它拆到 `agent_stream.py`，职责包括：

- 调用 `_prepare_request_context()` 得到发给模型的 messages。
- 调用 `client.stream_create()`。
- 消费 `stream.text_stream`。
- 根据 `settings.stream_output` 输出增量文本。
- 调用 `stream.get_final_response()` 获得完整 response。
- 清理 stream。

它不负责执行工具，也不直接保存 session。这样流式 UI 和 agent 状态机分离。

## `_execute_tool_blocks()` 的职责边界

工具执行层处理的是“模型已经请求工具”之后的宿主工作：

1. 找出 response 中所有 `ToolUseBlock`。
2. 根据 name 找 handler。
3. 触发 tool event callback，支持 CLI/remote 展示进度。
4. 执行 handler。
5. 截断过长工具结果，避免撑爆上下文。
6. 将 `tool_result` 写回 session。
7. 如果工具是 `compact`，执行手动压缩。

这层不调用模型。它只负责把工具请求变成工具结果。

## MessageRouter 与 CLI 的复用关系

CLI 和远程入口最终都调用 `agent_loop()`，区别在于：

- CLI 有 Rich console，可流式显示文本和工具状态。
- 远程没有 console，通常收集最终文本后一次回复。
- CLI session key 可以是随机 uuid 或用户选择。
- 远程 session key 基于 transport 和 sender/conversation 稳定生成。

这体现了 runtime 的复用价值：不同入口只负责适配消息和回复，核心 agent 能力一致。

## ToolEvent 设计

工具事件用于把内部工具执行过程暴露给 UI 或远程用户。比如远程配置 `tool_event_mode=start_and_finish` 时，可以在工具开始和结束时发送进度消息。

这是用户体验层面的优化：长工具调用如果没有反馈，远程用户会以为机器人卡住。

## token tracker 的作用

`TokenTracker` 不是 agent 决策核心，但对工程可观测性很重要：

- 记录 request_count。
- 累计 input/output tokens。
- 在 provider usage 缺失时显示 unavailable，而不是误报 0。
- eval 中可用于请求预算限制。

## 异常场景总结

| 场景 | runtime 处理 |
| --- | --- |
| provider 返回空 assistant | 非中断场景重试一次，仍为空则报错 |
| 用户 Ctrl+C 中断 | 不写空 assistant 历史 |
| 工具返回超长内容 | 工具层截断结果 |
| 远程 agent 报错 | router 保存当前 session 后抛出，调用方处理 |
| 模型持续 tool loop | request limit 可中断 |

## 面试 30 秒版本

> runtime 是 agent 状态机。`agent_loop()` 发起流式 LLM 请求，保存 assistant 响应；如果模型返回 `tool_use`，就执行工具、写入 `tool_result`，再继续请求模型，直到模型结束。上下文准备、流式处理和工具执行分别拆到独立文件，保证主循环足够清晰。

## 面试 1 分钟版本

> runtime 的核心是 `agent_loop()`。它每轮先检查请求预算，调用 stream 层请求模型，并把 usage 交给 token tracker。如果响应有内容，就写入 session；如果 provider 返回空响应，会区分用户中断和异常空包，并做一次重试。然后根据 `stop_reason` 判断是否需要执行工具。工具执行由 `agent_tools` 完成，会查 registry、执行 handler、截断结果、触发工具事件并把 tool_result 写回 session。CLI 和 QQ 远程入口最终都复用这套 loop。

## 深挖追问：如何避免主循环复杂化

可以回答：

> 我把主循环限制在状态转换上：请求模型、保存响应、判断工具、执行工具、循环。上下文压缩放在 agent_context，流式输出放在 agent_stream，工具执行放在 agent_tools。这样每个文件职责单一，测试和排错都更容易。
