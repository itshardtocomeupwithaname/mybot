# 04 llm 模块：不同模型接口如何统一给 runtime 使用

## 在主流程中的位置

`llm` 模块位于 runtime 和具体 provider SDK 之间。runtime 不直接调用 Anthropic 或 OpenAI SDK，而是只依赖统一接口。

主流程位置：

```text
runtime.agent_stream
 -> LLMClient.stream_create()
 -> AnthropicAdapter / OpenAIAdapter
 -> LLMResponse(TextBlock / ToolUseBlock)
 -> runtime.agent_loop
```

## 这个模块解决什么问题

不同 provider 的差异很多：

- 消息格式不同。
- 工具调用格式不同。
- 工具结果格式不同。
- stream 协议不同。
- usage 字段位置不同。
- reasoning / thinking 字段不同。
- rate limit 错误格式不同。

如果这些差异都写进 `agent_loop()`，runtime 会变得非常复杂。因此项目用 `llm` 模块把差异封装在边界层。

## 关键文件

| 文件 | 职责 |
| --- | --- |
| `llm/adapter.py` | 统一数据结构、`LLMClient` 抽象、限流重试 |
| `llm/client.py` | 根据 `settings.api_type` 创建具体 client |
| `llm/anthropic_adapter.py` | Anthropic Messages API 适配 |
| `llm/openai_adapter.py` | OpenAI-compatible API 适配 |
| `llm/model_ref.py` | 消息来源模型标识，用于跨模型历史转换 |
| `llm/provider_policy.py` | provider 专属字段策略 |

## 统一接口

runtime 只关心这些统一类型：

- `TextBlock`：模型输出文本。
- `ToolUseBlock`：模型请求工具。
- `TokenUsage`：输入/输出 token。
- `LLMResponse`：完整响应，包含 content、stop_reason、usage、reasoning_content 等。
- `LLMClient`：统一 client，提供 `stream_create()`、`create()`、`count_tokens()`。

所以 agent loop 只需要判断：

```text
response.stop_reason == "tool_use" ?
```

以及遍历：

```text
response.content: TextBlock | ToolUseBlock
```

### `TextBlock` 和 `ToolUseBlock` 是什么结构

`TextBlock | ToolUseBlock` 是 adapter 统一后的模型输出内容块。无论底层 provider 是 Anthropic 还是 OpenAI-compatible，最终都要转换成这两类 block，供 runtime 使用。

定义在 `llm/adapter.py`：

```python
@dataclass
class TextBlock:
    type: str = field(default="text", init=False)
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {"type": "text", "text": self.text}


@dataclass
class ToolUseBlock:
    type: str = field(default="tool_use", init=False)
    id: str
    name: str
    input: dict

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": "tool_use",
            "id": self.id,
            "name": self.name,
            "input": self.input,
        }
```

`TextBlock` 表示模型输出的普通文本。

例如：

```python
TextBlock(text="我会先搜索相关文件。")
```

保存成 dict 后是：

```json
{
  "type": "text",
  "text": "我会先搜索相关文件。"
}
```

`ToolUseBlock` 表示模型请求调用一个工具。

例如：

```python
ToolUseBlock(
    id="toolu_123",
    name="grep",
    input={
        "pattern": "class TokenTracker",
        "path": "src/mybot",
        "include": "*.py"
    },
)
```

保存成 dict 后是：

```json
{
  "type": "tool_use",
  "id": "toolu_123",
  "name": "grep",
  "input": {
    "pattern": "class TokenTracker",
    "path": "src/mybot",
    "include": "*.py"
  }
}
```

字段含义：

| 字段 | 含义 |
| --- | --- |
| `type` | block 类型，`TextBlock` 固定是 `text`，`ToolUseBlock` 固定是 `tool_use`。 |
| `text` | 模型输出的普通文本。 |
| `id` | 工具调用 ID，用来和后续 `tool_result.tool_use_id` 对应。 |
| `name` | 工具名，例如 `grep`、`read_file`、`bash`。 |
| `input` | 工具参数 dict。 |

