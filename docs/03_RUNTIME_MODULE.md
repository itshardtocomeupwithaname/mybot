# 03 runtime 模块：agent loop 如何把模型和工具串起来

## 在主流程中的位置

`runtime` 是项目最核心的执行层。CLI、remote、eval 最终都会把任务交给 runtime 的 `agent_loop()`。

主流程位置：

```text
Session + Settings + system + tools + client
 -> runtime.agent_loop
 -> stream model response
 -> execute tool_use if any
 -> append tool_result
 -> repeat until final answer
```

## runtime 解决什么问题

模型本身只会生成文本或结构化工具请求。runtime 要负责：

- 准备发给模型的上下文。
- 流式请求模型。
- 保存 assistant 响应。
- 识别 `tool_use`。
- 执行工具。
- 把 `tool_result` 回填给模型。
- 控制请求上限，避免无限循环。
- 处理空响应、中断、工具失败。
- 支持 CLI UI 和远程进度事件。

## 关键文件

| 文件 | 职责 |
| --- | --- |
| `runtime/agent.py` | 主 agent loop 状态机 |
| `runtime/agent_context.py` | 构造 API messages，触发 compaction |
| `runtime/agent_stream.py` | 流式请求模型，输出增量文本，拿最终响应 |
| `runtime/agent_tools.py` | 执行工具块，截断结果，处理 compact |
| `runtime/subagent.py` | 隔离子 agent |
| `runtime/message_router.py` | 远程消息鉴权、会话 key、调用 agent |
| `runtime/message_reply.py` | 提取最后回复、截图路径、工具事件回调 |
| `runtime/remote_commands.py` | 远程 slash command 标准化和处理 |
| `runtime/token_tracker.py` | 统计请求数和 token usage |
| `runtime/tool_ui.py` | CLI 工具执行状态展示 |

## `agent_loop()` 状态机

可以把 `agent_loop()` 理解成：

```text
START
  -> check request limit
  -> call agent_stream
  -> add usage to TokenTracker
  -> append non-empty assistant response
  -> if response empty: retry once or raise
  -> if stop_reason != tool_use: END
  -> execute tool blocks
  -> append tool_result
  -> LOOP
```

最核心的一点：`agent_loop()` 不负责具体工具实现，也不负责 provider 细节。它只管状态转换。

`agent_loop()` 的输入参数可以理解为 runtime 执行一次任务所需的全部上下文：

| 参数 | 含义 |
| --- | --- |
| `session` | 当前会话，里面有历史消息和 metadata。 |
| `settings` | 配置，包括 workdir、state_dir、模型、压缩参数、工具限制等。 |
| `client` | 统一 LLM client，隐藏 Anthropic/OpenAI 差异。 |
| `system` | 本轮 system prompt，CLI 会提前拼好 Plan guidance 等内容。 |
| `tool_handlers` | 工具名到本地 handler 的映射。 |
| `tools` | 发给模型的工具 schema 列表。 |
| `console` | CLI Rich console，可为空；remote/eval 不一定有交互 UI。 |
| `tracker` | token 和请求数统计器。 |
| `tool_event_callback` | 工具开始/结束事件回调，remote 可用它上报进度。 |
| `max_requests` | 最大模型请求数，防止无限 loop。 |

主循环每次迭代做这些事：

1. 检查 `max_requests`。
2. 启动 CLI thinking spinner。
3. 调 `_handle_stream_request()` 请求模型。
4. 停止 spinner。
5. 把 response usage 加到 `TokenTracker`。
6. 如果 response 有内容，把 assistant message 写入 session。
7. 如果 response 为空且不是用户中断，最多重试一次。
8. 如果 `stop_reason != "tool_use"`，说明模型给出最终回答，结束 loop。
9. 如果是 `tool_use`，执行 `_execute_tool_blocks()`。
10. 工具结果作为 user `tool_result` 写回 session。
11. 回到下一轮，让模型基于 tool_result 继续推理。

注意：assistant 的 `tool_use` 会先保存为 assistant message，工具执行结果再保存为下一条 user message。这和 Anthropic 的工具调用对话结构一致，也便于后续转换成 OpenAI `tool_calls` / `role=tool` 格式。

