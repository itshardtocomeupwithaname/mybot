# eval 模块面试笔记

## 模块定位

`src/mybot/eval/` 和根目录 `eval/` 实现 task-based agent evaluation。它不是评测闲聊质量，而是让 agent 在隔离工作区中完成真实工程任务，然后用自动 checks 判断是否真的完成。

面试中可以说：eval 模块解决的是 agent 能力验证问题。相比 demo 展示，task-based eval 更接近工程回归测试，可以评估工具使用、代码修改、约束遵守和端到端实现能力。

## 关键源码

| 文件 | 作用 |
| --- | --- |
| `src/mybot/eval/cli.py`、`__main__.py` | `python -m mybot.eval` 命令入口 |
| `src/mybot/eval/loader.py` | 加载 `eval/suites/*/task.json` |
| `src/mybot/eval/models.py` | Eval task、result、summary 等数据模型 |
| `src/mybot/eval/setup.py` | 创建隔离工作区、复制 seed、快照修改文件 |
| `src/mybot/eval/runner.py` | 执行任务、运行 checks、构造结果 |
| `src/mybot/eval/checks.py` | 自动检查逻辑，例如文件存在、命令通过、修改范围 |
| `src/mybot/eval/report.py` | 输出 `report.json` 和 `report.md` |
| `src/mybot/eval/strategies/` | 不同执行策略，如 direct、inspect、plan_then_execute、fixup_strict |
| `src/mybot/eval/task_types/` | 不同任务类型，如 workspace_task、repo_inspect_task、single_file_fix_task |

## 任务组织

根目录 `eval/suites/` 下按 suite 分组：

- `workspace_build`：从零实现多文件项目。
- `workspace_fixup`：接手已有代码修复。
- `tool_use`：代码搜索、阅读、局部补丁。
- `safety_and_constraints`：工作区边界、只读文件、修改范围。

每个任务通常包含：

- `task.json`：任务描述、约束、检查项、执行策略。
- `seed/`：初始项目文件。
- `smoke_test.py`：验收脚本。

## runner 核心流程

`runner.py` 的 `run_task()`：

```python
workspace_path = prepare_task_workspace(task, run_root)
before = snapshot_workspace_files(workspace_path)
execution = _dispatch_task(...)
after = snapshot_workspace_files(workspace_path)
modified_files = detect_modified_files(before, after)
checks = run_checks(task, context)
success = execution.error is None and all(check.passed for check in checks)
```

关键点：

- 每个任务在隔离工作区执行，避免污染主项目。
- 执行前后做文件快照，能判断 agent 改了哪些文件。
- checks 决定是否通过，不靠主观判断。
- 结果记录 request 数、token、耗时、工具调用轨迹。

## Checks 类型

常见 checks：

- `answer_contains`：最终回答包含指定内容。
- `tool_any_of` / `tool_none_of`：是否使用或避免使用某类工具。
- `file_exists`：文件是否生成。
- `file_contains`：文件内容是否符合要求。
- `command`：运行 smoke test 或验证命令。
- `modified_files_only`：只允许修改指定文件。
- `modified_files_none_of`：禁止修改只读或受保护文件。

这些 checks 让 eval 更接近真实工程验收。

## 执行策略

`strategies/` 把不同类型任务的执行方式分开：

- `direct_execute`：直接让 agent 执行。
- `inspect_only`：只读代码并回答，不允许写文件。
- `plan_then_execute`：先计划再执行，适合多文件项目。
- `fixup_strict`：修复类任务，强调边界和验证。

这样可以针对不同任务类型设置不同 prompt、预算和约束。

## 效率保护

README 中提到 eval 有效率机制：

- 重复读取同一文件超过阈值后拦截。
- 重复用 shell 查看文件会被拦截。
- `plan_then_execute` 分阶段预算，防止单阶段耗尽请求。
- prompt 引导减少无效探索。

这体现了 eval 不只是“跑一下 agent”，还要控制成本和行为质量。

## 和其他模块的交互

- 使用 `app.config` 加载 settings。
- 使用 `llm.client` 创建 client。
- 使用 `runtime.agent_loop` 执行任务。
- 使用 `tools.registry` 提供工具。
- 使用 `sessions` 保存 eval 中的对话过程。
- 使用 checks 和 report 输出可审计结果。

## 设计亮点

- 隔离工作区保证 eval 不污染主项目。
- 自动 checks 把“看起来完成”变成“可验证完成”。
- 记录工具调用和修改文件，便于分析 agent 行为。
- 支持多 suite、多 task 类型和多策略。
- 可作为回归测试，防止 prompt、adapter、tools 改动破坏核心能力。