一次 `LLMResponse` 可以同时包含文本和工具调用：

```python
LLMResponse(
    content=[
        TextBlock(text="我先查一下。"),
        ToolUseBlock(
            id="toolu_123",
            name="grep",
            input={"pattern": "TokenTracker", "path": "src/mybot"},
        ),
    ],
    stop_reason="tool_use",
)
```

如果模型只是最终回答，通常是：

```python
LLMResponse(
    content=[TextBlock(text="已经完成。")],
    stop_reason="end_turn",
)
```

如果模型请求工具，通常是：

```python
LLMResponse(
    content=[
        ToolUseBlock(
            id="toolu_456",
            name="read_file",
            input={"path": "src/mybot/runtime/agent.py"},
        )
    ],
    stop_reason="tool_use",
)
```

runtime 保存 assistant 响应时，会调用每个 block 的 `to_dict()`：

```python
assistant_msg = {
    "role": "assistant",
    "content": [b.to_dict() for b in response.content],
    "model": model_ref_from_settings(settings).to_dict(),
}
```

所以 session 里保存的是：

```json
{
  "role": "assistant",
  "content": [
    {
      "type": "text",
      "text": "我先查一下。"
    },
    {
      "type": "tool_use",
      "id": "toolu_123",
      "name": "grep",
      "input": {
        "pattern": "TokenTracker",
        "path": "src/mybot"
      }
    }
  ]
}
```

工具执行后，runtime 会追加对应的 `tool_result` user message：

```json
{
  "role": "user",
  "content": [
    {
      "type": "tool_result",
      "tool_use_id": "toolu_123",
      "content": "匹配结果..."
    }
  ]
}
```

这里的对应关系是：

```text
ToolUseBlock.id == tool_result.tool_use_id
```

这个设计让 runtime 不需要关心 provider 原始格式。Anthropic 的 `tool_use` block 和 OpenAI 的 `tool_calls`，都会被 adapter 统一成 `ToolUseBlock`。

## 两种 API 的区别和统一方式

项目主要支持两类模型接口：

- Anthropic Messages API。
- OpenAI-compatible Chat Completions API。

它们都能完成“输入消息、返回文本或工具调用”这件事，但具体协议差异很大。如果 runtime 直接兼容两套 API，主状态机会充满 provider 分支。因此 mybot 的做法是：内部统一使用接近 Anthropic block 的中立格式，provider adapter 负责边界转换。

### 1. system prompt 位置不同

Anthropic Messages API 把 system prompt 作为独立参数：

```python
client.messages.create(
    model=model,
    system=system,
    messages=messages,
    tools=tools,
)
```

OpenAI-compatible Chat Completions 通常把 system prompt 放到 messages 里的第一条：

```python
client.chat.completions.create(
    model=model,
    messages=[
        {"role": "system", "content": system},
        ...
    ],
    tools=tools,
)
```

项目里的处理：

- runtime 始终传 `system` 和 `messages` 两个参数。
- `AnthropicAdapter` 原样把 `system` 传给 Anthropic。
- `OpenAIAdapter` 在 `_anthropic_to_openai_messages()` 中把 `system` 转成第一条 `role=system` 消息。

### 2. 消息 content 结构不同

Anthropic 支持 block-style content，例如：

```json
{
  "role": "assistant",
  "content": [
    {"type": "text", "text": "..."},
    {"type": "tool_use", "id": "...", "name": "grep", "input": {...}}
  ]
}
```

OpenAI-compatible 更偏 chat message 结构，assistant 工具调用放在 `tool_calls` 字段里：

```json
{
  "role": "assistant",
  "content": "...",
  "tool_calls": [
    {
      "id": "...",
      "type": "function",
      "function": {
        "name": "grep",
        "arguments": "{...json string...}"
      }
    }
  ]
}
```

