# 不同模型切换转换说明

## 目标

本文档说明 `mybot` 在不同模型档案、不同接口类型之间切换时，消息字段应该如何：

- 保存
- 丢弃
- 转换

文档结论基于以下三类信息：

- 当前 `mybot` 的实现
- 本地 request view 检查
- 对 `xiaomi-anthropic` 的真实联调验证

## 核心规则

构造下一次请求时，必须区分两类情况：

1. 同 provider/profile 回放
2. 跨 provider/profile 回放

这两类情况的处理方式必须不同。

## 建议的标准存储结构

每条消息长期建议保存为如下结构：

```json
{
  "role": "assistant",
  "content": [
    {"type": "text", "text": "..."},
    {"type": "tool_use", "id": "...", "name": "...", "input": {}}
  ],
  "model": {
    "profile": "xiaomi-anthropic",
    "api_type": "anthropic",
    "model_id": "mimo-v2.5-pro"
  },
  "provider_metadata": {
    "xiaomi-anthropic": {
      "thinking": "...",
      "signature": ""
    }
  }
}
```

### 字段职责

- `content`：通用、与 provider 无关的对话语义
- `model`：这条消息的来源模型身份
- `provider_metadata[profile]`：该 provider/profile 专属的回放元数据

长期来看，`provider_metadata[profile]` 应作为 provider 专属字段的唯一权威来源。

## 通用字段白名单

只有以下字段可以安全地在不同模型、不同 provider 之间直接共享。

顶层字段：

- `role`
- `content`

`content` 中允许直接共享的块：

- `text`
- `tool_use.id`
- `tool_use.name`
- `tool_use.input`
- `tool_result.tool_use_id`
- `tool_result.content`

除此之外，默认都视为 provider/profile 专属字段。

## 同 Provider/Profile 回放

定义：

```text
stored_message.model.profile == target.profile
stored_message.model.api_type == target.api_type
stored_message.model.model_id == target.model_id
```

处理规则：

- 保留结构化工具协议
- 从 `provider_metadata[target.profile]` 恢复专属元数据

### OpenAI-Compatible

恢复：

- `reasoning_content`

### Anthropic-Compatible

恢复：

- `thinking`
- `signature`

重要说明：对于 Anthropic-compatible provider，真正需要回放的不是顶层文本字段，而是标准 Anthropic `thinking` block。

示例：

```json
{"type":"thinking","thinking":"...","signature":""}
```

## 跨 Provider/Profile 回放

定义：

```text
stored_message.model.profile != target.profile
```

处理规则：

- 不恢复 provider 专属 metadata
- 不原样回放协议级结构（如 thinking/tool 协议）
- 将 foreign provider 的协议历史降级成纯文本上下文

这一步刻意比 opencode 更保守，原因是 `mybot` 当前更容易受到跨 provider 协议差异影响。

## 为什么跨 Provider 必须降级

对 `xiaomi-anthropic` 的真实联调结果如下。

### 情况 1：同 provider 的 thinking 回放

输入结构：

```json
[
  {"role":"user","content":"你有什么工具"},
  {
    "role":"assistant",
    "content":[
      {"type":"thinking","thinking":"...","signature":""},
      {"type":"tool_use","id":"...","name":"list_tools","input":{}}
    ]
  },
  {"role":"user","content":[{"type":"tool_result","tool_use_id":"...","content":"..."}]}
]
```

结果：

```text
OK
```

### 情况 2：跨 provider 的结构化工具协议历史，且没有对应 thinking

输入结构：

```json
[
  {"role":"user","content":"你有什么skill"},
  {
    "role":"assistant",
    "content":[
      {"type":"tool_use","id":"foreign_call","name":"list_skills","input":{}}
    ]
  },
  {"role":"user","content":[{"type":"tool_result","tool_use_id":"foreign_call","content":"<skills>...</skills>"}]},
  {"role":"user","content":"继续"}
]
```

结果：