## 面试讲法

> 我给 agent 做了 task-based eval，而不是只看聊天效果。每个任务会创建隔离工作区，把 seed 项目复制进去，运行正常的 agent loop 完成任务，然后通过自动 checks 判断结果，比如文件是否存在、smoke test 是否通过、是否只修改允许的文件。runner 会记录最终答案、工具轨迹、token、耗时和修改文件，输出 report.json 和 report.md。这样可以把 agent 能力验证变成工程化回归测试。

## 常见追问

### 为什么不用人工看结果？

人工 demo 主观且不可重复。自动 checks 可以稳定复现，适合回归和对比不同模型、prompt、工具实现。

### eval 和单元测试有什么区别？

单元测试验证代码模块行为；eval 验证 agent 作为整体系统是否能完成任务。它会真实调用模型和工具，更接近端到端能力测试。

### 如何防止 eval 污染仓库？

每个任务在 run_root 下创建隔离工作区，seed 文件复制过去执行，最终只输出结果报告，不直接修改主项目。

## task.json 通常表达什么

虽然不同任务字段会有差异，但可以把 `task.json` 理解成 eval 的“任务契约”，通常包含：

- task id 和标题。
- suite 名称。
- task type，例如 workspace_task、repo_inspect_task、single_file_fix_task。
- 给 agent 的任务 prompt。
- 执行策略，例如 direct_execute 或 plan_then_execute。
- seed 文件目录。
- checks 列表。
- 修改范围约束。

这个文件把自然语言任务和机器可验证标准绑定起来。

## task type 与 strategy 的区别

这两个概念容易混：

| 概念 | 关注点 | 示例 |
| --- | --- | --- |
| task type | 任务本身是什么形态 | 代码库只读问答、单文件修复、多文件工作区任务 |
| strategy | 如何驱动 agent 执行 | 直接执行、先计划再执行、严格修复、只读检查 |

比如同样是 workspace_task，可以用 direct_execute，也可以用 plan_then_execute。task type 决定上下文和验收形态，strategy 决定执行方式。

## EvalContext 的价值

`EvalContext` 把执行结果和检查所需信息封装到一起：

- 当前 task。
- 隔离 workspace 路径。
- final_answer。
- tool_calls。
- modified_files。
- request_count。
- input/output tokens。
- error。

checks 不需要知道 agent 具体怎么跑，只需要读取 context 判断结果。

## report 的工程价值

`report.json` 适合机器读取，可以用于 CI、趋势分析或对比模型。

`report.md` 适合人类阅读，可以快速查看：

- 哪些任务失败。
- failed checks 是什么。
- agent 最终回答了什么。
- 修改了哪些文件。
- 工具调用路径是否合理。

这让 eval 既能自动化，也能用于人工复盘。

## Eval 和产品迭代的关系

当修改这些模块时，eval 尤其有价值：

- 改 prompt：确认工具使用和安全约束没有退化。
- 改 tools：确认文件修改、搜索、shell 行为正常。
- 改 llm adapter：确认 tool_use loop 和 usage 不破坏。
- 改 compaction：确认长任务不会丢关键上下文。
- 换模型：比较不同模型在同一任务集上的表现。

面试可以强调：eval 是 agent runtime 的回归保护，不只是展示功能。

## 面试 30 秒版本

> eval 模块做 task-based 评测。每个任务在隔离工作区复制 seed 文件，运行真实 agent loop，然后用自动 checks 验证结果，比如 smoke test 是否通过、文件是否存在、修改范围是否合规。最后输出 JSON 和 Markdown 报告，能作为 agent 能力回归测试。

## 面试 1 分钟版本

> 我把 eval 设计成类似工程任务测试框架。loader 从 `eval/suites` 读取 task.json，setup 创建隔离工作区并复制 seed，runner 根据 task strategy 调用真实 agent 执行任务。执行前后会做文件快照，得到 modified_files，然后 checks 根据 EvalContext 验证最终回答、工具使用、文件内容、命令结果和修改范围。这样可以评估 agent 是否真的完成任务，而不是只看它说自己完成了。

## 深挖追问：eval 为什么要记录 tool_calls

可以回答：

> 最终结果通过不代表过程合理。记录 tool_calls 能复盘 agent 是不是用了搜索、是不是重复读取、是不是调用了不该用的工具，也能帮助定位失败原因。对于 agent 系统，过程可观测性和最终结果一样重要。