项目里的处理：

- 内部统一用 `TextBlock` 和 `ToolUseBlock`。
- Anthropic 返回的 `text` block 转成 `TextBlock`。
- Anthropic 返回的 `tool_use` block 转成 `ToolUseBlock`。
- OpenAI 返回的 `message.content` 转成 `TextBlock`。
- OpenAI 返回的 `tool_calls` 转成 `ToolUseBlock`，其中 `function.arguments` 会从 JSON 字符串解析成 dict。

所以 runtime 不需要关心 provider 原始结构，只需要遍历：

```python
response.content: list[TextBlock | ToolUseBlock]
```

### 3. 工具 schema 格式不同

mybot 内部工具 schema 是：

```json
{
  "name": "grep",
  "description": "...",
  "input_schema": {...}
}
```

Anthropic 可以直接接近这种格式传入 `tools`。

OpenAI-compatible 需要 function calling 格式：

```json
{
  "type": "function",
  "function": {
    "name": "grep",
    "description": "...",
    "parameters": {...}
  }
}
```

项目里的处理：

- `AnthropicAdapter` 基本原样传 `tools`。
- `OpenAIAdapter` 用 `_tools_to_openai()` 把 `{name, description, input_schema}` 转成 OpenAI function schema。

### 4. 工具结果格式不同

Anthropic 风格的工具结果通常出现在 user message 的 content block 里：

```json
{
  "role": "user",
  "content": [
    {
      "type": "tool_result",
      "tool_use_id": "toolu_...",
      "content": "result text"
    }
  ]
}
```

OpenAI-compatible 要求工具结果是独立的 `role=tool` 消息：

```json
{
  "role": "tool",
  "tool_call_id": "call_...",
  "content": "result text"
}
```

项目里的处理：

- runtime 内部保存 Anthropic-like 的 `tool_result` block。
- `OpenAIAdapter._anthropic_to_openai_messages()` 在请求前把 `tool_result` block 转成 `role=tool` 消息。
- 如果 user message 里同时有普通文本和 tool_result，OpenAI adapter 会拆分成 tool messages 和普通 user message。

### 5. stop reason 不同

Anthropic 工具调用停止原因通常是：

```text
stop_reason == "tool_use"
```

OpenAI-compatible 工具调用完成原因通常是：

```text
finish_reason == "tool_calls"
```

项目里的处理：

统一成：

```python
LLMResponse.stop_reason = "tool_use" | "end_turn"
```

Anthropic：

```python
stop = "tool_use" if msg.stop_reason == "tool_use" else "end_turn"
```

OpenAI：

```python
stop = "tool_use" if finish_reason == "tool_calls" else "end_turn"
```

runtime 只判断：

```python
if response.stop_reason == "tool_use":
    execute_tools(...)
```

### 6. stream 协议不同

Anthropic SDK 有 message stream，可以直接拿 `text_stream`，最终通过 `get_final_message()` 拿完整消息。

OpenAI-compatible stream 是 chunk delta：

- 文本在 `delta.content` 里分片返回。
- tool call 的 `id`、`name`、`arguments` 可能分多块返回。
- usage 可能在 chunk、最终 wrapper 或根本没有。

项目里的处理：

- `AnthropicAdapter` 用 `_AnthropicStream` 包装 SDK stream。
- `OpenAIAdapter` 用 `_OpenAIStream` 自己累积文本、tool call buffer、reasoning parts 和 usage。
- OpenAI tool call arguments 会按 index 累积字符串，结束后再 `json.loads()`。

这样 runtime 仍然只面向统一的：

```python
stream.text_stream
stream.get_final_response()
```

通俗理解：

- Anthropic stream 更像“模型一边说话，SDK 最后还能直接给你整理好的完整消息”。
- OpenAI-compatible stream 更像“模型不断吐碎片，你要自己把碎片拼回完整消息”。

