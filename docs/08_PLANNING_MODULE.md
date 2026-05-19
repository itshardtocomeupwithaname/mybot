# 08 planning 模块：Plan/Build 如何让执行更可控

## 在主流程中的位置

planning 发生在普通 agent 执行之前。它不替代 `agent_loop()`，而是给复杂任务增加“先规划、再执行”的交互层。

主流程位置：

```text
user switches to plan mode
 -> planning generates draft plan
 -> plan stored in session metadata
 -> user approves via /build or Tab
 -> build mode injects plan into system prompt
 -> runtime.agent_loop executes normally
```

## 这个模块解决什么问题

复杂工程任务如果直接执行，容易出现：

- 没理解需求就改代码。
- 修改范围扩大。
- 用户还没确认方案。
- 多步骤任务中途跑偏。

Plan/Build 把“想清楚”和“动手做”分开。

## 关键文件

| 文件 | 职责 |
| --- | --- |
| `planning/intent.py` | 判断用户意图和任务类型 |
| `planning/planner.py` | 生成计划、解析计划、格式化计划注入 system |
| `planning/structured.py` | Pydantic schema 约束结构化输出 |
| `planning/progress.py` | 判断计划进度 |
| `cli/plan_handlers.py` | CLI 模式切换、保存、批准、清除、replan |

## 核心数据结构

计划不是普通文本，而是结构化对象：

- `AgentPlan.goal`：任务目标。
- `AgentPlan.steps`：步骤列表。
- `PlanStep.description`：做什么。
- `PlanStep.expected_outcome`：这步完成后应该怎样。
- `PlanStep.suggested_tools`：建议工具。
- `PlanStep.target_files`：目标文件。
- `PlanStep.verification_hint`：如何验证。
- `PlanStep.done_when`：完成标准。
- `risk_notes`：风险提示。

这让计划既能给人看，也能被程序保存和注入。

## Plan mode 流程

1. 用户按 Tab 或输入 `/plan`。
2. CLI 进入 plan mode。
3. 用户描述需求。
4. `create_plan_text()` 生成中文计划草案。
5. `parse_plan_text()` 或 `create_plan()` 得到结构化 `AgentPlan`。
6. 计划保存到当前 session metadata，状态为 draft。
7. 用户 `/build` 或 Tab 批准计划。
8. build mode 将计划注入 system prompt。
9. 主 agent loop 正常执行工具任务。

## plan 是怎么生成的

交互式 CLI 的 plan mode 走的是“两阶段生成”：

```text
user query
  -> classify_intent(query)
  -> create_plan_text() 生成中文计划草案并流式展示
  -> parse_plan_text() 把中文计划转成 AgentPlan JSON
  -> session.metadata["current_plan"] = AgentPlan JSON
  -> session.metadata["plan_status"] = "draft"
```

为什么分两阶段：

- 第一阶段 `create_plan_text()` 用流式输出，让用户立刻看到中文计划草案。
- 第二阶段 `parse_plan_text()` 把自然语言计划转成结构化 `AgentPlan`，方便保存、批准、注入和进度判断。

生成计划前会先调用 `classify_intent(query)` 得到 `IntentPolicy`：

- `intent`：任务类型，例如 `code_edit`、`project_build`、`debug_fix`。
- `needs_tools`：是否需要工具。
- `needs_plan`：是否适合计划。
- `allow_edits`：是否允许编辑。
- `should_run_verification`：是否应该验证。
- `reason`：分类理由。

`classify_intent()` 优先走规则判断；规则置信度低时，才用 LLM fallback 生成结构化意图 JSON。

当前 `IntentType` 有 6 种：

| intent | 含义 | 常见触发词 |
| --- | --- | --- |
| `chat` | 普通聊天或不明确请求 | `hi`, `hello`, `你好`, `谢谢`，或规则判断不明确 |
| `code_explain` | 解释、总结、分析代码 | `解释`, `总结`, `分析`, `怎么看`, `说明`, `explain`, `summarize`, `what does` |
| `code_edit` | 修改已有代码 | `修改`, `添加`, `重构`, `优化`, `rename`, `refactor`, `update`, `add` |
| `project_build` | 实现、开发、创建项目或功能 | `实现`, `开发`, `做一个`, `从零`, `项目`, `web app`, `implement`, `build`, `create app` |
| `debug_fix` | 修复 bug 或报错 | `修复`, `bug`, `报错`, `traceback`, `error`, `failed`, `failing`, `fix`, `debug` |
| `eval_task` | 评测或 benchmark 任务 | `eval`, `评测`, `benchmark` |

每个 intent 会生成一个 `IntentPolicy`：