```text
400 BadRequest
The reasoning_content in the thinking mode must be passed back to the API.
```

### 情况 3：跨 provider 历史先降级成纯文本

输入结构：

```json
[
  {"role":"user","content":"Earlier conversation note: a previous model used tool `list_skills` and received a list of skills."},
  {"role":"user","content":"继续"}
]
```

结果：

```text
OK
```

## 验证结论

对 `xiaomi-anthropic` 来说：

- 同 provider 的 `thinking` block 回放可以通过
- 跨 provider 的结构化工具协议历史，如果没有对应 provider 的 thinking 状态，会直接报 400
- 将 foreign provider 的协议历史降级成纯文本后可以通过

因此，长期正确策略应该是：

### 同 provider/profile

- 保留工具协议结构
- 恢复当前 provider/profile 的 replay metadata

### 不同 provider/profile

- 丢弃 foreign provider 的 replay metadata
- 将 foreign `tool_use` / `tool_result` / `thinking` 协议结构降级成纯文本说明

## 保存 / 丢弃 / 转换 规则矩阵

### 始终保存到 session 中的字段

- `role`
- `content`
- `model`
- `provider_metadata[profile]`

### 绝不应该直接跨 provider 原样回放的内容

- `thinking`
- `signature`
- `reasoning_content`
- 任意 provider-specific metadata
- foreign provider 的结构化工具协议对象

### 跨 provider 时应该如何转换

foreign provider 的结构化历史应该被转成纯文本说明，例如：

```text
Earlier conversation note: the previous model used tool `web_search` with query `杭州天气 当前天气 未来三天`.
Earlier tool result summary: search results suggested Hangzhou was around 20℃ with light rain turning sunny.
```

## 建议的实现策略

1. 完整保存原始 session 历史。
2. 用 `ModelRef` 判断 same-profile 与 cross-profile。
3. same-profile 场景走 provider policy 恢复 metadata。
4. cross-profile 场景在 serializer 之前做 downgrade。
5. adapter 只负责发送当前 provider 合法的协议结构。

## 当前实现流程说明

下面说明当前 `mybot` 从用户输入，到发给 LLM，再到响应和落盘的完整链路。

### 1. 用户输入进入 session

本地 CLI REPL 路径在：

```text
src/mybot/cli/commands.py
```

当用户输入一条普通消息时，会先追加一条 `user` message：

```python
history.append({
    "role": "user",
    "content": query,
    "model": model_ref_from_settings(settings).to_dict(),
})
```

所以用户输入在 session 中的原始存储格式是：

```json
{
  "role": "user",
  "content": "hi",
  "model": {
    "profile": "xiaomi-anthropic",
    "api_type": "anthropic",
    "model_id": "mimo-v2.5-pro"
  }
}
```

这里要区分两个概念：

- **原始消息 / 保存的消息**：写进 `session.messages`，最终落盘到 `.jsonl`
- **临时 request view**：每次请求前临时生成，只用于当前这一次发给 LLM，不会写回 session

在当前实现里，这两个概念是分离的。

### 1.1 一个最小例子：三种视图分别是什么

假设当前模型是：

```json
{
  "profile": "xiaomi-anthropic",
  "api_type": "anthropic",
  "model_id": "mimo-v2.5-pro"
}
```

用户输入：

```text
hi
```

#### A. 原始消息 / 保存的消息

进入 session 后，先保存成：

```json
{
  "role": "user",
  "content": "hi",
  "model": {
    "profile": "xiaomi-anthropic",
    "api_type": "anthropic",
    "model_id": "mimo-v2.5-pro"
  }
}
```

这条消息既是内存里的原始消息，也是最终会被写入 `.jsonl` 的保存格式。

#### B. 临时 request view

如果当前目标模型还是 `xiaomi-anthropic`，那么这条 user 消息在 request view 里基本保持不变：

```json
{
  "role": "user",
  "content": "hi"
}
```

注意：