文本输出时，两者看起来差不多，都是一段一段显示：

```text
我
我先
我先查
我先查一下
```

真正复杂的是工具调用。

Anthropic 最终消息里通常已经是结构化 block：

```json
{
  "type": "tool_use",
  "id": "toolu_123",
  "name": "grep",
  "input": {
    "pattern": "TokenTracker",
    "path": "src/mybot"
  }
}
```

所以 `_AnthropicStream.get_final_response()` 主要是遍历最终 message，把 `text` block 转成 `TextBlock`，把 `tool_use` block 转成 `ToolUseBlock`。

OpenAI-compatible 的工具调用在 stream 中可能被拆成很多 delta，例如：

```text
chunk 1: tool_calls[0].id = "call_123"
chunk 2: tool_calls[0].function.name = "grep"
chunk 3: tool_calls[0].function.arguments = "{\"pattern\":"
chunk 4: tool_calls[0].function.arguments = "\"TokenTracker\","
chunk 5: tool_calls[0].function.arguments = "\"path\":\"src/mybot\"}"
```

这些 chunk 单独看都不是完整工具调用，尤其是 `arguments` 在中间阶段甚至不是合法 JSON。`_OpenAIStream` 必须自己维护 buffer：

```text
tool_call_buffers[0] = {
  "id": "call_123",
  "name": "grep",
  "arguments": "{\"pattern\":\"TokenTracker\",\"path\":\"src/mybot\"}"
}
```

等 stream 结束后，再统一解析：

```python
input = json.loads(buffer["arguments"])
ToolUseBlock(id=buffer["id"], name=buffer["name"], input=input)
```

所以两种 stream 最大区别是：

| 对比 | Anthropic stream | OpenAI-compatible stream |
| --- | --- | --- |
| 文本输出 | SDK 提供 `text_stream` | 从 `delta.content` 读 |
| 最终消息 | SDK 可 `get_final_message()` 得到完整结构 | 需要 adapter 自己拼 text/tool_calls |
| 工具调用 | 最终是完整 `tool_use` block | stream 中是分片 `tool_calls` delta |
| 工具参数 | 通常已经是 dict | 通常是被分片的 JSON 字符串 |
| adapter 工作 | 包装和转换为内部 block | 累积、拼接、解析，再转内部 block |

最终 runtime 不关心这些差异，因为 adapter 会统一提供：

```python
TextBlock(text="...")
ToolUseBlock(id="...", name="grep", input={...})
```

### 项目如何做流式输出

项目的流式输出不是 CLI 直接调用 provider SDK，而是统一走 runtime 和 adapter 抽象：

```text
_handle_stream_request()
  -> client.stream_create(...)
  -> _consume_assistant_stream(...)
  -> stream.text_stream
  -> stream.get_final_response()
```

runtime 只依赖统一的 `LLMStream` 接口：

```python
class LLMStream:
    @property
    def text_stream(self) -> Iterator[str]:
        ...

    def get_final_response(self) -> LLMResponse:
        ...
```

所以 runtime 不需要知道底层是 Anthropic 还是 OpenAI-compatible。

`agent_stream.py` 中 `_consume_assistant_stream()` 会遍历 `stream.text_stream`：

```python
for text in stream.text_stream:
    text_parts.append(text)
    if stream_output:
        console.print(text, end="")
```

如果是 CLI，第一次收到非空文本时会停止 `mybot is thinking...` spinner，然后打印：

```text
Assistant ›:
```

之后每来一段文本就追加显示。

但流式文本只负责展示，不负责驱动 agent 状态机。真正决定后续是否执行工具的是最后完整响应：

```python
response = stream.get_final_response()
```

因为工具调用、`stop_reason`、usage、provider metadata 这些信息不一定能从文本流里直接判断。

#### Anthropic 如何流式输出

Anthropic adapter 发起流式请求：

