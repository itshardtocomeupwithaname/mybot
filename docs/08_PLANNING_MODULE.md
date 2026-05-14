# planning 模块面试笔记

## 模块定位

`src/mybot/planning/` 和 `src/mybot/cli/plan_handlers.py` 支持 Plan/Build 双模式。它让用户可以先要求 agent 生成执行计划，再批准进入 build 模式执行，避免复杂任务一上来就改代码。

面试中可以说：planning 模块解决的是复杂工程任务的可控性。它不是替代 agent loop，而是在执行前提供结构化规划和用户确认。

## 关键源码

| 文件 | 作用 |
| --- | --- |
| `src/mybot/planning/intent.py` | 判断用户意图和任务类型 |
| `src/mybot/planning/planner.py` | 生成自然语言计划、解析结构化计划、格式化计划注入 system |
| `src/mybot/planning/structured.py` | 基于 Pydantic schema 的结构化 LLM 输出 |
| `src/mybot/planning/progress.py` | 根据执行过程判断计划进度 |
| `src/mybot/cli/plan_handlers.py` | CLI 模式切换、计划保存、批准、清除、replan |

## 核心数据结构

`planner.py` 中定义：

```python
class PlanStep(BaseModel):
    index: int
    description: str
    expected_outcome: str
    suggested_tools: list[str]
    target_files: list[str]
    verification_hint: str
    done_when: str

class AgentPlan(BaseModel):
    goal: str
    steps: list[PlanStep]
    risk_notes: list[str]
```

这使计划不仅是文本，还包含工具建议、目标文件、验证方式和完成条件。

## Plan mode 流程

1. 用户按 Tab 或输入 `/plan` 切到 plan 模式。
2. 用户描述需求。
3. CLI 调用 `create_plan_text()` 生成中文计划草案。
4. `parse_plan_text()` 或 `create_plan()` 得到结构化 `AgentPlan`。
5. 计划保存到当前 session metadata，状态为 `draft`。
6. 用户输入 `/build` 或切回 build 时批准计划。
7. build 模式执行时，`format_plan_for_system()` 把计划注入 system prompt。

## 计划注入

`format_plan_for_system(plan)` 会生成：

- Goal。
- Steps。
- Suggested tools。
- Target files。
- Done when。
- Verification hint。
- Risk notes。

最后还会提醒模型：计划是指导，可以根据工具结果调整，但不要跳过验证。

## 结构化输出

`structured.py` 使用 Pydantic schema 约束 LLM 输出。这样计划可以被程序读取和更新，而不是只有一段不可解析的自然语言。

这个设计适合面试讲“让 LLM 输出可控”：自然语言适合人读，结构化 schema 适合程序流转。

## 进度判断与 replan

执行过程中，如果有必要，可以根据进度摘要调用 `replan()`。它会保留原始 goal，结合新证据，避免重复已完成工作。

这体现了 planning 不是一次性的静态清单，而是可以随工具结果调整。

## 和其他模块的交互

- CLI 保存 plan 到 `session.metadata`。
- `app.prompt.system_prompt()` 可以结合已批准计划生成执行上下文。
- `runtime.agent_loop()` 不需要理解 plan，只执行已经注入的 guidance。
- LLM adapter 提供结构化生成所需的非流式接口。

## 设计亮点

- Plan/Build 分离提升复杂任务可控性。
- 计划结构化，便于保存、注入和后续进度判断。
- plan mode 不直接执行工具，降低误操作风险。
- 计划中包含 verification hint，强调工程任务闭环。

## 面试讲法

> planning 模块实现了类似 coding agent 的 Plan/Build 工作流。用户在 plan 模式下提出需求时，系统只生成计划，不会改代码。计划会被解析成 Pydantic 的 `AgentPlan`，包含步骤、目标文件、建议工具和验证方式。用户批准后，build 模式把计划格式化后注入 system prompt，让主 agent loop 按计划执行，但仍允许根据工具结果调整。

