# 07 compaction 模块：长会话为什么不会无限膨胀

## 在主流程中的位置

compaction 在每次请求模型前执行，位于 runtime 的上下文准备阶段。

主流程位置：

```text
session.messages
 -> micro_compact old tool_result
 -> count_input_tokens
 -> if over token_threshold: auto compact
 -> request LLM
```

## 这个模块解决什么问题

coding agent 的历史增长很快，因为会保存：

- 用户消息。
- assistant 回复。
- 工具调用。
- 工具结果。
- 文件内容。
- 测试日志。
- 错误堆栈。

如果每轮都原样发送，会导致：

- token 成本越来越高。
- 请求越来越慢。
- 可能超过模型上下文窗口。
- 模型注意力被旧日志污染。

compaction 的目标不是“尽量删历史”，而是“保留任务语义，压缩低价值细节”。

## 关键文件

| 文件 | 职责 |
| --- | --- |
| `compaction/micro.py` | 替换较早大型 tool_result |
| `compaction/auto.py` | 摘要旧消息，写 history 和 rolling prefix |
| `compaction/estimate.py` | token 统计，provider count_tokens 或本地估算 |
| `runtime/agent_context.py` | 每轮请求前调用 compaction |

## 三层压缩策略

### 1. Micro compaction

每轮请求前执行，不调用模型。

它做两件事：

- 只保留最近 `keep_recent` 个 tool_result 原文。
- 更早且超过 `min_replace_len` 的 tool_result 替换成 `[Previous: used xxx]`。
- 最近 tool_result 如果超过 `tool_result_max_chars`，也会截断。

注意：`keep_recent=3` 不代表 agent 只能看到最近 3 个工具调用，而是只保留最近 3 个工具结果的完整原文。更早的工具调用结构还在，只是结果内容被压缩成占位符。

### 2. Auto compaction

当 input tokens 超过 `token_threshold` 时触发。

流程：

1. 取 `session.messages[session.last_consolidated:]`。
2. 按 `summarize_tail_messages` 分出 head 和 tail。
3. head 交给模型生成摘要。
4. tail 保留原文。
5. 摘要写入 `state_dir/history/<session>.md`。
6. 摘要追加到 `session.metadata[consolidated_prefix]`。
7. 推进 `session.last_consolidated`。

## history 是怎么产生的

压缩 history 不是原始对话逐字备份，而是模型生成的摘要日志。

生成路径：

```text
settings.state_dir/history/<safe_session_key>.md
```

生成过程：

1. runtime 在请求模型前调用 `_prepare_request_context()`。
2. `_prepare_request_context()` 先做 micro compaction，再构造本轮完整请求上下文。
3. `count_input_tokens()` 统计 `system + tools + api_messages` 的 input tokens。
4. 如果超过 `token_threshold`，进入 `_ensure_context_under_threshold()`。
5. `_ensure_context_under_threshold()` 调 `consolidate_session()`。
6. `consolidate_session()` 取 `session.messages[session.last_consolidated:]` 作为 active window。
7. active window 被拆成 `head` 和 `tail`。
8. `head` 是较旧消息，会被发给模型生成 Markdown 摘要。
9. `tail` 是最近消息，继续保留在 session 中，后续请求仍原文发送。
10. 摘要通过 `append_markdown_section()` 追加到 history markdown。
11. 同一段摘要也追加到 `session.metadata[consolidated_prefix]`。
12. `session.last_consolidated += len(head)`，表示这些旧消息已经被摘要覆盖。

history 文件每次追加一个 section，格式大致是：

```markdown
# Consolidated session history

_Appended by mybot when context is compacted._

## Consolidation (2026-05-19 20:30)

<!-- messages_abs_0_15 -->

Messages index range: 0..15
- What was accomplished...
- Key decisions...
- Current state...
```

`messages_abs_0_15` 是被摘要的原始 session message 下标范围，方便人工追踪是哪一段历史被合并了。

生成 history 摘要时，`_summarize_conversation_segment()` 使用的是一次普通 LLM `create()` 调用，`system=""`，用户消息就是下面这个 prompt 拼上被摘要的 `conversation_text`：

```text
The following JSON is an EARLIER segment of a coding-agent conversation. More recent turns remain in the active session tail and will be sent verbatim to you after this consolidation.
This summary will be appended to the session HISTORY file for long-term reference.
HISTORY path: {hist_ref}
Produce Markdown-friendly output (short heading optional, bullet lists OK) suitable for append-only logs; keep entity names and file paths literal when important.
Your first line MUST be exactly: Messages index range: {abs_start}..{abs_end} (indices in the full session message list, 0-based, end inclusive).
Then summarize for continuity. Include: 1) What was accomplished, 2) State leading up to the omitted recent turns, 3) Key decisions and constraints. Be concise but preserve critical details.

{conversation_text}
```