```python
ctx = self._client.messages.stream(
    model=model,
    system=system,
    messages=anthropic_messages,
    tools=tools,
    max_tokens=max_tokens,
)
s = ctx.__enter__()
return _AnthropicStream(stream, ctx_manager, profile=self._profile)
```

`_AnthropicStream.text_stream` 基本直接转发 SDK：

```python
@property
def text_stream(self) -> Iterator[str]:
    return self._stream.text_stream
```

也就是说 Anthropic SDK 已经帮项目整理好了文本流，runtime 只要遍历并打印。

最终完整响应通过：

```python
msg = self._stream.get_final_message()
```

然后 adapter 把 Anthropic block 转成内部结构：

```python
if b.type == "text":
    TextBlock(text=b.text)
elif b.type == "tool_use":
    ToolUseBlock(id=b.id, name=b.name, input=b.input)
```

Anthropic stream 的特点：

- 文本流直接由 SDK 提供。
- 最终完整 message 也由 SDK 提供。
- 工具调用最终是完整 `tool_use` block。
- adapter 主要做包装和格式转换。

#### OpenAI-compatible 如何流式输出

OpenAI adapter 发起流式请求：

```python
self._client.chat.completions.create(
    model=model,
    messages=oai_messages,
    tools=oai_tools if oai_tools else None,
    max_tokens=max_tokens,
    stream=True,
    stream_options={"include_usage": True},
)
```

OpenAI-compatible 返回的是一连串 chunk，每个 chunk 里是 delta。文本在：

```python
delta.content
```

所以 `_OpenAIStream.text_stream` 会累积并 yield 文本片段：

```python
for chunk in self._raw_iter:
    delta = chunk.choices[0].delta
    if delta and delta.content:
        self._text_parts.append(delta.content)
        yield delta.content
```

这部分用于 CLI 实时显示。

但工具调用也在 delta 里，而且可能被拆成很多片：

```text
chunk 1: tool_calls[0].id = "call_123"
chunk 2: tool_calls[0].function.name = "grep"
chunk 3: tool_calls[0].function.arguments = "{\"pattern\":"
chunk 4: tool_calls[0].function.arguments = "\"TokenTracker\"}"
```

所以 `_OpenAIStream` 要维护：

```python
self._tool_call_buffers: dict[int, dict[str, Any]]
```

每个 tool call 按 `index` 聚合：

```python
buf = {"id": "", "name": "", "arguments": ""}
buf["arguments"] += tc_delta.function.arguments
```

stream 结束后，在 `get_final_response()` 里解析：

```python
inp = json.loads(buf["arguments"])
ToolUseBlock(id=buf["id"], name=buf["name"], input=inp)
```

usage 也可能在 chunk 里：

```python
if hasattr(chunk, "usage") and chunk.usage is not None:
    self._usage = TokenUsage(
        input_tokens=chunk.usage.prompt_tokens,
        output_tokens=chunk.usage.completion_tokens,
    )
```

如果没拿到 usage，还会 fallback 从 stream wrapper 上找。

OpenAI-compatible stream 的特点：

- 文本从 `delta.content` 里一点点读。
- tool call 的 id/name/arguments 都可能分片。
- arguments 是 JSON 字符串碎片，中途不是合法 JSON。
- adapter 必须自己拼接 tool call buffer。
- stream 结束后才能转成完整 `ToolUseBlock`。
- usage 可能在 chunk、wrapper，或者缺失。

#### 为什么要分 `text_stream` 和 `get_final_response`

因为 CLI 需要实时显示文本，但 runtime 不能只靠文本做决策。

流式文本只用于：

```text
让用户实时看到模型正在输出什么
```

完整响应才包含：

```text
TextBlock
ToolUseBlock
stop_reason
usage
provider_metadata
reasoning_content
```

所以 runtime 必须先消费文本流，再拿最终响应：

```python
for text in stream.text_stream:
    show(text)

response = stream.get_final_response()
```