## 常见追问

### 为什么 planning 不直接控制 agent 每一步？

因为过强的外部控制会让主循环复杂化。当前设计把 plan 作为 guidance 注入，保持 agent loop 简洁，让模型结合实时工具结果执行。

### Plan mode 为什么不能改文件？

它的产品语义是“先讨论方案”。如果 plan mode 也能执行工具改代码，用户会难以判断什么时候真正发生了修改。

### 结构化计划失败怎么办？

`create_structured()` 有重试机制，必要时可以 fallback 到文本计划。结构化输出是增强，不应该让用户完全无法继续。

## Plan/Build 状态机

Plan/Build 可以理解成一个轻量状态机：

```text
build mode
  -> /plan or Tab
plan mode
  -> user describes goal
  -> generate draft plan
draft
  -> /build or Tab approve
approved
  -> build mode consumes plan as system guidance
consumed
  -> /clear-plan removes plan
```

这个状态机保存在 session metadata，因此每个会话有自己的计划生命周期。

## `create_plan_text()` 和 `create_plan()` 的区别

`create_plan_text()` 生成适合用户阅读的中文计划草案，支持流式输出。

`create_plan()` 直接生成结构化 `AgentPlan`，更适合程序内部使用。

`parse_plan_text()` 则把中文计划文本再转换成结构化 schema。

可以把它们理解成三种入口：

- 面向人：自然语言计划。
- 面向程序：结构化计划。
- 人机桥接：文本计划解析成结构化计划。

## `AgentPlan` 字段为什么这样设计

每个 `PlanStep` 不只是 description，还包含：

- `expected_outcome`：这一步完成后应该有什么结果。
- `suggested_tools`：给执行阶段的工具提示。
- `target_files`：帮助模型聚焦修改范围。
- `verification_hint`：提醒如何验证。
- `done_when`：定义完成标准。

这比普通 TODO list 更适合 coding agent，因为它把“做什么、动哪里、怎么验收”放在一起。

## 计划注入的位置

批准后的计划不会直接强制 agent 执行某个函数，而是通过 `format_plan_for_system()` 变成 system guidance。

优点：

- 不破坏主 agent loop。
- 模型仍能根据工具结果调整计划。
- 计划内容随 session 保存，切换回来还能继续。

缺点：

- 计划约束不是硬约束，仍依赖模型遵循。
- 如果需要更强控制，未来可以做 step executor。

## progress 判断的意义

`planning/progress.py` 可以用于判断当前执行是否推进了计划。它的目标不是完全替代人类判断，而是让系统能在长任务中知道：

- 哪些 step 可能已完成。
- 是否需要 replan。
- 是否重复执行同一步。

这属于 agent workflow 的增强能力。

## 面试 30 秒版本

> planning 模块实现 Plan/Build 双模式。Plan mode 只生成计划，不执行工具；计划会保存成 `AgentPlan`，包含步骤、目标文件、建议工具和验证提示。用户批准后，Build mode 把计划注入 system prompt，指导主 agent loop 执行。

## 面试 1 分钟版本

> 我没有让计划逻辑侵入 agent loop，而是放在 CLI 和 planning 模块。用户切到 plan mode 后，系统调用 LLM 生成中文计划，并解析成 Pydantic 的 `AgentPlan`。每个 step 包含 expected outcome、target files、suggested tools、verification hint 和 done_when。计划保存在 session metadata 中，批准后通过 `format_plan_for_system()` 注入执行上下文。这样主 loop 仍保持稳定，同时复杂任务执行前有明确方案和风险提示。

## 深挖追问：为什么不是自动强制逐步执行计划

可以回答：

> 当前设计更偏轻量 guidance。coding 任务中工具结果可能推翻原计划，如果强制逐步执行，反而会僵化。把计划注入 system 可以让模型遵循大方向，同时根据实际代码和测试结果调整。未来如果需要更强确定性，可以在此基础上增加 step executor。
