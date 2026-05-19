# 13 最终面试讲稿：mybot 项目介绍、技术细节和问题复盘

## 1 分钟版本

我做的是一个 local-first 的 AI Coding Agent runtime，目标不是简单封装 LLM API，而是让模型能在本地受控地完成真实工程任务。

用户通过 CLI 或远程入口输入任务后，系统会维护一个 session，构造 system prompt、历史上下文和 tools schema，然后调用模型。如果模型返回工具调用，runtime 会在受限 `workdir` 内执行文件读写、搜索、shell、patch、web fetch、subagent 等工具，再把工具结果回填给模型继续推理，直到生成最终回答。

这个项目重点解决了几个 coding agent 工程化问题：

- 多轮 tool-use 执行闭环。
- workdir 沙箱和命令风险控制。
- 多会话 JSONL 持久化。
- Plan/Build 双模式。
- 长上下文压缩。
- 多 provider LLM 适配和 token/cost 统计。
- MCP、subagent、远程入口扩展。
- task-based eval 自动评测体系。

简单说，它不是聊天壳，而是一套有状态、可约束、可恢复、可评测的本地 agent runtime。

## 3 分钟版本

mybot 是我实现的一个本地 AI Coding Agent。它的核心目标是把大模型从“回答问题”升级成“能执行真实工程任务”的 agent runtime。

整体链路是：

```text
用户输入任务
  -> CLI / remote 接收
  -> 写入 session
  -> 构造 system prompt + message history + tools schema
  -> 调用 LLM
  -> 如果返回 tool_use，runtime 执行工具
  -> tool_result 写回 session
  -> 再次调用 LLM
  -> 直到输出最终结果
```

我把它拆成几个模块：

| 模块 | 作用 |
| --- | --- |
| `app` | 加载配置、构造 system prompt、管理 `workdir` / `state_dir` |
| `cli` | 本地 REPL、slash command、Plan/Build 模式、会话切换 |
| `runtime` | agent loop、上下文准备、工具执行、流式输出 |
| `tools` | 工具 schema 和本地 handler |
| `llm` | Anthropic / OpenAI-compatible 适配层 |
| `sessions` | JSONL 会话持久化、metadata、history 路径 |
| `compaction` | micro / auto / manual 长上下文压缩 |
| `planning` | Plan/Build、结构化计划、replan |
| `eval` | 端到端任务评测、checks、报告 |
| `remote` | QQ / transport / MCP 扩展 |

项目最核心的是 runtime 状态机。它不是一次请求一次回答，而是 `message -> model -> tool_use -> host executes -> tool_result -> model` 的闭环。模型决定下一步要用什么工具，host 负责安全执行工具，再把结果作为上下文返回给模型。

为了让它能稳定跑长任务，我做了三层上下文压缩；为了降低误改风险，我做了 Plan/Build；为了证明它真的完成任务，我做了 eval runner，用真实 agent loop 在隔离 workspace 里执行任务，再用 checks 验证文件、命令、修改范围和最终回答。

## 技术架构讲稿

这个项目的架构可以分成入口层、运行时层、工具层、模型适配层、状态层、压缩层、计划层和评测层。

入口层包括 CLI 和 remote。CLI 是本地可信入口，支持 `/plan`、`/build`、`/compact`、`/session`、`/model` 等 slash command；remote 是更受限的远程入口，命令能力会收敛，避免远程用户触发不安全操作。

runtime 是核心状态机，主流程由 `agent_loop()` 负责。它每轮会准备上下文，调用 LLM，如果模型返回普通文本就结束；如果返回 `tool_use`，就调用工具执行模块，执行结果以 `tool_result` 形式写回 session，然后继续下一轮模型请求。

tools 层把模型可见的 schema 和本地 handler 对齐。比如 `read_file`、`write_file`、`replace_in_file`、`apply_patch`、`glob`、`grep`、`bash`、`web_fetch`、`run_subagent` 等。模型只看到 schema，真正执行由 host 控制。