其中：

- `{hist_ref}` 是 history markdown 的绝对路径。
- `{abs_start}` 和 `{abs_end}` 是本次被摘要的原始 message 下标范围。
- `{conversation_text}` 是 `head` 消息序列化后的 JSON；如果超过 `summarize_max_chars`，只取末尾 `summarize_max_chars` 个字符。

这个提示词大概在告诉模型：

- 下面这段 JSON 是更早的 agent 对话片段，不是当前完整上下文。
- 最近几轮对话不会被摘要，会继续作为 tail 原文发送，所以摘要不要假装覆盖全部历史。
- 这段摘要会追加到 session 的 history markdown，目的是长期参考和人工审计。
- 输出要适合 Markdown，实体名、文件路径、命令、约束等关键信息要保留原文。
- 第一行必须写 `Messages index range: start..end`，方便把摘要和原始 session message 范围对应起来。
- 摘要重点是延续后续任务，而不是文学性总结。
- 必须覆盖三类信息：已经完成了什么、进入最近 tail 前的状态、关键决策和约束。
- 要简洁，但不能丢关键细节。

### 3. Manual compaction

用户可以用 `/compact`，模型也可以调用 `compact` 工具。

两者触发语义不同：

- 用户输入 `/compact`：强制调用 `consolidate_session()` 压缩一次，不受 `token_threshold` 限制。
- 模型调用 `compact` 工具：走 `_ensure_context_under_threshold()`，仍按自动压缩阈值判断。

适合任务阶段切换时主动整理上下文。

## agent 何时会看 history

agent 默认不会主动打开 `state_dir/history/<session>.md` 文件来读完整 history。

压缩后的历史进入模型上下文靠的是 `session.metadata[consolidated_prefix]`：

1. 每次 `consolidate_session()` 生成摘要后，会把摘要追加到 `consolidated_prefix`。
2. 后续每次请求模型时，`build_api_messages()` 会检查 `consolidated_prefix`。
3. 如果存在，它会把 rolling summary 插入到 API messages 的最前面。
4. 模型看到的是这个 rolling summary，加上最近未压缩的 tail 原文。

也就是说：

- `history/<session>.md` 是 append-only 审计文件，主要给人看，也方便后续扩展检索式 history。
- `consolidated_prefix` 是真正自动喂给模型的压缩上下文。
- `last_consolidated` 决定哪些旧消息不再作为原始消息发送，而由 `consolidated_prefix` 代表。

如果用户明确让 agent 查看 history 文件，agent 可以通过文件工具读取它；否则普通请求不会自动读取 markdown 文件本身。

后续请求实际看到的上下文形态是：

```text
system prompt
tools schema
consolidated_prefix summary
assistant acknowledgement marker
session.messages[last_consolidated:] recent tail
current user message
```

## consolidated_prefix 是什么

`consolidated_prefix` 是保存在 `session.metadata` 里的滚动压缩摘要：

```python
session.metadata["consolidated_prefix"]
```

它的作用是替代已经被 compact 掉的旧消息，让模型后续还能知道前面发生过什么。

它不是完整 history，也不是 system prompt。

三者关系：

| 名称 | 存储位置 | 内容 | 是否默认进模型上下文 |
| --- | --- | --- | --- |
| 原始消息 | `session.messages` | 用户、assistant、tool_use、tool_result 原文 | 只有 `last_consolidated` 之后的 tail 会进上下文 |
| history markdown | `state_dir/history/<session>.md` | 每次 compact 生成的摘要 section | 不会默认读取，主要给人审计 |
| `consolidated_prefix` | `session.metadata` | 受长度限制的 rolling summary | 会自动插入 API messages 前面 |

compact 后的关系可以理解为：

```text
session.messages[0:last_consolidated]
  -> 已被摘要
  -> 由 consolidated_prefix 代表

session.messages[last_consolidated:]
  -> recent tail
  -> 后续请求仍原文发送
```

`consolidated_prefix` 的生成过程：

1. `consolidate_session()` 把 active window 拆成 `head` 和 `tail`。
2. `head` 交给模型生成摘要。
3. 摘要 append 到 `state_dir/history/<session>.md`。
4. 同一段摘要 append 到 `session.metadata[consolidated_prefix]`。
5. `session.last_consolidated` 前进，表示这些旧消息不再原文发送。