如果没有最后这一步，agent 就不知道模型有没有请求工具，也不知道要不要继续 loop。

两种 stream 的最终对比：

| 对比 | Anthropic | OpenAI-compatible |
| --- | --- | --- |
| 发起方式 | `messages.stream(...)` | `chat.completions.create(stream=True)` |
| 文本流 | SDK 提供 `text_stream` | 从 `chunk.choices[0].delta.content` 读取 |
| 最终响应 | `get_final_message()` | adapter 从累计内容拼出 |
| 工具调用 | 最终完整 `tool_use` block | 分片 `tool_calls` delta |
| 工具参数 | 通常已是 dict | JSON 字符串碎片，需要拼接后 `json.loads()` |
| usage | final message usage | chunk usage / wrapper usage / 可能缺失 |
| adapter 工作 | 包装 SDK stream，转换 block | 累积 text、tool_calls、reasoning、usage |
| runtime 看到的接口 | `text_stream + get_final_response()` | `text_stream + get_final_response()` |

### 7. usage 字段不同

Anthropic usage 通常是：

```python
msg.usage.input_tokens
msg.usage.output_tokens
```

OpenAI-compatible usage 通常是：

```python
response.usage.prompt_tokens
response.usage.completion_tokens
```

但 OpenAI-compatible 的实际兼容服务差异很多：

- 有的非流式 response 有 usage。
- 有的 stream chunk 才有 usage。
- 有的 wrapper 的 `response.usage` 才有 usage。
- 有的 provider 完全不返回 usage。

项目里的处理：

- 统一转换为 `TokenUsage(input_tokens, output_tokens)`。
- Anthropic `input_tokens/output_tokens` 直接映射。
- OpenAI `prompt_tokens/completion_tokens` 映射成 `input_tokens/output_tokens`。
- OpenAI streaming 会启用 `stream_options={"include_usage": True}`。
- 如果流里没拿到 usage，会尝试 `_extract_openai_usage_fallback()`。
- 如果仍没有，就保留 `None`，不假装是 0。

因此 UI 统计可以区分“真实 0”和“provider 没给 usage”。

### 8. count_tokens 支持不同

Anthropic 有 `messages.count_tokens()`，可以较准确计算下一次请求 input tokens。

OpenAI-compatible Chat Completions 通常没有统一 count_tokens endpoint。

项目里的处理：

- `AnthropicAdapter.count_tokens()` 调 provider API，返回 `result.input_tokens`。
- 如果 Anthropic endpoint 返回 404 或 Not Found，返回 `None`。
- `OpenAIAdapter.count_tokens()` 直接返回 `None`。
- compaction 层看到 `None` 后，会 fallback 到本地字符估算。

这保证了 compaction 不依赖某个 provider 必须支持 token counting。

### 9. reasoning / thinking 字段不同

部分 provider 或 thinking model 会返回 reasoning 内容。

Anthropic 可能有 `thinking` block 或其他 reasoning-like block。OpenAI-compatible provider 可能把 reasoning 放在 `reasoning_content` 或 `model_extra.reasoning_content`。

项目里的处理：

- 统一在 `LLMResponse.reasoning_content` 和 `provider_metadata` 中保存需要的 reasoning / thinking 信息。
- 保存 session 时保留 provider metadata。
- 请求前通过 `provider_policy` 判断是否恢复这些字段。
- 同模型或同 profile 可以恢复需要的 metadata。
- 跨 provider 或跨模型时降级为通用内容，避免把 foreign provider metadata 发给不兼容模型。

这样可以支持 thinking mode 的连续工具调用，也避免模型切换后因为多余字段导致 400。

### 10. 上下文超限错误格式不同

Anthropic 和 OpenAI-compatible 的 context limit 错误文本不同。

Anthropic 常见特征：

```text
context window
exceeds limit
limit( ... )
```

OpenAI-compatible 常见特征：

```text
context_length_exceeded
maximum context length
```