LLM 层做 provider 适配。不同 provider 对 usage、streaming、tool call、metadata 的格式不一样，所以我抽象了统一的 `LLMClient`、`LLMResponse`、`TokenUsage`，再分别实现 Anthropic 和 OpenAI-compatible adapter。

sessions 层负责持久化。每个会话保存为 JSONL，里面有用户消息、assistant 消息、工具调用、工具结果和 metadata。metadata 里保存 Plan/Build 状态、压缩状态、rolling summary 等。

compaction 层解决长上下文问题。coding agent 会产生大量工具输出、文件内容和日志，如果全部原样发送，会导致 token 成本高、请求慢、上下文超限和注意力污染。

planning 层实现 Plan/Build 双模式。Plan mode 只生成计划，不改代码；Build mode 批准计划后再执行。计划是结构化对象，保存到 session metadata，执行时作为 guidance 注入。

eval 层负责证明 agent 能力。它不是 mock，而是创建隔离 workspace，复制 seed 文件，调用真实 agent runtime 执行任务，再用 checks 验证结果。

## 核心技术细节一：Agent Loop

agent loop 是项目的核心。它的职责是把模型和工具组织成多轮闭环。

典型流程：

```text
session.messages
  -> prepare request context
  -> client.stream_create / client.create
  -> assistant response
  -> if text: save and finish
  -> if tool_use: execute tools
  -> append tool_result
  -> continue loop
```

这里有几个关键设计。

第一，runtime 不直接理解业务任务。它只理解模型响应、工具调用、工具结果和 session 状态。这样 agent loop 可以保持通用。

第二，工具执行由 host 控制。模型不能直接访问文件系统或 shell，只能请求工具；host 会做路径限制、命令风险判断、结果截断和日志记录。

第三，所有消息都会进入 session。这样中断后可以恢复，出现问题也可以复盘模型做过什么工具调用、拿到了什么结果。

第四，请求前会准备上下文，包括 message normalization、micro compaction、token 估算和必要时 auto compaction。

## 核心技术细节二：工具系统

工具系统分成两部分：模型可见 schema 和本地 handler。

schema 告诉模型工具叫什么、参数是什么、什么时候使用。handler 是本地真正执行逻辑。

这样做的好处是：

- 模型只能通过受控接口执行操作。
- 每个工具可以单独做安全限制。
- 工具结果可以统一截断、记录和回填。
- 后续可以扩展 MCP 或 subagent，而不影响 agent loop。

其中 `bash` 是风险最高的工具，所以会做命令风险评估。比如递归删除、越界访问、危险命令会进入审批或阻断逻辑。

文件工具受 `workdir` 限制，避免 agent 修改项目外文件。`apply_patch` 用于精确 patch，减少整文件覆盖风险。

`run_subagent` 用于隔离探索或多步调查。subagent 有 fresh context，不能递归调用 subagent，也不能调用 compact，避免上下文和控制流失控。

## 核心技术细节三：Session 持久化

session 是这个项目区别于普通 wrapper 的关键。

普通 wrapper 可能只是一次 `prompt -> response`，但 coding agent 需要跨多轮保留上下文、工具结果、计划状态和压缩状态。

session 里保存：

- 用户消息。
- assistant 回复。
- tool_use。
- tool_result。
- provider metadata。
- Plan/Build 状态。
- 当前计划。
- `last_consolidated`。
- `consolidated_prefix`。

会话文件用 JSONL 保存，便于追加写入、恢复和人工排查。

另外我区分了 `workdir` 和 `state_dir`：

- `workdir` 是用户项目目录，agent 在这里读写业务文件。
- `state_dir` 是 mybot 自己的运行状态目录，保存 sessions、history、logs 等。

这样可以避免把 agent 的运行状态误提交到业务仓库。

## 核心技术细节四：长上下文压缩