- `model` 不会出现在 request view 里
- `request view` 是临时构造的，不会落盘

#### C. 模型返回后保存的 assistant 消息

如果模型返回了一段普通文本，同时附带 Anthropic thinking 信息，那么写回 session 的保存格式会是：

```json
{
  "role": "assistant",
  "content": [
    {"type": "text", "text": "Hi! How can I help you today?"}
  ],
  "model": {
    "profile": "xiaomi-anthropic",
    "api_type": "anthropic",
    "model_id": "mimo-v2.5-pro"
  },
  "provider_metadata": {
    "xiaomi-anthropic": {
      "thinking": "The user said hi...",
      "signature": ""
    }
  }
}
```

这里：

- `content` 只保留通用语义文本
- `provider_metadata[profile]` 保留这个 provider/profile 的专属 replay 信息

### 1.2 工具调用时三种视图分别是什么

假设用户输入：

```text
你有什么工具
```

#### A. 原始 user 消息 / 保存消息

```json
{
  "role": "user",
  "content": "你有什么工具",
  "model": {
    "profile": "xiaomi-anthropic",
    "api_type": "anthropic",
    "model_id": "mimo-v2.5-pro"
  }
}
```

#### B. assistant 返回 tool_use 后保存的消息

```json
{
  "role": "assistant",
  "content": [
    {"type": "tool_use", "id": "call_123", "name": "list_tools", "input": {}}
  ],
  "model": {
    "profile": "xiaomi-anthropic",
    "api_type": "anthropic",
    "model_id": "mimo-v2.5-pro"
  },
  "provider_metadata": {
    "xiaomi-anthropic": {
      "thinking": "The user is asking what tools are available...",
      "signature": ""
    }
  }
}
```

#### C. tool_result 保存消息

工具执行完以后，runtime 会追加一条新的 `user` 消息：

```json
{
  "role": "user",
  "content": [
    {
      "type": "tool_result",
      "tool_use_id": "call_123",
      "content": "Available tools in this session: ..."
    }
  ],
  "model": {
    "profile": "xiaomi-anthropic",
    "api_type": "anthropic",
    "model_id": "mimo-v2.5-pro"
  }
}
```

#### D. 发给同模型的临时 request view

如果当前目标模型仍然是 `xiaomi-anthropic`，那么上一条 assistant 的 request view 会被恢复成：

```json
{
  "role": "assistant",
  "content": [
    {"type": "thinking", "thinking": "The user is asking what tools are available...", "signature": ""},
    {"type": "tool_use", "id": "call_123", "name": "list_tools", "input": {}}
  ]
}
```

也就是说：

- 保存时：thinking 不放在 `content` 里，而是放在 `provider_metadata`
- 请求时：同模型 replay 再把 `provider_metadata` 里的 thinking 恢复成真正的 Anthropic `thinking` block

这就是“原始消息 / 保存消息”和“临时 request view”最大的区别。

### 2. 开始一次 agent 请求

进入：

```text
src/mybot/runtime/agent.py
src/mybot/runtime/agent_stream.py
```

`agent_loop()` 会调用 `_handle_stream_request()`，后者先执行：

1. `_prepare_request_context(...)`
2. `target = model_ref_from_settings(settings)`
3. `api_messages = build_api_messages(session, target=target)`

### 3. build_api_messages() 如何生成 request view

位置：

```text
src/mybot/runtime/agent_context.py
```

`build_api_messages(session, target)` 只会读取：

```text
session.messages[session.last_consolidated:]
```

如果存在 `consolidated_prefix`，会先插入两条桥接消息：

```json
{"role":"user","content":"...summary..."}
{"role":"assistant","content":"Understood. The messages after this are the recent conversation, preserved verbatim."}
```

然后对每条消息调用：

```python
normalize_message_for_target(msg, target=target)
```

### 4. provider policy 如何决定保留什么

位置：

```text
src/mybot/llm/provider_policy.py
```

