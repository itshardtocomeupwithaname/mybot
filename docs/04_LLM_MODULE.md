# llm 模块面试笔记

## 模块定位

`src/mybot/llm/` 是模型接入抽象层，负责把 Anthropic 和 OpenAI-compatible 的差异封装起来，让 runtime 只面对统一的 `LLMClient`、`LLMResponse`、`TextBlock` 和 `ToolUseBlock`。

面试中可以说：LLM 模块解决的是 provider 适配问题。agent runtime 不应该到处判断 Anthropic/OpenAI 的消息格式、工具格式、usage 字段和流式协议，因此这里设计了统一接口和具体 adapter。

## 关键源码

| 文件 | 作用 |
| --- | --- |
| `src/mybot/llm/adapter.py` | 统一数据结构、`LLMClient` 抽象、限流重试工具 |
| `src/mybot/llm/anthropic_adapter.py` | Anthropic Messages API 适配 |
| `src/mybot/llm/openai_adapter.py` | OpenAI-compatible API 适配，含工具调用格式转换和 usage 提取 |
| `src/mybot/llm/client.py` | 根据 `settings.api_type` 创建具体 client |
| `src/mybot/llm/model_ref.py` | 记录消息来源模型，用于模型切换时隔离专属字段 |

## 统一数据结构

`adapter.py` 中定义了运行时使用的统一类型：

```python
@dataclass
class TextBlock:
    text: str

@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict

@dataclass
class TokenUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None

@dataclass
class LLMResponse:
    content: list[TextBlock | ToolUseBlock]
    stop_reason: str
    usage: TokenUsage
    reasoning_content: str | None = None
```

设计价值：agent loop 只需要判断 `response.stop_reason` 和遍历 `response.content`，不关心底层 SDK 原始对象。

## LLMClient 抽象

`LLMClient` 定义三个核心方法：

- `stream_create()`：流式请求，返回 `LLMStream`。
- `create()`：非流式请求，常用于摘要、结构化生成等。
- `count_tokens()`：统计输入 token，不支持时返回 `None`。

这让上层可以统一处理流式输出、非流式结构化任务和上下文预算。

## OpenAI-compatible 适配难点

OpenAI-compatible 不等于行为完全一致。项目里处理了多个现实问题：

- 工具调用格式和 Anthropic 的 `tool_use` 格式不同，需要互转。
- usage 字段在不同 provider、非流式/流式下位置不稳定，需要 fallback 提取。
- 部分推理模型返回 `reasoning_content`，后续请求必须原样或按要求回传。
- 旧历史中的 tool call 可能缺少 `reasoning_content`，对小米/DeepSeek thinking mode 需要在请求视图补空字符串。
- 某些 provider 不支持 count_tokens，需要让 compaction fallback 到本地估算。

## 限流重试

`adapter.py` 中的 `_retry_on_rate_limit()` 实现指数退避和 jitter：

```python
delay = min(base_delay * (2 ** attempt), _RATE_LIMIT_MAX_DELAY) + random.uniform(0, 0.5)
```

它会识别：

- SDK 类型名 `RateLimitError`。
- 异常文本包含 `429`、`rate limit`、`too many requests`。

面试可以强调：429 属于短暂可恢复错误，不应该和普通不可恢复异常一样直接失败。指数退避能提升成功率，也避免持续打爆 provider。

## reasoning_content 兼容

`LLMResponse` 增加 `reasoning_content` 是为了兼容 thinking mode 模型。`reasoning_content` 不是 OpenAI 专属；某些 Anthropic-compatible 网关也会要求在工具调用后原样回传。关键点：

- 非流式响应中提取 reasoning 字段。
- 流式响应中收集 delta reasoning 字段。
- assistant 消息保存到 session 时保留该字段。
- 每条消息记录来源模型，后续只在同模型请求视图里恢复该字段。
- 跨模型或跨接口时不回传 reasoning 字段，避免把旧 provider 的专属字段发给新 provider。

这个问题很适合面试讲“真实 provider 兼容性”：同样是 OpenAI-compatible，不同厂商会有扩展字段和校验规则。

## 模型切换隔离

请求模型前不会直接发送原始 `session.messages`。Runtime 会先根据当前模型生成临时 request view：

1. 原始历史完整保存，包括 `model`、`reasoning_content` 等字段。
2. `build_api_messages(session, target=...)` 只复制通用字段 `role/content`。
3. 如果历史消息来源模型和当前目标模型一致，再恢复该消息自己的专属字段，如 `reasoning_content`。
4. 如果模型不同，只传通用对话内容和工具结果。

这样可以在同一会话内从 OpenAI-compatible 切到 Anthropic-compatible，再切回原模型。跨模型时不会泄露专属字段，切回原模型时也不会丢失它需要的 metadata。

## 和其他模块的交互

- `cli` 和 `remote` 通过 `create_llm_client(settings)` 获取 client。
- `runtime.agent_stream` 调用 `client.stream_create()`。
- `compaction.auto` 调用 `client.create()` 生成摘要。
- `compaction.estimate` 调用 `client.count_tokens()`，失败时本地估算。
- `planning.structured` 使用非流式生成结构化 JSON。

## 设计亮点

- runtime 与 provider SDK 解耦。
- 支持 Anthropic 和 OpenAI-compatible 两类协议。
- 统一 usage 统计，支持缺失时明确 unavailable。
- 把限流重试做在 adapter 层，上层业务无需重复处理。
- 针对 thinking mode 的 `reasoning_content` 做跨响应、内存、持久化和同模型 request view 恢复。

## 面试讲法

