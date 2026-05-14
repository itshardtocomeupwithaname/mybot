# compaction 模块面试笔记

## 模块定位

`src/mybot/compaction/` 负责长会话上下文压缩。coding agent 的历史里包含大量工具结果、日志、文件内容和多轮推理，如果每轮都原样发送，很快会超出上下文窗口或造成高 token 成本。

面试中可以说：compaction 模块解决的是 agent 长任务中的上下文预算问题。它不是简单截断历史，而是在保留关键任务状态的前提下压缩旧工具结果和旧对话。

## 关键源码

| 文件 | 作用 |
| --- | --- |
| `src/mybot/compaction/micro.py` | Layer 1：压缩较早的大型 `tool_result`，保留最近结果原文 |
| `src/mybot/compaction/estimate.py` | token 统计，优先 provider count_tokens，失败时本地估算 |
| `src/mybot/compaction/auto.py` | Layer 2/3：把旧消息摘要写入 history md，并更新 session cursor |
| `src/mybot/runtime/agent_context.py` | 发请求前调用 compaction 逻辑 |

## 三层压缩策略

### Micro compaction

每轮请求前运行，目标是压缩较早的大型工具结果。例如之前读过很长文件或命令输出，旧结果会被替换成短占位符，最近 `keep_recent` 条工具结果仍保留原文。

价值：便宜、快速、不需要再次调用模型。

### Auto compaction

当 token 统计超过 `token_threshold` 时触发。它会把较旧消息 head 交给模型生成摘要，追加到：

```text
state_dir/history/<session>.md
```

然后把摘要写入 `session.metadata[consolidated_prefix]`，并推进 `session.last_consolidated`。

价值：把长历史变成可读摘要，保留任务连续性。

### Manual compaction

模型可以调用 `compact` 工具，或者用户用 `/compact` 手动触发。底层和 auto 使用同一套摘要流程。

价值：当模型意识到上下文太长或任务阶段切换时，可以主动整理历史。

## auto.py 核心流程

`consolidate_session()` 的主要步骤：

1. 从 `session.messages[session.last_consolidated:]` 取未压缩窗口。
2. `_split_head_tail()` 将窗口分成待摘要 head 和保留原文 tail。
3. `_summarize_conversation_segment()` 调用 LLM 生成 Markdown 摘要。
4. `append_markdown_section()` 把摘要追加到 history 文件。
5. 更新 `metadata[consolidated_prefix]`。
6. 推进 `session.last_consolidated += len(head)`。

## 为什么保留 tail

最近几轮消息通常包含当前任务状态、刚读到的文件、刚失败的测试输出。如果全部摘要掉，模型容易丢失细节。`tail_messages` 保留最近原文，旧历史才摘要。

`_split_head_tail()` 还有一个细节：如果 tail 第一条不是 user，会从 head 中并入更早消息，避免压缩后出现不合理的对话顺序。

## token 估算

`estimate.py` 优先调用 provider 的 `count_tokens()`。但很多 OpenAI-compatible provider 不支持这个接口，所以需要 fallback：

- 英文约 4 字符/token。
- 中文约 1.5 字符/token。
- system、tools、messages 都纳入估算。

面试可以强调：本地估算不是为了计费级精度，而是为了在 provider 能力不完整时仍保留上下文预算信号。

## 和其他模块的交互

- `runtime.agent_context` 在每轮请求前调用 compaction。
- `sessions.Session` 存储 `last_consolidated` 和 `consolidated_prefix`。
- `llm.LLMClient` 提供 `create()` 摘要和 `count_tokens()` 统计。
- CLI `/compact` 复用 `_prepare_request_context()` 手动触发。

## 设计亮点

- 分层压缩：先做无模型成本的 micro，再在必要时做模型摘要。
- 摘要 append-only 写入 Markdown，便于人工审计。
- rolling prefix 放入 metadata，后续请求能继续看到关键上下文。
- 不简单截断，避免丢失任务决策、文件路径和约束。

## 面试讲法

> coding agent 最大的问题之一是历史增长很快，尤其是工具输出。我做了三层压缩：micro compaction 每轮把较早的大型工具结果替换成占位符；auto compaction 在 token 超阈值时把较老对话摘要到 history markdown，并把 rolling summary 放入 session metadata；manual compaction 允许用户或模型主动触发。同一轮请求仍保留最近 tail 原文，避免丢当前任务细节。

## 常见追问