`prepare_message()` 的核心逻辑：

1. 如果消息没有 `model`，按通用消息原样保留
2. 如果 `same_model(msg, target)` 为真：
   - 走 same-provider replay
3. 如果 `same_model(msg, target)` 为假：
   - 走 cross-provider downgrade

这里的 `same_model` 判断的是：

- `profile`
- `api_type`
- `model_id`

三者是否完全相同。

#### same-provider replay

通用字段：

- `role`
- `content`

再按 policy 恢复专属字段：

##### OpenAIProviderPolicy

从：

```python
msg["provider_metadata"][target.profile]["reasoning_content"]
```

恢复为 request view 顶层：

```json
{"reasoning_content":"..."}
```

##### AnthropicProviderPolicy

从：

```python
msg["provider_metadata"][target.profile]["thinking"]
msg["provider_metadata"][target.profile]["signature"]
```

恢复为 `content` 中的标准 Anthropic thinking block：

```json
{
  "type": "thinking",
  "thinking": "...",
  "signature": ""
}
```

所以对 `xiaomi-anthropic` 来说，真正参与回放的是 `thinking/signature`，而不是顶层 `reasoning_content`。

#### cross-provider downgrade

如果历史消息来自其他 provider/profile，就不会再原样保留协议结构，而是降级成纯文本说明。

例如 foreign `tool_use`：

```json
{
  "role": "assistant",
  "content": [
    {"type":"tool_use","name":"list_skills","input":{}}
  ],
  "model": {"profile":"gpt","model_id":"gpt-5.5"}
}
```

会被转换成：

```json
{
  "role": "user",
  "content": "Previous model gpt/gpt-5.5 used tool `list_skills` with input {}."
}
```

也就是说，模型切换时真正发生的是：

- **原始消息 / 保存消息**：不改
- **临时 request view**：根据当前 `target` 重新生成

同一条历史消息，在不同目标模型下会生成完全不同的 request view。

### 4.1 同一条消息在切换模型前后分别长什么样

假设 session 里存着这条 `gpt` 产生的 assistant 工具调用消息：

```json
{
  "role": "assistant",
  "content": [
    {"type": "tool_use", "id": "call_abc", "name": "list_skills", "input": {}}
  ],
  "model": {
    "profile": "gpt",
    "api_type": "openai",
    "model_id": "gpt-5.5"
  }
}
```

#### 当目标模型还是 `gpt`

这条消息属于 same-provider/profile，所以 request view 会继续保留结构化工具协议：

```json
{
  "role": "assistant",
  "content": [
    {"type": "tool_use", "id": "call_abc", "name": "list_skills", "input": {}}
  ]
}
```

#### 当目标模型切到 `xiaomi-anthropic`

这条消息属于 foreign provider，所以 request view 不再保留结构化工具协议，而是降级成文本：

```json
{
  "role": "user",
  "content": "Previous model gpt/gpt-5.5 used tool `list_skills` with input {}."
}
```

注意：session 里保存的原始消息完全没改，只是“发给当前模型时的临时视图”变了。

foreign `tool_result` 同理，会变成一条文本说明。

### 5. request view 发给不同 adapter 后会变成什么格式

#### OpenAI-compatible

位置：

```text
src/mybot/llm/openai_adapter.py
```

`_anthropic_to_openai_messages(system, messages)` 负责把内部 request view 转成 OpenAI-compatible 请求：

- `assistant.tool_use` -> `tool_calls`
- `user.tool_result` -> `role=tool`
- same-provider 时带上顶层 `reasoning_content`

最终发给 SDK 的结构是标准 `chat.completions` 风格。

#### Anthropic-compatible

位置：

```text
src/mybot/llm/anthropic_adapter.py
```

`_serialize_anthropic_messages(messages)` 负责把内部 request view 转成 Anthropic `messages.create/messages.stream` 可接受的格式：

