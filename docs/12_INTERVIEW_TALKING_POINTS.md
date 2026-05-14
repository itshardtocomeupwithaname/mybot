# 实习面试项目话术笔记

## 一分钟项目介绍

`mybot` 是我做的一个 local-first AI coding agent。它不是简单封装一次大模型对话，而是实现了一套本地 agent runtime：用户通过 CLI 或 QQ 远程入口提出任务，系统会维护多会话历史，构造 system prompt，通过统一 LLM adapter 调用 Anthropic 或 OpenAI-compatible 模型；当模型返回工具调用时，runtime 会在受限 `workdir` 中执行 shell、搜索、文件读写、patch、网页和桌面工具，再把工具结果回填给模型继续推理。

项目重点解决了真实 coding agent 中几个工程问题：工具调用编排、安全边界、长会话上下文压缩、多模型适配、会话持久化、Plan/Build 双模式和 task-based 自动评测。

## 三分钟架构讲解

可以按这条链路讲：

1. 入口层：`cli` 提供 Typer/Rich REPL，`remote/transports` 支持 QQ 等远程消息。
2. 配置层：`app.config` 加载 `Settings`，包含模型档案、workdir、state_dir、server 和工具配置。
3. Prompt 层：`app.prompt` 注入当前时间、模型、工作区、安全规则、用户画像和 skills 规则。
4. 会话层：`sessions` 把每个对话保存成 JSONL，支持多会话切换和重启恢复。
5. Runtime 层：`runtime.agent_loop` 负责模型请求、流式输出、工具调用循环和异常兜底。
6. 工具层：`tools.registry` 把 schema 和 handler 注册给模型和 runtime，所有路径工具限制在 workdir 内。
7. LLM 层：`llm` 把 Anthropic 和 OpenAI-compatible 统一成 `LLMClient` 接口。
8. 压缩层：`compaction` 处理长会话 token 膨胀。
9. Eval 层：`eval` 在隔离工作区跑真实任务，用自动 checks 输出报告。

## 最值得讲的技术亮点

### 1. Agent 工具调用闭环

核心文件：`src/mybot/runtime/agent.py`、`src/mybot/runtime/agent_tools.py`、`src/mybot/tools/registry.py`

讲法：

> 模型不是直接执行工具，而是返回结构化的 `tool_use`。runtime 根据工具名从 registry 找 handler，在本地执行后，把结果包装成 `tool_result` 追加回 session，再次请求模型。这个循环一直持续到模型不再请求工具。这样模型负责决策，宿主负责真实执行和安全边界。

可强调：这是 agent 和普通 ChatBot 的核心区别。

### 2. 统一 LLM Adapter

核心文件：`src/mybot/llm/adapter.py`、`src/mybot/llm/openai_adapter.py`、`src/mybot/llm/anthropic_adapter.py`

讲法：

> 我定义了 `LLMClient`、`LLMResponse`、`TextBlock`、`ToolUseBlock` 等统一抽象。agent loop 不关心底层是 Anthropic 还是 OpenAI-compatible。OpenAI-compatible 还处理了 usage 字段位置不稳定、429 限流重试、thinking mode 的 `reasoning_content` 回传等真实兼容性问题。

可强调：这体现了对 provider 差异和工程鲁棒性的处理。

### 3. 长会话上下文压缩

核心文件：`src/mybot/compaction/auto.py`、`src/mybot/compaction/micro.py`、`src/mybot/compaction/estimate.py`

讲法：

> coding agent 很容易因为工具输出和文件内容导致 token 爆炸。我做了三层压缩：micro 每轮压缩较早的大型工具结果；auto 在超过阈值时把旧对话摘要到 Markdown history，并把 rolling summary 放进 session metadata；manual 支持用户或模型主动 compact。这比简单保留最近 N 条更能保留早期约束和设计决策。

### 4. Workdir 沙箱和远程安全

核心文件：`src/mybot/tools/filesystem.py`、`src/mybot/tools/paths.py`、`src/mybot/runtime/message_router.py`