### 为什么不直接保留最近 N 条？

简单滑窗会丢掉早期的重要约束、设计决策和文件路径。摘要能保留关键语义，tail 保留当前细节，比纯截断更适合工程任务。

### 摘要会不会引入错误？

会有风险，所以摘要只用于较早历史，最近上下文仍保留原文。摘要也写入 Markdown 文件，方便审计和排查。

### 为什么 micro compaction 不调用模型？

它是低成本快速优化，目标是处理最常见的 token 浪费：旧工具结果太长。只有超过阈值才需要更昂贵的模型摘要。

## `consolidate_session()` 更细流程

`consolidate_session()` 的关键不是“总结一下”，而是维护可恢复的压缩状态。

更细流程：

1. 根据 `session.last_consolidated` 找到尚未摘要的窗口。
2. 使用 `_split_head_tail(window, tail_messages)` 分出 head 和 tail。
3. 如果没有可摘要 head，直接返回 False。
4. 计算绝对消息索引 `abs_start` 和 `abs_end`。
5. 将 head 序列化为 JSON，并按 `max_chars` 截断。
6. 调用 `client.create()` 生成 Markdown 摘要。
7. 用 `append_markdown_section()` 追加到 history 文件。
8. 把摘要片段追加到 `metadata[consolidated_prefix]`。
9. 如果 rolling prefix 超过上限，从左侧截断。
10. 更新 `session.last_consolidated`。

这里的重点是：磁盘 history 和 session metadata 都会更新。前者供人审计，后者供后续模型请求继续看到摘要。

## `_split_head_tail()` 为什么要调整 tail 起点

对话消息需要保持合理顺序。如果保留的 tail 第一条是 assistant，压缩后上下文可能变成：

```text
summary prefix
assistant: ...
user: ...
```

这会让多轮对话语义变奇怪，因为 assistant 好像在没有最近 user 输入的情况下突然发话。

所以 `_split_head_tail()` 会在 tail 第一条不是 user 时，从 head 往前移动消息到 tail，直到 tail 以 user 开头。

## rolling summary 与 history md 的区别

| 存储位置 | 用途 |
| --- | --- |
| `state_dir/history/<session>.md` | 完整 append-only 压缩日志，供人工查看和审计 |
| `session.metadata[consolidated_prefix]` | 后续请求直接注入模型的滚动摘要 |

为什么不每次都读完整 history md？

- history 可能越来越长。
- 每轮读取完整文件会重新引入 token 膨胀。
- rolling prefix 可以限制最大长度，只保留最近重要摘要。

## token_threshold 的设计

`token_threshold` 控制何时触发 auto compaction。它不是模型最大上下文，而是“提前整理”的阈值。

阈值太低：频繁摘要，成本高，可能过早丢细节。

阈值太高：接近模型窗口才压缩，容易请求失败或摘要输入过大。

当前项目通过配置暴露这个值，方便不同模型上下文窗口差异化调整。

## compaction 和工具结果截断的关系

两者不是重复，而是不同阶段：

- 工具结果截断发生在工具执行后，控制单次 tool_result 最大大小。
- micro compaction 每轮压缩较早的大型 tool_result。
- auto compaction 在整体上下文过大时摘要旧消息。

这是从局部到全局的多层防线。

## 面试 30 秒版本

> compaction 模块解决长会话 token 膨胀。micro 每轮压缩旧工具结果；auto 在 token 超阈值时把旧消息摘要到 history markdown，并把 rolling summary 写入 session metadata；manual 允许用户或模型主动触发。它比简单截断更能保留早期约束和任务决策。

## 面试 1 分钟版本

> `consolidate_session()` 会从 `last_consolidated` 后取未摘要窗口，切成待摘要 head 和保留原文 tail。head 被序列化后交给 LLM 生成 Markdown 摘要，追加到 `state_dir/history/<session>.md`，同时写入 `session.metadata[consolidated_prefix]` 作为后续请求的滚动摘要。tail 保留最近原文，避免丢失当前任务细节。token 统计优先用 provider count_tokens，不支持时用本地估算 fallback。

## 深挖追问：摘要错误怎么办

可以回答：

> 摘要确实可能损失信息，所以设计上只摘要较早历史，最近 tail 仍保留原文；摘要也 append 到 Markdown 文件中，可以人工审计。后续还可以做更强的检索式 history 引用，而不是完全依赖 rolling summary。