## 上下文准备

`agent_context` 在每次请求模型前做两件事：

1. `micro_compact()`：压缩较早的大型工具结果。
2. `_ensure_context_under_threshold()`：统计 input tokens，超过阈值时触发 auto compaction。

然后通过 `build_api_messages(session, target=...)` 生成当前模型可接受的 request view。

更完整的上下文准备流程是：

```text
_prepare_request_context()
  -> tail_window = session.messages[session.last_consolidated:]
  -> micro_compact(tail_window)
  -> _ensure_context_under_threshold()
       -> build_api_messages()
       -> count_input_tokens(system + tools + api_messages)
       -> if under threshold: return
       -> if over threshold: consolidate_session()
       -> repeat until under threshold or max rounds exhausted
```

这里有几个关键点。

第一，micro compaction 只处理 `last_consolidated` 之后的 tail window。已经被 auto compaction 合并掉的旧消息，不再作为原始消息发送。

第二，auto compaction 判断的是“下一次请求完整上下文 input tokens”，也就是：

```text
system + tools schema + api_messages
```

它不是 UI 中累计 token，也不是只看 `session.messages` 长度。

第三，history path 来自 `settings.state_dir/history/<session>.md`，不是 `workdir/history`。这样运行状态不会污染用户项目目录。

第四，如果超阈值，`consolidate_session()` 会把较旧 head 摘要到 history markdown 和 `consolidated_prefix`，然后推进 `session.last_consolidated`。

## request view 是什么

session 里保存的是原始历史，包括 provider metadata、模型来源、tool_use、tool_result 等。但每次请求当前模型时，不能直接把原始历史无脑发出去。

`build_api_messages()` 做的是生成临时 request view：

```text
session raw messages
  -> add consolidated_prefix if any
  -> keep session.messages[last_consolidated:] recent tail
  -> normalize each message for target model/provider
  -> return api_messages
```

如果已经发生过 compaction，并且存在 `consolidated_prefix`，请求开头会插入：

```text
user: consolidated_prefix rolling summary
assistant: Understood. The messages after this are the recent conversation, preserved verbatim.
recent tail messages...
```

然后 `normalize_messages_for_target()` 会按当前目标模型做 provider policy 转换：

- 同模型或同 profile 时，尽量恢复该模型需要的 provider metadata。
- 跨 provider 时，去掉 foreign metadata，保留通用 role/content。
- 不兼容的 tool/result 结构会降级为文本说明。

这样 session 可以完整保存历史，但请求时只发送当前 provider 能接受的临时视图。

## 流式请求

`agent_stream` 负责：

- 调用 `client.stream_create()`。
- 消费 `stream.text_stream`。
- 根据 `settings.stream_output` 输出增量文本。
- 调用 `stream.get_final_response()` 获取完整 `LLMResponse`。
- 把异常交回主循环处理。

流式输出只是交互体验，最终仍需要完整 response，因为要判断 `stop_reason` 和工具调用。

`_handle_stream_request()` 的完整职责：

1. 调 `_prepare_request_context()` 做 compaction 和 token 检查。
2. 调 `build_api_messages()` 得到当前 request view。
3. 调 `client.stream_create()` 发起流式请求。
4. 调 `_consume_assistant_stream()` 消费增量文本。
5. 最终返回完整 `LLMResponse`。

`_consume_assistant_stream()` 有两个输出层次：

- 交互层：如果 `settings.stream_output=True`，边读 `stream.text_stream` 边打印到 CLI。
- 语义层：最后必须调用 `stream.get_final_response()`，拿完整 blocks、stop_reason、usage、tool_use。

这样做是因为文本流只是 UI，真正驱动状态机的是最终 `LLMResponse`。

### Context limit recovery

如果 provider 报上下文超限，adapter 会统一抛 `ContextLimitError`。`agent_stream` 会做 emergency recovery：

```text
ContextLimitError
  -> reported_cap if available
  -> emergency threshold = max(256, cap - 200)
  -> _prepare_request_context(override_token_threshold=emergency)
  -> rebuild api_messages
  -> retry stream_create
```

如果 emergency compact 后仍然超限，会更激进地截断所有大型 tool_result：