讲法：

> agent 能运行命令和改文件，所以我把路径类工具都限制在 `workdir` 内，拒绝路径穿越。远程 QQ 入口还做了 allowed_users 白名单和群聊 mention 检查，防止任意用户触发本机工具能力。

### 5. Task-based Eval

核心文件：`src/mybot/eval/runner.py`、`src/mybot/eval/checks.py`、`eval/suites/`

讲法：

> 我没有只靠 demo 判断 agent 能力，而是做了 task-based eval。每个任务在隔离工作区执行，agent 完成后通过自动 checks 验证，例如 smoke test 是否通过、文件是否生成、是否只修改允许文件。最后输出 report.json 和 report.md，可以作为回归测试。

## STAR 表达示例

### 场景：长会话 token 膨胀

S：coding agent 在真实任务中会频繁读取文件、运行测试，工具结果很长，历史很快超过上下文窗口。

T：需要在不丢关键任务信息的情况下控制 token 成本。

A：我设计了 micro/auto/manual 三层 compaction。micro 压缩旧工具结果；auto 超阈值时用模型摘要旧历史并写入 history markdown；session metadata 保存 rolling summary 和 last_consolidated 游标。

R：长会话可以继续推进，不会因为工具输出膨胀立刻失效，同时用户还能在 history 文件里审计摘要内容。

### 场景：多 provider 兼容

S：项目需要同时支持 Anthropic 和 OpenAI-compatible 模型，而不同 provider 工具调用、流式输出、usage 和错误格式都不同。

T：上层 agent loop 不能到处写 provider 分支。

A：我抽象了 `LLMClient` 和统一响应块，由具体 adapter 转换 provider 原始格式。并在 adapter 层处理 429 重试、usage fallback、`reasoning_content` 回传。

R：runtime 面向统一接口编程，后续新增 provider 或修复兼容问题不会影响主 agent loop。

### 场景：远程入口安全

S：QQ 远程入口可以触发 agent，而 agent 有 shell 和文件工具。

T：必须避免未授权用户远程操作本机。

A：MessageRouter 增加 allowed_users 白名单、openid discovery、群聊 mention 检查；远程 slash command 单独限制能力集合。

R：远程入口可用，同时不会把本地自动化能力暴露给任意用户。

## 高频面试问题

### 这个项目最复杂的地方是什么？

最复杂的是把 LLM 的不确定输出变成可控的工程流程。比如工具调用必须有 schema、handler、结果回填和错误处理；长会话不能简单截断；不同 provider 的格式也要统一。核心难点不是调用模型，而是 runtime 编排和边界控制。

### 如果模型调用工具失败怎么办？

工具 handler 会返回错误字符串作为 `tool_result`，模型下一轮能看到失败原因并调整策略。prompt 也要求不要盲目重复同一个失败调用。宿主侧还会截断超长工具结果，避免错误日志撑爆上下文。

### 如何保证 agent 不乱改文件？

几个层面：路径工具限制在 workdir；eval 中有 modified_files_only 和 readonly checks；prompt 要求先搜索阅读再编辑；推荐使用 apply_patch 做局部改动；远程入口有白名单限制。

### 为什么需要 Plan/Build？

复杂任务直接执行风险高。Plan mode 先生成方案和风险提示，不改文件；用户批准后 Build mode 才执行，并把计划作为 system guidance 注入。这提高了可控性，也符合真实工程中先设计再实现的流程。

### eval 怎么证明 agent 真的完成任务？

eval 会创建隔离工作区，运行完整 agent loop，然后用自动 checks 验证结果：命令是否通过、文件是否存在、内容是否符合要求、修改范围是否合规。比人工看最终回答更可靠。

### 项目还有哪些不足？

可以诚实回答：

- 权限系统还可以更细，例如按工具、目录、远程用户分级授权。
- eval 任务规模还可以扩展，覆盖更多语言和框架。
- 可观测性还可以增强，例如 trace UI、工具耗时图、token 成本趋势。
- 远程 transport 目前以 QQ 为主，可以扩展 Web UI、企业微信、飞书等。

