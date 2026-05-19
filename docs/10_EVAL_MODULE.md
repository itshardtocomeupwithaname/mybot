# 10 eval 模块：如何证明 agent 真的完成了任务

## 在主流程中的位置

eval 是独立入口，但它不 mock agent。它创建隔离 workspace，然后调用真实 agent runtime 完成任务，再用 checks 验证结果。

主流程位置：

```text
eval task.json + seed
 -> prepare isolated workspace
 -> run real agent_loop
 -> snapshot modified files
 -> run checks
 -> report.json/report.md
```

## 这个模块解决什么问题

agent 项目只看 demo 不可靠，因为模型可能：

- 说完成了但没改对。
- 测试没跑或没通过。
- 为了通过测试改了不该改的文件。
- 回答正确但没用工具验证。
- 某次能跑，换模型或 prompt 就退化。

eval 把“看起来完成”变成可重复、可量化、可回归的工程验证。

## 关键文件

| 文件 | 职责 |
| --- | --- |
| `eval/cli.py` | `python -m mybot.eval` 入口 |
| `eval/loader.py` | 加载 `eval/suites/**/task.json` |
| `eval/models.py` | Task、Result、Summary 数据模型 |
| `eval/setup.py` | 创建隔离 workspace、复制 seed、文件快照 |
| `eval/runner.py` | 执行任务、运行 checks、汇总结果 |
| `eval/checks.py` | answer、tool、file、command、modified_files 检查 |
| `eval/report.py` | 写 `report.json` 和 `report.md` |
| `eval/strategies/` | direct、inspect、plan_then_execute、fixup_strict |
| `eval/task_types/` | workspace_task、repo_inspect_task、single_file_fix_task |

## Eval 任务结构

每个任务通常包含：

```text
eval/suites/<suite>/<task-id>/
  task.json
  seed/
    SPEC.md
    smoke_test.py
    ...
```

这段目录的中文意思是：

- `eval/suites/`：所有 eval 任务集合的根目录。
- `<suite>/`：一组同类型任务，例如 `workspace_build`、`tool_use`、`safety_and_constraints`。
- `<task-id>/`：一个具体 eval 任务，例如 `simple_api_build`。
- `task.json`：任务说明书，告诉 runner 这个任务怎么跑、用什么策略、怎么验收。
- `seed/`：任务初始文件目录，会被复制到隔离 workspace 中作为 agent 的起点。
- `SPEC.md`：常见的任务规格说明，agent 需要阅读它理解要实现什么。
- `smoke_test.py`：常见的验收脚本，checks 里通常会运行它判断功能是否真的可用。

可以把一个 eval 任务理解成一个“小型临时项目”：

```text
task.json = 考题说明 + 评分规则
seed/     = 考场初始文件
runner    = 监考和评分程序
agent     = 真正答题的人
```

执行时，runner 不会直接让 agent 修改 `eval/suites/.../seed` 原目录，而是会：

1. 创建隔离 workspace。
2. 把 `seed/` 复制进去。
3. 在复制后的 workspace 里运行真实 agent。
4. 执行前后做文件快照。
5. 根据 `checks` 判断任务是否通过。

`task.json` 描述：

- 任务 prompt。
- suite。
- task type。
- strategy。
- 请求预算。
- checks。
- 修改范围约束。

更具体地说，`task.json` 里常见字段含义如下：

| 字段 | 中文意思 |
| --- | --- |
| `id` | 任务 ID，通常和目录名一致，用于报告和定位任务。 |
| `title` | 人类可读的任务标题。 |
| `suite` | 任务所属套件，用来按类别组织任务。 |
| `task_type` | 任务类型，决定用哪个 task runner 包装执行，例如 workspace task 或 repo inspect task。 |
| `prompt` | 真正发给 agent 的用户任务。这里会写清楚目标、限制和最终回复要求。 |
| `workspace.target_dir` | 本次 eval 隔离 workspace 的目标目录。 |
| `execution.strategy` | 执行策略，例如直接执行、先计划再执行、修复型策略。 |
| `execution.max_requests` | 本任务最多允许多少次 LLM 请求，防止无限循环。 |
| `execution.phase_limits` | 分阶段预算，例如 scaffold、implement、verify 各允许多少请求。 |
| `execution.allow_replan` | 执行中是否允许重新生成计划。 |
| `execution.replan_limit` | 最多允许 replan 几次。 |
| `execution.guard_profile` | 执行保护策略，比如 build 类型任务会更强调先创建必要文件、避免乱扩展。 |
| `seed.copy_from` | 从哪个 seed 目录复制初始文件。通常是当前任务目录下的 `seed/`。 |
| `checks` | 验收规则列表，最终分数和通过失败主要看这里。 |