```text
_truncate_all_tool_results(session.messages, max_chars=2000)
```

然后再次 compact 并重试。

这保证了即使用户把 `token_threshold` 设太大，runtime 也能在 API 报错后尽量自救。

## 工具执行闭环

当模型返回 `ToolUseBlock`：

1. `agent_tools` 提取工具名和参数。
2. 从 `tool_handlers` 找到 handler。
3. 触发工具事件回调，让 CLI/remote 展示进度。
4. 执行 handler。
5. 截断过长输出。
6. 把结果包装成 `tool_result`。
7. 追加到 `session.messages`。
8. 下一轮模型请求看到工具结果后继续推理。

这就是 agent 和普通 ChatBot 的本质区别。

`_execute_tool_blocks()` 会遍历 response 里的所有 `ToolUseBlock`。每个工具执行时会经历：

```text
render_tool_start
  -> emit ToolEvent(start)
  -> find handler
  -> execute handler
  -> parse bash approval payload if bash
  -> classify success/error
  -> render_tool_finish
  -> emit ToolEvent(finish)
  -> log_tool_event
  -> append tool_result block
```

工具失败不会默认让 runtime 崩溃，而是变成：

```text
Error: ...
```

然后作为 `tool_result` 回填给模型。这样模型下一轮可以看到失败原因并调整策略。

工具结果写回 session 的格式是：

```json
{
  "role": "user",
  "content": [
    {
      "type": "tool_result",
      "tool_use_id": "...",
      "content": "..."
    }
  ],
  "model": {...}
}
```

工具输出会先经过 `_truncate_tool_result()`，避免一次大日志撑爆后续上下文。

### bash approval

`bash` 工具比较特殊，因为它可能执行高风险命令。

如果 bash handler 返回结构化 payload：

- `bash.authorization_required`：需要用户审批。
- `bash.blocked`：命令被策略阻断。

CLI 场景下，runtime 会用 Rich `Confirm.ask()` 询问用户是否批准。用户批准后，会带 `approval_override=True` 再执行一次 handler。

remote 场景下通常不能直接弹交互确认，所以 runtime 会把 pending approval 写入 session metadata，并返回一段授权请求文本，然后 `stop_agent=True` 暂停当前 agent loop，等待用户远程回复。

如果命令被阻断，runtime 会把 blocked 文案作为错误结果返回，并停止当前 agent。

### compact 工具

模型调用 `compact` 工具时，`agent_tools` 不走普通 handler，而是标记 `manual_compact=True`，先返回一个 `Compressing...` tool_result，然后调用 `_ensure_context_under_threshold()` 做自适应压缩。

注意这里和用户 CLI 输入 `/compact` 不完全一样：

- 用户 `/compact` 是 CLI slash command，强制调用 `consolidate_session()` 压缩一次。
- 模型调用 `compact` 工具，runtime 仍走 `_ensure_context_under_threshold()`，会按阈值判断是否需要压缩。

这样设计是为了让用户主动命令符合直觉，同时模型工具调用仍受自动策略控制。

## 空响应和错误处理

runtime 处理几类常见异常：

| 场景 | 处理方式 |
| --- | --- |
| provider 偶发空 assistant | 非用户中断时重试一次 |
| 用户 Ctrl+C | 不写入空 assistant 历史 |
| 工具执行失败 | 错误字符串作为 tool_result 回填 |
| 工具输出过长 | 截断，避免撑爆上下文 |
| 模型持续 tool loop | `max_requests` 可中断 |
| 上下文超限 | emergency compact 后重试 |
| bash 需要审批 | CLI 询问；remote 写 pending approval 并暂停 |

空响应处理比较重要。有些 provider 偶发返回空 assistant。runtime 不会立刻失败，而是在非用户中断场景下重试一次：

```text
_EMPTY_ASSISTANT_RETRY_LIMIT = 1
```

如果重试后仍为空，才抛 `RuntimeError("provider returned empty assistant response")`。

请求上限通过 `max_requests` 控制。只要 tracker 的 `request_count >= max_requests`，runtime 就抛出：

```text
agent request limit reached (...)
```

这在 eval 和远程场景很重要，可以避免模型无限 tool loop。