```python
intent: IntentType
needs_tools: bool
needs_plan: bool
allow_edits: bool
should_run_verification: bool
confidence: float
reason: str
```

当前规则策略：

| intent | needs_tools | needs_plan | allow_edits | should_run_verification |
| --- | --- | --- | --- | --- |
| `eval_task` | true | true | true | true |
| `debug_fix` | true | true | true | true |
| `project_build` | true | true | true | true |
| `code_edit` | true | false | true | true |
| `code_explain` | true | false | false | false |
| `chat` | false | false | false | false |

分类逻辑：

1. 先走 `classify_intent_rule_based()`。
2. 如果规则置信度 `>= 0.75`，直接使用规则结果。
3. 如果置信度不足，并且传入了 LLM client，则调用 `classify_intent_with_llm()`。
4. LLM fallback 失败时，继续使用规则结果。

所以 `IntentType` 只表示任务类型；真正影响后续行为的是 `IntentPolicy`，它告诉 planning 是否需要计划、是否允许编辑、是否应该验证。

### intent 置信度怎么算

当前 intent 的 `confidence` 不是模型概率，也不是统计学习结果，而是规则分类时手写的固定分值。

阈值是：

```python
RULE_CONFIDENCE_THRESHOLD = 0.75
```

规则分类命中关键词后，会直接返回对应的固定 confidence：

| 命中类型 | confidence | 说明 |
| --- | --- | --- |
| `eval_task` | `0.9` | 命中 `eval`、`评测`、`benchmark` |
| `debug_fix` | `0.9` | 命中 `修复`、`bug`、`报错`、`traceback`、`error`、`fix` 等 |
| `project_build` | `0.9` | 命中 `实现`、`开发`、`项目`、`implement`、`build` 等 |
| `code_edit` | `0.8` | 命中 `修改`、`添加`、`重构`、`rename`、`refactor`、`update` 等 |
| `code_explain` | `0.75` | 命中 `解释`、`总结`、`分析`、`explain`、`summarize` 等 |
| 明确 `chat` | `0.85` | 命中 `hi`、`hello`、`你好`、`谢谢` |
| ambiguous fallback | `0.4` | 没有命中明确规则时，保守归为 chat |

判断逻辑可以理解为：

```python
policy = classify_intent_rule_based(text)
if policy.confidence >= RULE_CONFIDENCE_THRESHOLD:
    return policy
return classify_intent_with_llm(...)
```

因此当前大多数明确关键词命中都会直接采用规则结果；只有没有命中明确规则、置信度为 `0.4` 的模糊请求，才会进入 LLM fallback。`code_explain` 的 `0.75` 正好等于阈值，所以也不会 fallback。

这个 confidence 更像“规则可靠度标签”，不是用户意图的真实概率。

`create_plan_text()` 的输入内容是：

```text
Goal:
{user_goal}

Intent: {policy.intent.value}
Reason: {policy.reason}
Workspace hint:
{workspace_hint}
```

其中 `workspace_hint` 当前是 `settings.workdir` 字符串，不会先读取项目文件。也就是说，普通 plan mode 生成计划时不执行工具、不扫描代码，只根据用户需求、意图分类和工作区路径生成高层计划。

生成出来的 `AgentPlan` 会保存到当前 session metadata：

```python
session.metadata["current_plan"] = plan.model_dump(mode="json")
session.metadata["plan_status"] = "draft"
```

用户按 Tab 或输入 `/build` 后，draft 会变成 approved：

```python
session.metadata["plan_status"] = "approved"
session.metadata["mode"] = "build"
```

## 生成 plan 的提示词

### 1. 意图分类提示词

规则分类置信度不够时，`classify_intent_with_llm()` 会使用这个 system prompt：

```text
You classify a user request for a local coding agent.
Return only JSON matching the schema. Prefer conservative classification and do not invent user intent.
```

用户消息：

```text
User request:
{text}
```

实际发送时，`create_structured()` 会在 system prompt 后追加 JSON Schema 约束：

```text
Return only valid JSON matching this JSON Schema. Do not wrap it in markdown.
{IntentPolicy JSON Schema}
```

这个提示词大概在说：只判断用户请求类型，不要脑补需求，输出必须是符合 `IntentPolicy` schema 的 JSON。

### 2. 中文计划草案提示词

交互式 plan mode 先调用 `create_plan_text()`，system prompt 是：

```text
You are in plan mode for a local coding assistant.
Do not execute or claim code changes. Produce a concise Chinese implementation plan for the user's goal.
Use this format:
目标：...

步骤：
1. ...
2. ...

风险提示：
- ...

If there are no special risks, omit the risk section.
```

用户消息：