coding agent 的上下文膨胀非常快，因为工具输出、文件内容、测试日志都可能很长。我的 compaction 设计分三层。

第一层是 micro compaction。它每轮请求前执行，不调用模型，只压缩旧的 tool_result。比如只保留最近 `keep_recent` 个工具结果原文，更早的大结果替换成 `[Previous: used xxx]`。最近工具结果如果超过 `tool_result_max_chars` 也会截断。

第二层是 auto compaction。它基于“下一次请求完整上下文的 input tokens”判断是否超过 `token_threshold`。这里的 input tokens 包含 system prompt、tools schema、message history、当前用户消息等，不是 UI 底部显示的累计 token。

auto compaction 流程是：

```text
build api messages
  -> count_input_tokens(system + tools + messages)
  -> if <= token_threshold: do nothing
  -> if > token_threshold: consolidate_session()
```

`consolidate_session()` 会取 `session.messages[session.last_consolidated:]` 作为 active window，然后拆成 `head` 和 `tail`。较旧的 `head` 交给模型生成 Markdown 摘要，最近的 `tail` 继续原文保留。

摘要会写到两个地方：

- `state_dir/history/<session>.md`：append-only 审计文件，主要给人看。
- `session.metadata["consolidated_prefix"]`：rolling summary，后续会自动插入模型上下文。

第三层是 manual compaction。用户输入 `/compact` 时会强制压缩一次，不受 `token_threshold` 限制。模型调用 `compact` 工具时仍走自动阈值逻辑。

这里有一个重要设计：agent 默认不会主动读取完整 history markdown。真正自动进入模型上下文的是 `consolidated_prefix`。

后续请求的上下文形态大概是：

```text
system prompt
tools schema
consolidated_prefix summary
assistant acknowledgement marker
recent tail 原文消息
current user message
```

`consolidated_prefix` 不是完整 history，而是受 `consolidated_prefix_max_chars` 限制的 rolling summary。超过上限后会从左侧截断，只保留较新的摘要。这样可以避免压缩摘要本身无限增长。

## 核心技术细节五：Plan/Build 双模式

Plan/Build 是为了降低复杂任务直接执行的风险。

Plan mode 下，用户输入需求后，系统只生成计划，不执行工具、不改文件。Build mode 下，用户按 Tab 或输入 `/build` 批准计划，计划才会注入 system prompt，主 agent loop 才开始真实执行。

交互式 plan mode 是两阶段生成：

```text
user query
  -> classify_intent(query)
  -> create_plan_text() 生成中文计划草案并流式展示
  -> parse_plan_text() 转成 AgentPlan JSON
  -> 保存到 session.metadata["current_plan"]
  -> plan_status = "draft"
```

`IntentType` 有 6 种：

| intent | 含义 |
| --- | --- |
| `chat` | 普通聊天或不明确请求 |
| `code_explain` | 解释、总结、分析代码 |
| `code_edit` | 修改已有代码 |
| `project_build` | 实现、开发、创建项目或功能 |
| `debug_fix` | 修复 bug 或报错 |
| `eval_task` | 评测或 benchmark 任务 |

intent 置信度目前不是模型概率，而是规则分类时手写的固定分值。比如 debug/build/eval 是 `0.9`，code_edit 是 `0.8`，code_explain 是 `0.75`，模糊 fallback 是 `0.4`。阈值是 `0.75`，低于阈值才会进入 LLM fallback。

计划结构是 `AgentPlan`：

- `goal`：任务目标。
- `steps`：步骤列表。
- `description`：每步做什么。
- `expected_outcome`：预期结果。
- `suggested_tools`：建议工具。
- `target_files`：目标文件。
- `verification_hint`：验证方式。
- `done_when`：完成标准。
- `risk_notes`：风险提示。

批准后的计划会格式化成 system guidance 注入：