## 模块速记表

| 模块 | 一句话 |
| --- | --- |
| `app` | 配置、prompt、日志、AGENTS、skills 的基础设施层 |
| `cli` | 本地 REPL、slash command、配置向导、Plan/Build 入口 |
| `runtime` | agent 主循环、工具执行、远程路由、token 统计 |
| `llm` | Anthropic/OpenAI-compatible 的统一 adapter |
| `tools` | 文件、搜索、shell、web、patch、desktop、skills 等执行能力 |
| `sessions` | 多会话 JSONL 持久化和恢复 |
| `compaction` | 长会话工具结果和历史摘要压缩 |
| `planning` | 结构化计划和 Plan/Build 工作流 |
| `remote` | QQ 服务、MCP 管理、远程入口安全 |
| `eval` | 隔离工作区中的 task-based 自动评测 |

## 简历项目描述参考

可以写成：

> 设计并实现 local-first AI coding agent，支持 CLI/QQ 远程入口、工具调用编排、会话持久化、多模型 adapter、上下文压缩和 task-based eval。基于统一 `LLMClient` 抽象适配 Anthropic 与 OpenAI-compatible API，实现 shell/filesystem/search/web/patch 等受限 workdir 工具，支持多轮 tool-use 闭环；通过 micro/auto/manual compaction 控制长会话 token 成本；构建隔离工作区 eval runner，用自动 checks 验证工程任务完成度和修改边界。

## 面试自我介绍中如何引出项目

可以这样衔接：

> 我最近主要做了一个 AI coding agent 项目 mybot。因为我不想只做一个调用大模型 API 的聊天壳，所以重点放在 agent runtime 的工程化上，包括工具调用、安全边界、会话持久化、上下文压缩和自动评测。这个项目比较能体现我对后端架构、LLM 应用工程和测试验证的理解。

## 按岗位方向强调不同点

### 后端实习

重点讲：

- 模块分层和依赖方向。
- 配置系统和多模型档案。
- 工具 registry 和 handler factory。
- session JSONL 持久化。
- eval runner 和自动 checks。

推荐表达：

> 这个项目后端侧的重点是把 LLM 能力封装成稳定 runtime。我做了配置加载、状态持久化、工具注册、provider adapter 和 eval runner，整体类似一个有状态任务执行系统。

### AI 应用/Agent 实习

重点讲：

- agent tool-use loop。
- LLM adapter。
- prompt 和 AGENTS/USER/skills 上下文策略。
- compaction。
- Plan/Build。

推荐表达：

> 这个项目重点解决 agent 从 demo 到可用系统之间的问题，比如工具调用闭环、上下文管理、provider 兼容和任务评测。

### 测试/平台实习

重点讲：

- task-based eval。
- checks 设计。
- 隔离工作区。
- report.json/report.md。
- 修改范围检测。

推荐表达：

> 我把 agent 能力验证做成 task-based eval，而不是只看人工 demo。每个任务都有自动检查和隔离工作区，可以作为回归保护。

## 模拟问答

### Q1：你这个项目里最核心的函数是什么？

A：最核心的是 `runtime.agent.agent_loop()`。它是 agent 状态机：调用模型流式接口，保存 assistant 响应；如果模型返回工具调用，就执行工具并把结果写回 session，再继续请求模型，直到模型结束。围绕它拆出了 context、stream 和 tools 三层，分别处理上下文压缩、流式输出和工具执行。

### Q2：你怎么处理模型上下文越来越长？

A：我做了三层 compaction。第一层 micro，每轮压缩较早的大型工具结果；第二层 auto，当 token 估算超过阈值时，把较老消息摘要到 `state_dir/history/*.md`，并把 rolling summary 写入 session metadata；第三层 manual，用户或模型可以主动触发 compact。这样不是简单丢弃历史，而是在保留关键决策和最近原文的前提下控制 token。