## runtime 和 Plan/Build 的关系

Plan/Build 不直接侵入 runtime。

CLI 在调用 `agent_loop()` 之前，会根据 session metadata 拼 system prompt：

```text
base system_prompt(settings)
  + approved_plan_prompt if plan approved
  + active_step_prompt if plan approved
```

runtime 接收到的只是已经拼好的 `system` 字符串。它不知道用户当前是 Plan mode 还是 Build mode，也不理解 plan 的业务含义。

这样做的好处是 runtime 保持通用：

- CLI 可以用 Plan/Build。
- eval strategy 可以直接注入 approved plan。
- remote 可以不用 Plan/Build。
- agent loop 不需要因为计划系统变复杂。

## runtime 和 compaction 的关系

compaction 是 runtime 请求前上下文准备的一部分，但具体逻辑拆在 `agent_context.py` 和 `compaction/` 下。

runtime 关心的是：

- 每次请求前调用 `_prepare_request_context()`。
- 上下文超限时用 emergency threshold 再 compact。
- 工具结果过长时截断。

compaction 关心的是：

- 怎么估算 tokens。
- 怎么压缩旧 tool_result。
- 怎么生成 history markdown。
- 怎么维护 `consolidated_prefix` 和 `last_consolidated`。

这种拆分避免 `agent_loop()` 里混入大量 token 和摘要细节。

## runtime 和 token tracker 的关系

`TokenTracker` 不是上下文控制器，而是 usage 统计器。

每轮模型响应后：

```python
tracker.add(response.usage)
```

它会累计：

- input tokens。
- output tokens。
- request count。
- cost estimate。

这些数据用于 CLI 底部显示和 eval report。自动 compact 不基于 tracker 的累计值，而是基于下一次请求的 input token 估算。

## CLI 和 remote 如何复用 runtime

CLI 和 remote 都调用 `agent_loop()`，区别在入口和回复方式：

- CLI 有 Rich console，支持流式输出和工具状态 UI。
- remote 通常收集最终文本，用 `ReplyPayload` 返回。
- CLI session 可以由用户切换。
- remote session key 基于 transport、private/group、sender/conversation 生成。

eval 也复用 runtime。eval runner 会创建隔离 workspace、构造 settings/session/tools/client，然后调用真实 `agent_loop()`。所以 eval 验证的是同一套执行闭环，而不是 mock 出来的假能力。

## 为什么拆成 agent / context / stream / tools

runtime 没有把所有逻辑塞进一个大函数，而是拆成：

| 文件 | 关注点 |
| --- | --- |
| `agent.py` | 状态机：请求模型、保存响应、判断是否执行工具、循环。 |
| `agent_context.py` | 请求前上下文：message view、compaction、token threshold。 |
| `agent_stream.py` | 模型请求：streaming、Ctrl+C、context limit recovery。 |
| `agent_tools.py` | 工具执行：handler 调用、事件、日志、审批、tool_result。 |

这样主循环可以保持很短，排错时也能快速定位：

- 请求内容不对，看 `agent_context.py`。
- 流式输出或上下文超限，看 `agent_stream.py`。
- 工具执行或 bash 审批，看 `agent_tools.py`。
- 循环停不下来或空响应，看 `agent.py`。

## 面试讲法

> runtime 是整个 agent 的状态机。`agent_loop()` 每轮请求模型，保存 assistant 响应；如果模型返回 `tool_use`，就通过 registry 执行工具，把结果作为 `tool_result` 写回 session，然后继续请求模型。上下文准备、流式请求和工具执行分别拆到 `agent_context`、`agent_stream`、`agent_tools`，所以主循环保持清晰，便于测试和排错。

## 常见追问

### 为什么不把所有逻辑写在 `agent_loop()`？

因为主循环只应该表达状态机。压缩、流式、工具执行、远程回复都拆出去，能降低复杂度，也便于单独测试。

### 工具失败为什么不直接抛异常？

工具失败本身是模型需要看到的环境反馈。把错误作为 `tool_result` 回填，模型下一轮可以调整策略。

### 如果模型一直调用工具怎么办？

通过 request limit 控制，同时工具失败会返回明确错误，prompt 也要求不要盲目重试。