```text
## Approved Plan
Goal:
...
Steps:
1. ... Expected outcome: ...
   Target files: ...
   Done when: ...
   Verification hint: ...

Use this plan as guidance. You may adapt if tool results reveal new facts.
Do not skip verification when the task has runnable checks or tests.
The user has reviewed and approved this plan. Use it as the execution guide.
```

当前设计没有做强制 step executor，而是把计划作为 guidance。原因是 coding 任务中工具结果经常会推翻原计划，轻量 guidance 更灵活，也不破坏主 agent loop。

## 核心技术细节六：LLM 适配和 token 统计

不同模型 provider 的 API 差异很大，比如 Anthropic 和 OpenAI-compatible 在 usage 字段、tool call 格式、streaming、metadata 上都不完全一样。

我抽象了统一的适配层：

- `LLMClient`：统一创建请求、流式请求、count tokens。
- `LLMResponse`：统一 response 内容、stop reason、usage。
- `TokenUsage`：统一 input/output token。
- provider policy：处理跨模型或跨 provider 的历史消息降级和 metadata 恢复。

token 统计分两类：

- compaction 日志里的 `input_tokens (estimate/api)` 是单次“下一次请求上下文长度”。
- UI 底部的 `📊 in/out/req/cost` 是当前 REPL 会话累计 usage。

这两个数不应该相等。比如单次上下文 12k，34 次请求累计就是 400k+，这是正常的。

`TokenTracker` 会在每次模型响应后把 provider 返回的 usage 累加，用于显示累计输入、输出、请求数和成本估算。

## 核心技术细节七：Eval 自动评测

我做 eval 的原因是：agent demo 很容易误导人。模型可能说完成了，但其实没改对；可能测试没跑；也可能为了通过测试修改了不该修改的文件。

eval 的目标是把“看起来能完成”变成可重复、可量化、可回归的工程验证。

一个 eval 任务结构大概是：

```text
eval/suites/<suite>/<task-id>/
  task.json
  seed/
    SPEC.md
    smoke_test.py
    ...
```

可以把它理解成：

```text
task.json = 考题说明 + 评分规则
seed/     = 考场初始文件
runner    = 监考和评分程序
agent     = 真正答题的人
```

runner 会创建隔离 workspace，复制 seed，调用真实 agent loop 执行任务，然后运行 checks。

checks 包括：

- `answer_contains`：最终回答是否包含关键内容。
- `tool_any_of` / `tool_none_of`：是否使用或避免某些工具。
- `file_exists` / `file_contains`：文件是否存在、内容是否符合要求。
- `command`：smoke test 是否通过。
- `modified_files_only`：是否只改允许文件。
- `modified_files_none_of`：是否没有动受保护文件。

eval 不只看最终回答，还看副作用。比如一个 API build 任务不仅要回答 `done`，还要生成指定文件、通过 `python smoke_test.py`，并且不能修改 `smoke_test.py` 或 `SPEC.md`。

## 遇到的问题和解决方式

### 问题一：工具输出导致上下文快速膨胀

最开始 agent 能跑短任务，但一旦读取大文件、跑测试、grep 大量结果，上下文很快变得很长。问题不是只有 token 成本高，更严重的是模型注意力被旧日志污染，后续容易重复读取或忘记当前目标。

解决方式是做三层 compaction：

- micro compaction：先用无模型成本的方式压缩旧 tool_result。
- auto compaction：超过 `token_threshold` 时把旧消息摘要成 history 和 rolling summary。
- manual compaction：用户或模型可以主动整理上下文。

后来还区分了 `history markdown` 和 `consolidated_prefix`：history 是落盘审计文件，默认不全部喂给模型；`consolidated_prefix` 是真正进入模型上下文的 rolling summary，并有长度上限。

### 问题二：token 日志和 UI 显示容易误解

有一次我发现日志里 `input_tokens (estimate): 12601`，但 UI 显示 `in:465.8k`，看起来不一致。