后续请求时，`build_api_messages()` 会把它作为普通 message 插到消息列表最前面：

```python
prefix = session.metadata.get(METADATA_CONSOLIDATED_PREFIX)
if prefix:
    messages.append({"role": "user", "content": str(prefix)})
    messages.append({
        "role": "assistant",
        "content": "Understood. The messages after this are the recent conversation, preserved verbatim.",
    })
messages.extend(session.messages[session.last_consolidated:])
```

所以模型看到的是：

```text
user: consolidated_prefix rolling summary
assistant: Understood...recent conversation...
recent tail 原文消息
```

它不放在 system prompt 里，因为 system prompt 应该放稳定规则、工具规范和运行环境；压缩摘要是动态会话内容，作为 message 更符合语义，也避免污染系统规则。

### 为什么 consolidated_prefix 不是完整 history

原因有三个：

1. 它保存的是摘要，不是原始 message 原文。
2. 它有 `consolidated_prefix_max_chars` 长度上限。
3. 超过上限后会从左侧截断，只保留较新的摘要尾部。

代码逻辑：

```python
if len(new_prefix) > prefix_max_chars:
    new_prefix = new_prefix[-prefix_max_chars:]
```

如果 `consolidated_prefix` 无限保存完整 history，它每次请求都会重新发给模型，最终仍然会导致 token 膨胀、请求变慢、成本升高和上下文超限。

因此设计上分成两层：

- `state_dir/history/<session>.md`：长期保存每次压缩摘要，主要给人看和审计。
- `consolidated_prefix`：短期可用 rolling summary，默认进入模型上下文，但受长度预算控制。

## 关键参数怎么理解

| 参数 | 作用 |
| --- | --- |
| `tool_result_max_chars` | 单个工具结果最大字符数 |
| `keep_recent` | 最近多少个工具结果保留完整原文 |
| `min_replace_len` | 旧工具结果超过多长才替换 |
| `token_threshold` | 超过多少 input tokens 触发 auto compaction |
| `summarize_max_chars` | 摘要旧历史时最多给模型多少字符 |
| `summarize_tail_messages` | 最近多少条消息保留原文 |
| `consolidated_prefix_max_chars` | rolling summary 最大长度 |
| `consolidate_min_tail_messages` | tail 自适应缩小时的下限 |
| `consolidate_max_rounds` | 最多压缩轮数，防死循环 |

GPT-5.5 1M 上下文下的实验推荐值：

```json
{
  "token_threshold": 300000,
  "keep_recent": 3,
  "min_replace_len": 100,
  "summarize_max_chars": 50000,
  "summarize_tail_messages": 6,
  "consolidated_prefix_max_chars": 80000,
  "consolidate_min_tail_messages": 1,
  "consolidate_max_rounds": 32,
  "tool_result_max_chars": 20000
}
```

## 为什么不直接保留最近 N 条

简单滑窗会丢掉早期重要信息，例如：

- 用户最初约束。
- 不允许修改的文件。
- 之前失败过的方案。
- 已经做过的设计决策。

compaction 用摘要保留早期语义，用 tail 保留当前细节，比纯截断更适合工程任务。

## 如何验证 compaction 是否有效

看三类证据：

1. 日志：搜索 `context over threshold`、`History consolidation appended`。
2. `state_dir/history/<session>.md`：检查摘要是否保留目标、约束、文件、测试结果。
3. eval report：看成功率、input tokens、request_count、是否重复工具调用。

## 面试讲法

> compaction 模块解决长会话 token 膨胀。我做了三层：micro 每轮压缩旧工具结果，不调用模型；auto 在 token 超阈值时把旧消息摘要到 history markdown，并把 rolling summary 放入 session metadata；manual 允许用户或模型主动 compact。它不是简单截断，而是保留早期关键语义和最近原文 tail。

## 常见追问

### `keep_recent=3` 会不会看不到前面工具？

不会。它只是不保留更早 tool_result 的完整原文，旧工具调用结构仍在，并且后续摘要也会保留任务状态。

### 摘要会不会错？

会有风险，所以只摘要较早历史，最近 tail 保留原文；摘要也写入 Markdown，方便人工审计。

### 为什么先 micro 再 auto？

micro 不需要模型调用，成本低，先处理最常见的旧工具输出膨胀；整体仍超阈值时才用更贵的 auto 摘要。