项目里的处理：

- adapter 层识别各自错误格式。
- 统一抛出 `ContextLimitError`。
- 尽量解析 reported cap。
- runtime 捕获后触发 emergency compact，再重试请求。

这样 context window 处理逻辑不需要写在 runtime 的 provider 分支里。

## 对 runtime 暴露的统一结果

经过 adapter 转换后，无论底层是 Anthropic 还是 OpenAI-compatible，runtime 看到的都是：

```python
LLMResponse(
    content=[TextBlock(...) | ToolUseBlock(...)],
    stop_reason="tool_use" | "end_turn",
    usage=TokenUsage(input_tokens=..., output_tokens=...),
    reasoning_content=...,
    provider_metadata={...},
)
```

这就是 llm 模块的核心价值：把 provider 差异限制在 adapter 边界层，保证 `agent_loop()` 是稳定的中立状态机。

## OpenAI-compatible 适配重点

OpenAI-compatible 不等于完全兼容 OpenAI 官方。实际项目里处理了这些问题：

- Anthropic 风格的 tool_use 和 OpenAI tool_calls 互转。
- 工具结果转成 OpenAI 可接受的 role/tool 消息。
- assistant 空 content 过滤，避免下一轮 400。
- usage 可能在 response、chunk、wrapper 或完全缺失。
- thinking mode 模型可能返回 `reasoning_content`。
- 同模型回放需要恢复 reasoning，跨模型不能乱传。

## 模型切换时为什么要 request view

session JSONL 中会完整保存历史，包括模型来源和 provider 专属字段。但请求当前模型时不能直接原样发送全部字段。

流程：

1. 原始历史完整保存在 session。
2. 请求前根据当前目标模型生成临时 request view。
3. 通用字段 `role/content` 总是保留。
4. 如果历史消息来源模型和当前模型一致，恢复该模型需要的专属字段。
5. 如果模型不同，只发送通用内容，不发送 foreign provider metadata。

这样可以支持同一会话内切换模型，同时避免把一个 provider 的字段发给另一个 provider。

## 429 限流重试

`adapter.py` 中 `_retry_on_rate_limit()` 统一处理短暂限流：

- 识别 `RateLimitError`。
- 识别异常文本中的 `429`、`rate limit`、`too many requests`。
- 最多重试 3 次。
- 指数退避，最大 delay 30 秒。
- 加随机 jitter，避免同时重试。

这属于 transient error handling，放在 adapter 层可以让 runtime 不关心 provider 错误细节。

## usage 策略

项目不要求 usage 一定存在：

- 如果 provider 返回 usage，就记录真实 token。
- 如果缺失，就让 token tracker 显示 unavailable。
- 不把缺失 usage 误报为 0。

这个策略避免统计误导，也避免 usage 缺失影响主任务执行。

## 面试讲法

> llm 模块是 provider 适配层。我定义了统一的 `LLMClient`、`LLMResponse`、`TextBlock` 和 `ToolUseBlock`，runtime 只面向这些抽象编程。Anthropic 和 OpenAI-compatible 在消息、工具调用、stream、usage、reasoning 字段上都不同，这些差异都封装在 adapter 里。这样 agent loop 不需要写 provider 分支，新增或修复某个 provider 也不会影响主状态机。

## 常见追问

### 为什么不直接用 OpenAI SDK 格式作为内部格式？

因为项目同时支持 Anthropic。内部用中立的 block 类型更稳定，OpenAI 和 Anthropic 都只是边界转换。

### `count_tokens()` 不支持怎么办？

返回 `None`，compaction 层 fallback 到本地估算。统计不精确也比完全没有预算信号好。

### reasoning_content 为什么要落盘？

某些 thinking mode provider 要求后续工具调用回放 reasoning。如果只存在内存，进程重启后继续会话可能 400。落盘后仍只在同模型 request view 中恢复，避免跨模型污染。