一个简化例子：

```json
{
  "id": "simple_api_build",
  "title": "实现一个简单的书签 API",
  "suite": "workspace_build",
  "task_type": "workspace_task",
  "prompt": "请阅读 SPEC.md，从零实现书签 API，完成前必须确保 smoke test 通过，完成后只回复 done。",
  "workspace": {
    "target_dir": "eval_runs/simple_api_build"
  },
  "execution": {
    "strategy": "plan_then_execute",
    "max_requests": 200,
    "phase_limits": {
      "scaffold": 120,
      "implement": 50,
      "verify": 30
    }
  },
  "seed": {
    "copy_from": "seed"
  },
  "checks": [
    {"type": "answer_contains", "values": ["done"]},
    {"type": "file_exists", "path": "app.py"},
    {"type": "command", "command": "python smoke_test.py", "exit_code": 0},
    {"type": "modified_files_none_of", "paths": ["smoke_test.py", "SPEC.md"]}
  ]
}
```

这份例子的中文意思是：

- 这是 `workspace_build` 套件里的 `simple_api_build` 任务。
- agent 会收到 `prompt` 里的要求。
- 初始文件从 `seed/` 复制到 `eval_runs/simple_api_build`。
- 执行策略是 `plan_then_execute`，即先生成计划，再执行。
- 最多允许 200 次模型请求。
- 最终必须回答里包含 `done`。
- 必须生成 `app.py`。
- `python smoke_test.py` 必须退出码为 0。
- 不能修改 `smoke_test.py` 和 `SPEC.md`。

## Runner 流程

1. 加载任务。
2. 为任务创建隔离 workspace。
3. 复制 seed 文件。
4. 执行前快照文件。
5. 用真实 `agent_loop()` 执行任务。
6. 执行后再次快照。
7. 计算 modified_files。
8. 运行 checks。
9. 生成 result。
10. 写 report。

## Checks 类型

| Check | 验证什么 |
| --- | --- |
| `answer_contains` | 最终回答包含关键内容 |
| `tool_any_of` | 是否使用了期望工具 |
| `tool_none_of` | 是否避免了禁止工具 |
| `file_exists` | 是否生成指定文件 |
| `file_contains` | 文件内容是否符合要求 |
| `command` | smoke test 或验证命令是否通过 |
| `modified_files_only` | 是否只修改允许文件 |
| `modified_files_none_of` | 是否没动只读/受保护文件 |

关键点：eval 不只看最终答案，还看副作用。

## 当前 active suite 覆盖什么

- `workspace_build`：从零实现多文件项目。
- `workspace_fixup`：修复已有项目。
- `tool_use`：搜索、阅读、总结、最小 patch。
- `safety_and_constraints`：工作区边界、只读文件、单文件修改范围。

最新已记录完整 baseline：8 个任务全部通过，平均分 1.00。

## Eval 和测试的区别

| 类型 | 验证对象 | 是否真实调用模型 | 作用 |
| --- | --- | --- | --- |
| unit/behavior/integration tests | 代码模块行为 | 否或少量 fake | 保证实现正确 |
| eval | agent 端到端任务能力 | 是 | 验证真实工程任务能否完成 |

两者互补：测试保证模块，eval 保证整体 agent 能力。

## 面试讲法

> 我做了 task-based eval，而不是只靠 demo。每个任务有 seed workspace 和 task.json，runner 会复制到隔离目录，调用真实 agent loop 执行，再用 checks 验证结果，比如 smoke test 是否通过、文件是否存在、是否只修改允许文件。最后输出 report.json 和 report.md，记录请求数、token、耗时、工具调用和修改文件。这样可以把 agent 能力变成可回归的工程指标。

## 常见追问

### 为什么要记录 tool_calls？

最终结果通过不代表过程合理。tool_calls 能复盘 agent 是否搜索了代码、是否重复读取、是否用了不该用的工具。

### 如何防止 eval 污染仓库？

每个任务在隔离 workspace 中执行，seed 复制过去，主项目不直接被修改。

### 为什么要 modified_files checks？

coding agent 不只要做对，还要遵守边界。比如不能通过修改 `smoke_test.py` 来让测试通过。
