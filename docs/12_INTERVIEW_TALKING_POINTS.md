# 12 面试话术：按项目流程讲清楚 mybot

## 最推荐的讲法顺序

不要一上来堆模块名。按一次真实任务怎么跑来讲：

1. 用户通过 CLI 或 QQ 输入任务。
2. 系统找到当前 session，把用户消息写入历史。
3. app 模块生成包含工作区、安全规则和工具策略的 system prompt。
4. runtime 进入 agent loop。
5. 请求模型；模型可能返回文本，也可能返回 `tool_use`。
6. 如果返回工具调用，tools registry 找到 handler，在 workdir 内执行。
7. 工具结果写回 session，模型继续下一轮推理。
8. 长任务中 compaction 控制上下文膨胀。
9. 任务结束后 session 持久化。
10. eval 用隔离 workspace 和 checks 验证 agent 是否真的完成任务。

## 30 秒介绍

> mybot 是我做的一个 local-first AI Coding Agent runtime。它不是简单调用一次大模型，而是维护 session，调用统一 LLM adapter；如果模型返回工具调用，runtime 就在受限 workdir 内执行 shell、文件读写、搜索、patch、web 等工具，并把结果回填给模型继续推理。为了支持真实工程任务，我还做了多会话 JSONL 持久化、Plan/Build 双模式、micro/auto/manual 上下文压缩、MCP/subagent/QQ remote 扩展和 task-based eval。

## 1 分钟介绍

> 项目主链路是 agent loop。用户输入任务后，CLI 或 remote router 会把消息写入当前 session，然后 runtime 准备上下文并请求模型。模型如果返回文本，就保存并结束；如果返回 `tool_use`，runtime 会通过 tools registry 执行对应工具，比如 grep 搜代码、read_file 读文件、apply_patch 改代码、bash 跑测试，再把 tool_result 写回 session，继续请求模型。LLM adapter 屏蔽 Anthropic 和 OpenAI-compatible 差异，sessions 负责持久化，compaction 处理长上下文，eval 在隔离工作区用自动 checks 验证结果。

## 2 分钟介绍

> mybot 的目标是把 LLM 从聊天能力变成可约束、可恢复、可评测的本地工程任务执行系统。架构上我把它拆成入口层、运行时层、工具层、模型适配层、状态层和评测层。入口层包括 CLI 和 QQ remote；runtime 的 `agent_loop()` 是核心状态机；tools registry 负责模型可见 schema 和本地 handler；llm adapter 统一不同 provider；sessions 用 JSONL 保存多会话；compaction 用 micro/auto/manual 处理长会话；eval 用 task.json、seed workspace 和 checks 做端到端验证。
>
> 一次任务里，模型会先根据 system prompt 和历史决定是否调用工具。工具执行在宿主侧完成，并受 workdir 限制。工具结果回填后模型继续推理，直到完成任务。这样它能完成搜索代码、读取文件、修改代码、运行测试和根据错误继续修复的闭环。

## 最值得讲的亮点

### 1. Agent tool-use loop

讲法：

> 模型不直接执行工具，而是返回结构化 `tool_use`。runtime 查 registry 执行本地 handler，再把 `tool_result` 写回 session。模型下一轮看到真实工具结果后继续推理。这是 agent 和普通 ChatBot 的核心区别。

### 2. Workdir 安全边界

讲法：

> prompt 只能指导模型，真正的边界在宿主侧。文件、搜索、patch 等路径工具都围绕 workdir 解析并拒绝越界。remote 入口还有 allowed_users 和 discovery mode，避免未授权用户远程触发本机工具。

### 3. 长上下文 compaction

讲法：

> coding agent 的工具输出会快速膨胀。我做了三层 compaction：micro 每轮压缩旧 tool_result；auto 超 token 阈值时把旧历史摘要到 history markdown；manual 允许用户或模型主动 compact。它不是简单截断，而是保留早期语义和最近原文 tail。

### 4. LLM adapter

讲法：

> Anthropic 和 OpenAI-compatible 在消息、工具、stream、usage、reasoning 字段上都不同。我用统一 `LLMClient` 和 `LLMResponse` 把差异封装起来，让 agent loop 不依赖具体 provider。

### 5. Task-based eval

讲法：

> 我没有只靠 demo，而是做了 task-based eval。每个任务复制 seed 到隔离 workspace，运行真实 agent loop，然后用 checks 验证 smoke test、文件存在、工具使用和修改范围。这样能证明 agent 是否真的完成任务。

## 高频问题

### Q1：这个项目最核心的函数是什么？

`runtime.agent.agent_loop()`。它是 agent 状态机：请求模型、保存响应、判断工具、执行工具、回填结果、继续循环。

### Q2：和普通 ChatGPT wrapper 有什么区别？

普通 wrapper 是 `user -> model -> answer`。mybot 是 `user -> model -> tool_use -> host executes -> tool_result -> model -> final answer`，还包括 session、workdir 沙箱、compaction 和 eval。

### Q3：如何保证不乱改文件？

路径工具受 workdir 限制，shell 有风险判断和审批策略，eval 里有 `modified_files_only`、`modified_files_none_of`，Plan/Build 也降低直接误改风险。

### Q4：模型一直调用工具怎么办？

有 request limit 和 eval 阶段预算；工具失败会返回错误结果，prompt 要求不要盲目重复；工具调用轨迹也会进 report 方便复盘。

### Q5：为什么要做 Plan/Build？

复杂任务直接执行风险高。Plan mode 只生成方案，Build mode 才执行。计划保存在 session metadata，批准后作为 system guidance 注入。

### Q6：为什么要做 eval？

agent 很容易说自己完成了，但实际可能没改对或乱改文件。eval 用自动 checks 验证结果，适合作为 prompt、adapter、tools 改动后的回归保护。

### Q7：项目不足是什么？

可以说：

- 权限系统还可以更细，如按工具、目录、远程用户授权。
- eval 任务可以覆盖更多真实仓库和语言。
- 可观测性可以增强，如 trace UI、工具耗时和 token 趋势。
- subagent 调度可以更智能，减少不必要请求。

## 简历 bullet 可用表达

- 设计并实现 local-first AI Coding Agent runtime，支持 CLI/QQ 入口、多会话 JSONL 持久化、Plan/Build 双模式和多轮 tool-use 执行闭环。
- 设计统一 `LLMClient` adapter 层，兼容 Anthropic 与 OpenAI-compatible API，处理流式输出、工具调用转换、usage fallback、429 重试和 thinking mode 字段回放。
- 构建 workdir 沙箱工具系统，支持 shell/filesystem/search/web/patch/desktop/skills/MCP 等工具，并通过 registry 统一 schema 和 handler。
- 实现 micro/auto/manual 三层上下文压缩，控制长任务中的工具输出和历史消息膨胀。
- 构建 task-based eval runner，通过隔离工作区、自动 checks 和修改范围检测验证 agent 工程任务能力。

## 面试前 10 分钟复习顺序

1. `00_PROJECT_ARCHITECTURE.md`：先记住完整请求链路。
2. `03_RUNTIME_MODULE.md`：掌握 `agent_loop()`。
3. `05_TOOLS_MODULE.md`：掌握工具 schema/handler 和 workdir 沙箱。
4. `07_COMPACTION_MODULE.md`：准备长上下文问题。
5. `10_EVAL_MODULE.md`：准备如何证明 agent 有效。
6. 本文件：背 30 秒、1 分钟、2 分钟版本。