- `text` 保留为 text block
- `tool_use` 保留为 tool_use block
- `tool_result` 保留为 tool_result block
- same-provider 恢复出的 `thinking` block 原样保留

最终发给 SDK 的是标准 Anthropic content blocks。

### 6. 模型返回后会如何解析

#### OpenAI-compatible 响应解析

位置：

```text
src/mybot/llm/openai_adapter.py
```

解析结果：

- 文本 -> `TextBlock`
- 工具调用 -> `ToolUseBlock`
- reasoning -> `LLMResponse.reasoning_content`
- 同时写入：

```json
provider_metadata[profile] = {
  "reasoning_content": "..."
}
```

#### Anthropic-compatible 响应解析

位置：

```text
src/mybot/llm/anthropic_adapter.py
```

解析结果：

- `text` block -> `TextBlock`
- `tool_use` block -> `ToolUseBlock`
- `thinking` block 不进入通用 `content`，而是提取到：

```json
provider_metadata[profile] = {
  "thinking": "...",
  "signature": "..."
}
```

也就是说：

- OpenAI-compatible：真实返回/使用 `reasoning_content`
- Anthropic-compatible：真实返回/使用 `thinking/signature`

### 7. assistant 消息如何落盘

位置：

```text
src/mybot/runtime/agent.py
```

当请求返回后，会追加：

```python
assistant_msg = {
    "role": "assistant",
    "content": [b.to_dict() for b in response.content],
    "model": model_ref_from_settings(settings).to_dict(),
}
if response.provider_metadata:
    assistant_msg["provider_metadata"] = response.provider_metadata
```

注意：当前持久化时已经不再把顶层 `reasoning_content` 当成长期权威来源写入 session 文件，权威来源是：

```json
provider_metadata[profile]
```

### 8. tool_result 消息如何落盘

位置：

```text
src/mybot/runtime/agent_tools.py
```

模型返回 `tool_use` 后，runtime 会执行工具，并写入一条新的 `user` 消息：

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
  "model": {
    "profile": "当前模型档案",
    "api_type": "当前接口类型",
    "model_id": "当前模型 ID"
  }
}
```

### 9. 模型切换时到底发生了什么

#### 场景 A：同 provider/profile 继续聊

例子：

```text
xiaomi-anthropic -> xiaomi-anthropic
```

发生的事情：

1. 历史消息 `model == target`
2. provider policy 允许恢复专属 metadata
3. `AnthropicProviderPolicy` 把 `provider_metadata["xiaomi-anthropic"]` 恢复成标准 `thinking` block
4. adapter 以合法 Anthropic 结构发出去

#### 场景 B：切到其他 provider/profile

例子：

```text
gpt -> xiaomi-anthropic
```

发生的事情：

1. 历史消息 `model != target`
2. 不恢复 foreign provider metadata
3. `assistant/tool_use`、`user/tool_result`、`thinking` 等结构化协议历史被降级成纯文本说明
4. 新 provider 只看到文本语义，而不是旧 provider 的协议结构

这一步是为了避免像 `xiaomi-anthropic` 这类严格校验 thinking mode 的接口，因为 foreign provider 没有它要求的 thinking state 而直接报错。

## 一句话总结当前实现

当前 `mybot` 对“原始消息 / 保存消息 / 临时 request view”的处理方式可以总结为：

```text
原始消息 = 用户输入或模型返回时最先进入 session.messages 的结构
保存消息 = SessionManager 落盘到 .jsonl 的结构（与原始消息基本一致）
临时 request view = 每次请求前根据当前目标模型动态生成的、不会落盘的消息视图
```

模型切换时真正变化的不是原始历史，而是：

```text
同模型 -> request view 恢复本模型自己的协议字段
跨模型 -> request view 只保留文本语义，丢弃旧模型的协议结构
```

## 最终实用规则

```text
同 provider/profile：回放协议结构 + 回放 metadata。
不同 provider/profile：只回放文本语义，不回放协议结构。
```