### Q3：如果 OpenAI-compatible provider 和 OpenAI 官方不完全一致怎么办？

A：我把 provider 差异封装在 llm adapter。比如 usage 字段位置不稳定，就做多位置 fallback；429 限流就在 adapter 层指数退避；DeepSeek/小米 thinking mode 的 `reasoning_content` 要求回传，就在 response 提取、session 持久化和下一轮请求转换三层都保留这个字段。

### Q4：远程 QQ 入口会不会有安全风险？

A：会，所以我做了多层限制。首先 remote router 检查 allowed_users，不在白名单的 sender 直接拒绝；群聊默认要求 mention；远程 slash command 只暴露安全子集；真正的文件工具也只允许在 workdir 内操作，不能随意读写宿主机路径。

### Q5：为什么要做 eval？

A：agent 很容易“说自己完成了”，但实际没改对文件或测试没过。所以我做了 task-based eval。它会在隔离工作区跑真实 agent loop，然后用 checks 验证 smoke test、文件内容、修改范围和工具使用。这样可以作为 prompt、adapter、tools 修改后的回归测试。

### Q6：项目中你最满意的设计取舍是什么？

A：我比较满意的是 LLM adapter 和 runtime 的分离。agent loop 只关心统一的 `LLMResponse`，不关心底层 provider 格式。这样我修 OpenAI-compatible 的 reasoning_content、usage 或 429 问题时，不需要改主 agent loop，系统边界比较清晰。

### Q7：如果让你继续优化，会做什么？

A：我会优先做三件事。第一是更细的权限系统，比如按工具、目录、远程用户授权；第二是更好的可观测性，比如每轮 trace、工具耗时和 token 趋势；第三是扩展 eval 任务，覆盖更多真实框架和 bug 类型。

## 讲项目时避免的问题

- 不要只说“调用了大模型 API”，要强调 runtime、工具、安全、状态、评测。
- 不要把所有亮点都堆在开场，先讲主链路，再根据追问展开。
- 不要说“完全安全”或“完全不会幻觉”，要说做了哪些边界和缓解。
- 不要只讲功能，要讲为什么这样设计，以及替代方案的缺点。
- 不要忽略失败处理，面试官很关注异常场景。

## 建议背诵的核心句子

- 这个项目的难点不是调用模型，而是把模型输出变成可控、可恢复、可验证的工程流程。
- agent loop 只做状态机，provider 差异放在 LLM adapter，工具执行放在 registry 和 handlers。
- prompt 是行为指导，host-side 的路径校验、白名单和 eval checks 才是工程边界。
- compaction 不是简单截断，而是用工具结果压缩、历史摘要和最近原文 tail 组合控制上下文。
- eval 不是 benchmark 炫技，而是 agent runtime 的回归保护。

## 面试前 10 分钟复习顺序

1. 先看 `00_PROJECT_ARCHITECTURE.md`，记住整体链路。
2. 再看 `03_RUNTIME_MODULE.md`，掌握 `agent_loop()`。
3. 再看 `04_LLM_MODULE.md`，准备 provider 适配追问。
4. 再看 `05_TOOLS_MODULE.md`，准备工具和安全边界。
5. 再看 `07_COMPACTION_MODULE.md`，准备长会话问题。
6. 最后看本文件的模拟问答。

## 简历 bullet 版本

如果简历空间有限，可以拆成 3 条：

- 实现 local-first AI coding agent runtime，支持 CLI/QQ 入口、多会话 JSONL 持久化、Plan/Build 双模式和多轮 tool-use 执行闭环。
- 设计统一 `LLMClient` adapter 层，兼容 Anthropic 与 OpenAI-compatible API，处理流式输出、工具调用转换、usage fallback、429 重试和 thinking mode `reasoning_content` 回传。
- 构建 workdir 沙箱工具系统和 task-based eval runner，支持 shell/filesystem/search/web/patch 等工具，并通过隔离工作区、自动 checks 和修改范围检测验证 agent 工程任务能力。