排查后发现两者口径不同：

- 日志里的 `input_tokens estimate` 是单次下一请求上下文长度。
- UI 里的 `in` 是整个 REPL 会话累计 token usage。

所以 `12k * 34 req ≈ 400k+` 是合理的。

这个问题让我明确了 token 统计要区分“单次上下文长度”和“累计计费用量”，也让 compaction 逻辑只基于单次上下文长度，而不是累计 token。

### 问题三：手动 `/compact` 不符合用户直觉

之前 `/compact` 实际只是手动触发一次 auto compaction 检查，仍然受 `token_threshold` 限制。如果阈值设置很大，比如 300000，用户输入 `/compact` 会显示 no compaction needed。

这和用户直觉不一致。用户主动输入 `/compact` 时，通常希望“现在就压缩”。

解决方式是修改语义：

- 自动 compaction 仍按 `token_threshold` 判断。
- 用户主动 `/compact` 直接调用 `consolidate_session()` 强制压缩一次。
- 模型调用 `compact` 工具仍走自动阈值逻辑。

这样保留了自动策略，也让手动命令符合预期。

### 问题四：history 写到了项目目录

一开始 compaction history 写到了 `workdir/history`。后来发现这不合理，因为 `workdir` 是用户项目目录，运行状态文件不应该进入业务仓库。

项目里其实已经有 `SessionManager.history_path()` 和 system prompt 指向 `state_dir/history`，只有实际写入函数用了 `workdir/history`。

解决方式是统一路径：

```text
settings.state_dir/history/<session>.md
```

这样 `workdir` 只放业务文件，`state_dir` 放 mybot 自己的 sessions、history、logs。

### 问题五：模型容易一上来就改代码

复杂任务中，如果直接进入 build，模型可能没理解完整需求就改文件，或者修改范围过大。

解决方式是 Plan/Build 双模式：

- Plan mode 只生成方案，不执行工具、不改文件。
- 用户批准后进入 Build mode。
- approved plan 注入 system prompt 作为执行 guide。

这给复杂任务增加了确认边界，降低误改风险。

### 问题六：计划如果强制执行会不够灵活

一开始考虑过让 runtime 强制按 step executor 执行计划，但 coding 任务里工具结果经常会推翻原计划。比如搜索后发现目标文件不在计划里，或者测试失败暴露新问题。

所以当前选择把 plan 作为 guidance，而不是硬约束。

优点是：

- 不破坏主 agent loop。
- 模型可以根据工具结果调整。
- 实现轻量，符合 coding 任务的不确定性。

缺点是计划依赖模型遵循。后续如果要增强可控性，可以在当前结构化计划基础上增加 step executor。

### 问题七：只看最终回答无法证明 agent 做对了

很多 agent demo 看起来成功，但可能没有真实修改文件，或者通过修改测试作弊。

解决方式是 task-based eval：

- 每个任务有 seed workspace。
- runner 创建隔离目录。
- 调用真实 agent loop。
- 执行前后做文件快照。
- 用 checks 验证回答、工具、文件、命令和修改范围。

这样可以把 agent 能力变成可回归指标，而不是只靠主观 demo。

### 问题八：provider 差异影响历史复用

不同 provider 的消息格式和 metadata 不一样。如果切换模型，直接回放历史可能会出问题，比如某个 provider 的 reasoning metadata、tool block 格式不被另一个 provider 接受。

解决方式是 provider policy：

- 同模型/同 provider 时尽量恢复 metadata。
- 跨 provider 时降级为通用文本描述。
- 保证历史消息可以继续参与上下文，而不会因为 provider-specific 字段导致请求失败。

## 可以重点展开的亮点

### 亮点一：不是 wrapper，而是 runtime

可以强调：这个项目不是把用户输入转发给模型，而是实现了一个有状态的 agent runtime。runtime 管理 session、工具调用、上下文压缩、计划状态、错误恢复和评测。