> LLM 模块的核心是适配层。我定义了统一的 `LLMClient` 接口和 `LLMResponse` 数据结构，agent loop 只处理文本块和工具调用块，不关心底层是 Anthropic 还是 OpenAI-compatible。模型切换时不会原样复用历史，而是基于消息来源模型生成 request view：跨模型只传通用字段，同模型才恢复 `reasoning_content` 这类专属字段。

## 常见追问

### 为什么要自己封装 adapter？

因为不同 provider 的消息格式、工具调用格式、流式协议、usage 字段和错误类型都不同。封装后，上层 runtime 更稳定，也方便新增 provider。

### count_tokens 不支持怎么办？

`count_tokens()` 返回 `None`，compaction 层 fallback 到本地字符估算。这样不会因为 provider 缺少接口就失去上下文预算信号。

### reasoning_content 为什么要落盘？

远程会话或 CLI 切回旧 session 时会从 JSONL 恢复历史。如果只存在内存里，进程重启后同模型继续工具调用可能缺字段，thinking mode provider 会直接 400。落盘后，runtime 仍然只会在同模型请求视图里恢复它，不会跨模型乱传。

## Anthropic 与 OpenAI-compatible 的主要差异

面试时可以从四个维度解释为什么需要 adapter：

| 维度 | Anthropic | OpenAI-compatible | 适配层处理 |
| --- | --- | --- | --- |
| 文本块 | content block | message content | 统一成 `TextBlock` |
| 工具调用 | `tool_use` block | `tool_calls` | 统一成 `ToolUseBlock` |
| 工具结果 | user message 中的 `tool_result` | role=tool 或兼容格式 | 转换历史消息格式 |
| usage | Anthropic usage 字段 | 不同 provider 位置可能不同 | 统一成 `TokenUsage` |
| 推理字段 | 部分兼容网关可能要求回传 | 部分 thinking model 要求回传 | 保存在 `LLMResponse.reasoning_content`，同模型恢复 |

这张表能帮助面试官快速理解 adapter 的必要性。

## OpenAI 消息转换的难点

runtime 内部更接近 Anthropic content block 风格，因为工具调用和工具结果都可以作为 block 表达。OpenAI-compatible 请求则通常需要：

- assistant message 里放 `tool_calls`。
- tool result 变成特定 tool message。
- assistant 文本 content 不能为空或需要合法字段。
- thinking mode 可能要求 `reasoning_content`。

因此 `_anthropic_to_openai_messages()` 一类转换函数不仅是字段改名，还要保证请求体合法。

## usage 提取为什么复杂

不同 OpenAI-compatible provider 的 usage 可能出现在：

- 非流式 response 的标准 `usage`。
- 流式最后一个 chunk。
- SDK wrapper 的额外字段。
- 完全缺失。

项目策略是：主流程不依赖 usage 成功。回复内容正常就继续；usage 尽量提取，提取不到就让 token tracker 显示 unavailable。这避免“统计问题影响主流程”。

## 429 重试设计取舍

`_retry_on_rate_limit()` 做最多 3 次重试，使用指数退避和随机抖动。取舍：

- 重试太少：临时限流容易直接失败。
- 重试太多：用户等待过久，也可能继续压垮 provider。
- 加 jitter：多个请求同时重试时避免同一时间再次打过去。

可以把它解释成可靠性工程中的 transient error handling。

## reasoning_content 全链路

thinking mode 兼容可以按“三层边界”讲：

1. Provider response -> `LLMResponse`：adapter 必须从属性、`model_extra` 或 dict 中提取 `reasoning_content`。
2. `LLMResponse` -> session：agent 保存 assistant message 时要写入 `reasoning_content`。
3. session -> next request：request view 判断同模型后才把历史 reasoning 字段回传。

任意一层漏掉，都可能在后续请求中触发 provider 400。

## 新增 provider 的步骤

如果面试官问如何扩展模型，可以按下面回答：

1. 新增一个 adapter 类，实现 `LLMClient`。
2. 实现 `stream_create()`，返回统一 `LLMStream`。
3. 实现 `create()`，返回统一 `LLMResponse`。
4. 实现 `count_tokens()`，不支持就返回 `None`。
5. 在 `llm/client.py` 中根据新的 `api_type` 创建该 adapter。
6. 补充配置校验和单元测试。

## 面试 30 秒版本

> llm 模块把不同 provider 统一成 `LLMClient` 接口。runtime 只处理 `LLMResponse` 里的文本块、工具调用块、stop_reason 和 usage，不关心底层 SDK。OpenAI-compatible adapter 还处理了工具格式转换、usage fallback、429 限流重试和 thinking mode 的 `reasoning_content` 回传。

## 面试 1 分钟版本

> Anthropic 和 OpenAI-compatible 在消息、工具调用、工具结果、流式输出和 usage 字段上都不同。我在 `adapter.py` 定义统一类型和抽象接口，具体 adapter 负责把 provider 原始响应转换成 `TextBlock`、`ToolUseBlock` 和 `TokenUsage`。这样 agent loop 完全不需要写 provider 分支。实际接入中还遇到 OpenAI-compatible provider usage 位置不稳定、429 限流、DeepSeek/小米 thinking mode 要求回传 `reasoning_content` 等问题，这些都封装在 llm 层处理。

## 深挖追问：为什么不直接使用 OpenAI SDK 格式作为内部格式

可以回答：

> 因为项目同时支持 Anthropic，而 Anthropic 的 content block 和 tool_use 模型更适合表达 agent 多模态块。内部使用中立的 `TextBlock`/`ToolUseBlock`，比直接绑定某个 SDK 格式更稳定。OpenAI 和 Anthropic 都只是边界上的一种转换。