```text
Goal:
{user_goal}

Intent: {policy.intent.value}
Reason: {policy.reason}
Workspace hint:
{workspace_hint}
```

这个提示词大概在说：当前是 plan mode，只能规划，不能声称已经改代码；用中文输出简洁实施计划；格式包括目标、步骤、风险提示；没有特殊风险就不要硬写风险段。

### 3. 中文计划转结构化 JSON 提示词

`parse_plan_text()` 会把第一阶段生成的中文计划转成 `AgentPlan`：

```text
Convert the following Chinese plan text into JSON matching the AgentPlan schema.
Keep the goal, ordered steps, expected outcomes, and risk notes. Return only JSON.
```

用户消息就是上一阶段输出的 `plan_text`。

实际发送时，同样会追加 schema 约束：

```text
Return only valid JSON matching this JSON Schema. Do not wrap it in markdown.
{AgentPlan JSON Schema}
```

这个提示词大概在说：不要重新发挥，只把中文计划转换为结构化计划对象，保留目标、有序步骤、预期结果和风险。

### 4. 直接结构化计划提示词

有些非交互路径会直接调用 `create_plan()`，例如 eval 策略里先生成 approved plan。这条路径不会先流式输出中文草案，而是直接要求 JSON：

```text
You are a planning agent for a local coding assistant.
Break the user's goal into 3-6 concrete, ordered steps. Use natural phases, not tiny file-by-file steps.
Code tasks should include verification. If there are constraints such as not modifying tests, put them in risk_notes.
For each step, include likely target_files, a short verification_hint, and a concise done_when condition when possible.
Return only JSON matching the schema.
```

用户消息：

```text
Goal:
{user_goal}

Intent: {policy.intent.value}
Reason: {policy.reason}
Workspace hint:
{workspace_hint}
```

`create_structured()` 仍会追加 `AgentPlan` JSON Schema。

这个提示词大概在说：把用户目标拆成 3 到 6 个有序阶段，不要拆成过细的逐文件步骤；代码任务必须包含验证；如果有约束就写入风险；每一步尽量给出目标文件、验证提示和完成标准。

### 5. replan 提示词

如果 approved plan 执行时连续停留在同一步，CLI 会最多触发一次 `_replan_current_plan()`，底层调用 `replan()`：

```text
Revise the current plan for a local coding assistant.
Keep the original goal, incorporate new evidence, avoid repeating completed work, and return only JSON matching the schema.
```

用户消息：

```text
Goal:
{user_goal}

Current plan:
{current_plan.model_dump_json()}

Progress summary / replan reason:
{progress_summary}
```

这个提示词大概在说：不要推翻用户原始目标；根据新证据修订计划；已经完成的工作不要重复；输出仍然必须是 `AgentPlan` JSON。

## 为什么计划只作为 guidance

当前设计没有做强制 step executor，而是把计划格式化后注入 system prompt。

优点：

- 不破坏主 agent loop。
- 模型可以根据真实工具结果调整方案。
- 实现轻量，适合 coding 任务的不确定性。

缺点：

- 计划不是硬约束，仍依赖模型遵循。
- 如果未来需要更强可控性，可以增加 step executor。

## Plan/Build 状态为什么放 session metadata

因为不同会话可能有不同任务计划。如果放全局变量，切换 session 会互相污染。

session metadata 中保存：

- 当前模式。
- 当前计划。
- 计划状态：draft / approved / consumed。
- 当前执行进度。

## 和 runtime 的关系

runtime 不理解 plan 细节。它只接收已经构造好的 system prompt 和 session messages。

这让主 loop 保持稳定：

```text
message -> model -> tool -> result -> repeat
```

Plan/Build 只影响执行前的上下文，不改变工具调用闭环。

## 面试讲法

> planning 模块实现 Plan/Build 双模式。Plan mode 下用户提出需求，系统只生成结构化计划，不执行工具、不改文件。计划包含步骤、目标文件、建议工具、验证方式和风险点，保存在 session metadata 中。用户批准后切回 Build mode，计划会作为 system guidance 注入，主 agent loop 仍按正常工具闭环执行。这样复杂任务动手前有确认过程，降低误改风险。

## 常见追问

### 为什么 plan mode 不执行工具？

它的产品语义是先讨论方案。如果 plan mode 也能改文件，用户无法判断什么时候发生了真实修改。

### 为什么不强制按计划逐步执行？

coding 任务中工具结果可能推翻原计划。轻量 guidance 更灵活，未来可以在此基础上加 step executor。

### 结构化计划失败怎么办？

结构化输出有重试和 fallback 思路；计划是增强能力，不应让用户完全无法继续。