### 亮点二：上下文压缩不是简单截断

可以强调：我没有简单保留最近 N 条，而是把旧消息摘要成 rolling summary，同时保留 recent tail 原文。这样既保留早期关键约束，又避免旧日志撑爆上下文。

### 亮点三：Plan/Build 是交互边界

可以强调：Plan/Build 不是为了让模型“更聪明”，而是为了让用户在复杂任务中有确认边界。Plan mode 不改文件，Build mode 才执行。

### 亮点四：eval 验证真实能力

可以强调：我不是只靠 demo，而是做了 task-based eval。runner 调用真实 agent loop，检查文件、命令、工具和修改范围。

### 亮点五：local-first 和安全边界

可以强调：工具执行在本地受控环境中，文件路径受 `workdir` 限制，状态文件放在 `state_dir`，危险命令有风险判断，远程入口能力收敛。

## 常见追问回答

### 你这个和普通 ChatGPT wrapper 有什么区别？

普通 wrapper 通常是一次请求一次回答。mybot 是 runtime：它维护 session，有工具调用闭环，有本地文件和 shell 工具，有上下文压缩，有 Plan/Build，有 eval。模型不是只回答，而是可以基于真实工具结果持续行动。

### 为什么需要 session？

coding 任务是多轮的。模型需要知道之前读过什么文件、做过什么修改、测试结果是什么、当前计划到哪一步。如果没有 session，就无法恢复，也无法复盘工具调用和错误。

### 为什么不直接把所有 history 都发给模型？

因为 token 成本高、请求慢、容易超过上下文窗口，而且旧日志会污染注意力。所以我用 compaction：旧消息变成摘要，最近 tail 保留原文，真正进入上下文的是受限长度的 `consolidated_prefix`。

### `history markdown` 和 `consolidated_prefix` 区别是什么？

`history markdown` 是 append-only 审计文件，主要给人看，默认不会自动读。`consolidated_prefix` 是 session metadata 里的 rolling summary，会自动插入模型上下文，但有长度上限。

### compact 基于什么触发？

自动 compact 基于下一次请求完整上下文的 input tokens，也就是 system、tools、messages 等合起来的长度。不是基于 UI 里的累计 token。用户手动 `/compact` 会强制压缩一次。

### 为什么 Plan 不强制执行？

因为 coding 任务中工具结果经常会改变事实基础。强制 step executor 容易让 agent 在错误计划上越走越远。当前把 plan 作为 guidance，保留模型根据工具结果调整的能力。

### eval 和单元测试有什么区别？

单元测试验证模块行为，通常不真实调用模型。eval 验证 agent 端到端能力，会调用真实 agent loop，在隔离 workspace 中执行任务，再用 checks 验证结果和副作用。

### 怎么防止 agent 乱改文件？

一方面文件工具受 `workdir` 限制，另一方面 eval 里有 `modified_files_only` 和 `modified_files_none_of` 检查。Plan/Build 也给复杂任务增加确认边界。

### 如果模型输出结构化 JSON 失败怎么办？

结构化输出由 `create_structured()` 处理，会把 Pydantic JSON Schema 附到 system prompt。如果返回不符合 schema，会追加纠错消息重试一次。失败后抛出结构化错误，调用方可以 fallback 或提示失败。

## 30 秒结尾总结

这个项目我重点做的不是某个单点工具，而是把 coding agent 需要的工程能力串成一个完整 runtime：模型适配、工具闭环、session 状态、上下文压缩、计划确认、安全边界和自动评测。

它解决的是“怎么让 LLM 在本地可控地完成真实工程任务，并且能复盘、能恢复、能验证”的问题。

如果后续继续优化，我会重点做三件事：第一，把 Plan 从 guidance 升级成可选 step executor；第二，把 history markdown 扩展成检索式长期记忆；第三，扩大 eval suite，用更多真实项目任务持续回归不同模型和 prompt 策略。
