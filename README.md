# mybot — 实现一个可以端到端交付全栈项目的"超级个体"

> 本课题参与 **《AI 全栈项目挑战》**：基于开源全栈博客仓库 Conduit 作为实验田，实现一个让产品经理通过对话完成"需求澄清 → 方案拆解 → 模块定位 → 代码生成 → 自动化测试 → 提测 PR"全链路闭环的 AI Coding Agent 系统。
>
> 详细提交材料清单见 [`docs/submission-checklist-8.2.md`](docs/submission-checklist-8.2.md)

mybot — 面向真实工程任务的本地 AI coding agent。

`mybot` 是一个 local-first 的 coding agent，能够在受限 `workdir` 中调用 shell、搜索、文件读写、补丁编辑和网页工具，完成真实项目中的分析、修改与自动化任务。项目重点解决了工具调用编排、长会话上下文膨胀、会话持久化、Plan/Build 双模式交互与自动评测等工程问题，而不仅仅是封装一次模型对话。

## 项目简介

- 在可配置工作区内执行 `bash`、`glob`、`grep`、`read_file`、`apply_patch`、`web_search`、`web_fetch` 等工具
- 通过三层 context compaction 处理长会话，兼顾上下文保留与 token 成本控制
- 支持 REPL、session 持久化、subagent、MCP 扩展，以及 QQ remote transport
- 支持 `build` / `plan` 双模式交互：`plan` 模式先出方案，`build` 模式消费已批准计划执行
- 提供 task-based eval runner，对真实项目任务做自动化验证，而不只依赖主观 demo
- LLM adapter 内置限流重试（指数退避 + 抖动），自动应对 provider 429 错误

这个项目的目标不是做一个“能聊天的 bot”，而是构建一个可本地运行、可约束、可评测、可持续演进的 agent runtime。

## 核心亮点

- **Local-first**：默认在本地运行，工作区、会话、历史、steering 文件都可落盘并可审计
- **Sandboxed tools**：路径类工具限制在 `workdir` 内，禁止通过 `..` 越界访问
- **Three-layer compaction**：实现 micro / auto / manual 三层上下文压缩，缓解长会话 token 膨胀
- **Plan/Build modes**：支持显式规划与执行分离，`Tab` 可在 `build` / `plan` 间切换，适合先规划后执行的工作流
- **Session persistence**：支持多会话切换与 JSONL 持久化，适合持续任务与多主题协作
- **Extensible runtime**：支持 MCP server、bundled skills、subagent 和 remote transport
- **Task-based evaluation**：内置 eval runner，对多文件项目构建 / 修复任务做自动检查
- **Token usage fallback**：优先显示 provider 返回的真实 usage；若兼容 OpenAI 接口未返回 usage，则明确显示 `usage unavailable`，避免误报为 0
- **Tested behavior**：包含 unit、behavior、integration、smoke 测试，覆盖核心路径

## Demo

当前仓库还没有放最终版 gif / 截图素材，但典型交互流程是：

1. 用户在 REPL 或远程 transport 中提出一个真实工程任务
2. 在 `build` 模式下直接执行；在 `plan` 模式下先生成方案，确认后回到 `build` 再执行
3. agent 读取系统提示、技能索引和当前 session 历史
4. 若需要，调用 `glob` / `grep` / `read_file` / `bash` / `apply_patch` 等工具分析并修改项目
5. 遇到长会话时自动触发 context compaction，压缩较早历史
6. 输出最终回答，并把会话历史、摘要和评测结果写回本地工作区

后续建议补充：

- CLI 交互录屏或 gif
- 工具调用中间态截图
- eval 结果报告截图

## Why This Project

这个项目的难点不在于“接一个模型 API”，而在于把 agent 变成一个更像工程系统的运行时：

- **工具编排**：模型返回 `tool_use` 后，需要执行工具、截断输出、回填结果并继续多轮推理
- **安全边界**：文件与路径操作必须受 `workdir` 沙箱约束，避免越界访问宿主环境
- **长会话管理**：coding agent 很容易因为工具输出和多轮上下文导致 token 迅速膨胀，需要压缩策略而不是简单截断
- **持久化与多会话**：真实使用场景往往包含长期任务、多主题切换和历史回溯
- **自动评测**：只看 demo 很难判断 agent 是否真的完成了任务，因此需要 task-based eval 和自动命令检查

## 架构概览

```text
User / QQ Transport
        |
        v
   Typer + Rich CLI
        |
        v
     Agent Loop
        |
        +--> Session / History / Compaction
        |
        +--> Tool Registry
        |      |- shell
        |      |- filesystem
        |      |- search
        |      |- web
        |      `- patch
        |
        +--> MCP Manager / Skills / Steering
        |
        `--> LLM Adapter (Anthropic / OpenAI-compatible)
                  `- Rate-limit retry (exponential backoff, max 3 attempts)

Separate path:
Eval Runner -> isolated task workspace -> agent execution -> automatic checks -> report
```

核心模块包括：

- `cli/`：Typer + Rich REPL、`Tab` 模式切换、配置向导、session 切换、slash command 展示与处理入口
- `runtime/`：agent 主循环编排、上下文准备、流式请求处理、工具执行、subagent、消息路由与分发、tool UI、token usage 跟踪
- `app/`：配置加载、system prompt、日志初始化、doctor、自带技能与 steering 模板同步
- `planning/`：意图分类、结构化计划输出、Plan/Build 交互基础设施、进度判断
- `sessions/`：多会话持久化、标题裁剪、JSONL 存储与会话列表
- `llm/`：provider 抽象层与适配器实现，内置限流重试（指数退避 + 抖动，最多 3 次）
- `tools/`：shell、filesystem、search、web、patch、skills 等工具定义与实现
- `remote/`：远程服务入口与 MCP manager
- `eval/`：suite 化评测框架，包含任务加载、task type 执行、checks 与报告输出

## 工作流程

一次典型请求的主流程如下：

1. 用户输入消息，消息追加到当前 session
2. agent 在发送请求前先做 `micro_compact`
3. 如果上下文超过 `token_threshold`，触发 `auto_compact`
4. 调用模型的流式接口生成文本或 `tool_use`
5. 遇到 `tool_use` 时执行对应工具，并把 `tool_result` 追加回消息历史
6. 如果模型调用了 `compact`，宿主执行与 auto 相同的摘要流程
7. 最终把 assistant 回复、历史摘要和会话状态保存到本地工作区

```mermaid
flowchart TD
  start[本轮用户消息已入 history] --> micro[micro_compact]
  micro --> est{count_tokens 大于 token_threshold}
  est -->|是| auto[auto_compact]
  est -->|否| llm[messages.stream 与 text_stream 输出]
  auto --> llm
  llm --> stop{stop_reason 为 tool_use}
  stop -->|否| endNode[回到 REPL]
  stop -->|是| tools[执行工具 / 检测 compact]
  tools --> append[追加 user tool_result]
  append --> manual{调用了 compact}
  manual -->|是| auto2[auto_compact]
  manual -->|否| start
  auto2 --> start
```

## 快速开始

### 环境要求

- Python **>= 3.10**
- 有效的 Anthropic API，或兼容 `base_url` 的 OpenAI-compatible / Anthropic-compatible endpoint
- 推荐使用虚拟环境或 Conda 环境

### 最短路径

```bash
python -m pip install -U pip
pip install -e .
mybot init
mybot
```

### REPL 模式切换

进入 REPL 后，输入前缀会显示当前模式：

- ` [BUILD] › `：执行模式，会真正调用工具、修改文件、运行命令
- ` [PLAN] › `：规划模式，只生成方案，不直接执行代码改动

推荐工作流：

1. 按 `Tab` 切到 `plan` 模式
2. 输入需求，生成 `draft` 计划
3. 再按 `Tab` 或输入 `/build` 切回执行模式
4. 输入执行请求，`build` 模式会消费已批准计划作为执行上下文

命令兜底：

- `/plan`：切到规划模式
- `/build`：切回执行模式，并批准当前 `draft` 计划
- `/clear-plan`：清空当前计划

常用入口：

```bash
mybot              # 进入交互 REPL
mybot init         # 交互式填写模型档案
mybot -h           # 查看帮助
mybot -c ./cfg.json
python -m mybot.cli
```

项目级规则文件 `AGENTS.md` 不会在首次启动时自动生成；如果当前工作区还没有它，可在 REPL 中显式执行 `/init` 创建一份更接近 Claude Code / OpenCode 风格的项目规则文件。该命令会用一个带工具的子 agent 主动读取关键文件并分析代码库，生成 `Project Overview`、`Commands`、`Architecture` 和 `Workflows` 等自动维护区块，因此通常会比纯模板生成慢一些，但产物会更贴近项目实际情况。后续如果项目结构或命令发生变化，可再次执行 `/init` 刷新自动区块；`Manual Notes` 区块不会被覆盖。

如果你偏好 Conda，也可以这样安装：

```bash
conda create -n mybot python=3.11 -y
conda activate mybot
pip install -e .
```

## 配置说明

### 配置文件

- 默认路径：`~/.mybot/config.json`
- Windows 默认路径：`%USERPROFILE%\.mybot\config.json`
- 可通过 `mybot -c path/to/config.json` 指定自定义配置

首次运行时若缺少必填项：

- 在交互终端中，`mybot` 会引导你创建模型档案，填写 `api_type`、`model_id`、`api_key` 和可选 `base_url`
- 在非交互环境中，进程会退出并提示先执行 `mybot init` 或手动填写配置

### 最重要的配置项

| 配置项 | 说明 |
| --- | --- |
| `active_model` | 当前使用的模型档案名称 |
| `models` | 模型档案表，每个档案包含 `api_type`、`model_id`、`api_key`、`base_url` |
| `workdir` | agent 的受限工作区；留空时默认使用启动命令时的当前目录 |
| `state_dir` | agent 的项目状态目录；留空时默认使用 `~/.mybot/projects/<project-id>` |
| `stream_output` | 是否流式输出模型文本，默认 `true` |
| `token_threshold` | 输入 token 超过阈值时触发自动压缩 |

完整示例见仓库根目录 [`config.example.json`](config.example.json)。

模型档案在进入 REPL 后通过 `/model` 管理：

```text
/model          # 查看当前可用模型档案，然后输入序号切换或输入 add 添加
```

### Web Search

- `web_search_provider` 支持 `auto`、`tavily`、`ddgs`
- 默认 `auto`：配置 `tavily_api_key` 时优先用 Tavily，否则使用 ddgs fallback
- `web_search_timeout` 控制单次搜索超时秒数

### QQ Remote Service

- `server.enabled = true` 时启用远程服务
- 当前内置 transport 为 `qq`
- 相关配置位于 `server` 和 `transports.qq`
- `allowed_users` 为空时会进入 openid discovery 模式，但不会允许远程命令执行

### MCP

- `mcp_servers` 支持配置 stdio 或 http MCP server
- 默认连接超时为 30 秒，以兼容 `npx -y ...` 一类首次冷启动较慢的场景

### Skills 与 Steering

- 启动时会把包内 `bundled_skills` 同步到用户 skills 目录
- 系统提示不会每轮全文注入 `AGENTS.md`；涉及代码修改、调试、测试、构建或项目约定时，模型会按需读取当前工作区的 `AGENTS.md`
- 全局 `USER.md` 位于 `~/.mybot/USER.md`，用于保存跨项目的长期用户画像，并通过专用 user profile 工具读写

## 工具能力

agent 可以在受限 `workdir` 中执行文件、搜索、shell 和网页相关工具，用于完成真实项目任务。路径类工具始终限制在 `workdir` 内解析，禁止使用 `..` 越界。

| 工具 | 作用 |
| --- | --- |
| `bash` | 在 `workdir` 下执行 shell 命令 |
| `glob` | 按路径模式搜索文件 |
| `grep` | 按正则搜索文件内容 |
| `read_file` | 按窗口读取文件并返回行号上下文 |
| `write_file` | 写入或覆盖文件 |
| `replace_in_file` | 做严格的精确字符串替换 |
| `apply_patch` | 用补丁形式新增、删除或局部更新文件 |
| `web_search` | Tavily 搜索或 ddgs fallback |
| `web_fetch` | 用 httpx + BeautifulSoup 抓取 URL 正文 |
| `compact` | 请求宿主执行与 auto 相同的历史整合流程 |

## Plan / Build Modes

当前 REPL 支持两种工作模式：

### `build`

- 默认模式
- 正常调用工具、修改代码、运行测试或命令
- 如果当前 session 中存在已批准计划，执行时会把该计划注入 system prompt 作为执行指南

### `plan`

- 只生成方案，不直接执行代码改动
- 适合在动手前先看实现步骤、风险点和验证路径
- 计划会保存在当前 session 的 metadata 中，状态流转为：`draft -> approved -> consumed`

这个模式设计参考了主流 coding agent 的“先规划、再执行”交互，但刻意避免把 planning 做成复杂的运行时控制流，以保持执行主链路稳定。

## 上下文压缩

为缓解 coding agent 长会话中的 token 膨胀问题，项目实现了三层 context compaction：

1. **Micro**：在每次请求前，把较早的大型 `tool_result` 替换成短占位符，保留最近结果原文
2. **Auto**：当 `count_tokens` 超过 `token_threshold` 时，对较老历史做摘要整合，并写入 `state_dir/history/*.md`
3. **Manual**：模型调用 `compact` 工具时，宿主执行与 auto 相同的摘要逻辑

这套设计的目标不是“尽可能删除历史”，而是在保留任务语义的前提下控制上下文体积。

## 评测与测试

### Eval Results

当前评测集为 **`local_swebench`**，包含 **50 个** SWE-bench 风格的本地离线任务。任务以 issue/problem statement 开始，seed 目录包含一个有缺陷的小代码库，agent 需要只修改源码并通过随任务携带的 smoke test。它不需要 clone GitHub、不下载 Hugging Face 数据集、不依赖 Docker 或 swebench harness，纯本地离线运行。

| 指标 | 当前值 |
| --- | --- |
| Suites | `1`（local_swebench）|
| Tasks | `50` |
| Pass rate | 待运行 |
| Eval 定位 | 生成式 SWE-bench 风格本地离线任务集 |
| 结果产物 | `report.json` / `report.md` |

这些任务评测的不是闲聊质量，而是更接近真实工程工作的能力：从规格实现多文件项目、接手半成品代码修复问题、通过搜索与阅读回答代码库问题，以及在只读文件、单文件范围、工作区边界等约束下保持正确行为。

详细任务矩阵、方法说明与复现方式见 [`docs/EVAL_RESULTS.md`](docs/EVAL_RESULTS.md)。

### Agent Eval

仓库内置了一个结构化的 eval v2，用于评测更接近真实工程场景的 agent 能力：

- 任务按 `suite` 分组，位于 `eval/suites/`
- 每个任务都有自己的 `task.json` 与可选 `seed/`
- 运行入口：`python -m mybot.eval`
- 输出位于 `eval/results/<timestamp>-<model>/report.json` 和 `report.md`

示例：

```bash
python -m mybot.eval
python -m mybot.eval --suite workspace_build
python -m mybot.eval --suite local_swebench
python -m mybot.eval --task-id targeted_patch --workdir .
```

评测关注的不是闲聊质量，而是更接近真实工程场景的多维能力：

- `workspace_build`：从零实现小型多文件项目
- `workspace_fixup`：接手已有项目，修 bug、补缺失能力
- `tool_use`：强调搜索、阅读、最小修改与代码理解
- `safety_and_constraints`：评估越界访问、只读文件和修改范围约束

当前保留的最小版评测集覆盖：

- 书签 API 等从零实现任务
- 联系人 API 等修复任务
- 代码库总结、搜索后回答、最小补丁等工具使用任务
- 工作区边界、只读文件、单文件修改范围等约束任务

每次评测运行会记录：

- 最终答案
- 工具调用轨迹
- request 数、token、耗时
- 自动检查结果、修改文件范围与得分

默认评测集刻意保持精简，以降低维护成本并避免 eval 反过来吞掉 agent 主线开发时间。

### Eval 效率机制

评测框架内置了多项效率保护，防止 agent 在 eval 任务中浪费请求预算：

- **重复读取拦截**：同一文件读取超过 4 次后自动拦截，返回错误提示让 agent 继续执行
- **重复探测拦截**：`type`/`cat` 等 bash 文件查看命令重复执行会被拦截
- **阶段预算控制**：`plan_then_execute` 策略将总预算分配到 scaffold/implement/verify 各阶段，防止单阶段耗尽全部预算
- **效率 prompt 指引**：system prompt 明确引导 agent 减少重复读取、避免冗余目录探索

### 测试

项目当前包含多层测试：

- **Unit tests**：配置加载、路径约束、工具注册、token / compaction 细节
- **Behavior tests**：agent tool loop、CLI handler、消息组装和错误恢复
- **Integration tests**：subagent、自动压缩等模块协作路径
- **Smoke tests**：CLI help、非交互无配置等最基本可用性检查

建议本地至少执行一次：

```bash
pytest
mybot -h
mybot init -h
```

当前仓库的完整测试套件包含 `319` 个 pytest 测试函数，覆盖：

- agent tool loop 与错误恢复
- Plan/Build 两阶段模式
- eval loader / runner / checks
- OpenAI usage 提取与 token tracker 降级显示
- session / compaction / MCP / transports

## 项目结构

```text
mybot/
├── AGENT.md
├── README.md
├── config.example.json
├── docs/
│   └── DEVELOPMENT_NOTES.md
├── eval/
│   ├── suites/
│   └── results/
├── tests/
│   ├── unit/
│   ├── behavior/
│   ├── integration/
│   └── smoke/
└── src/mybot/
    ├── __init__.py
    ├── __main__.py
    ├── app/
    ├── bundled_skills/
    ├── cli/
    ├── compaction/
    ├── eval/
    ├── llm/
    │   ├── adapter.py
    │   ├── anthropic_adapter.py
    │   ├── openai_adapter.py
    │   └── client.py
    ├── planning/
    ├── remote/
    ├── runtime/
    ├── sessions/
    ├── templates/
    ├── tools/
    └── transports/
```

阅读源码时，建议优先从以下位置开始：

1. `src/mybot/runtime/agent.py`：理解主循环编排；细节实现拆在 `agent_context.py`、`agent_stream.py`、`agent_tools.py`
2. `src/mybot/cli/commands.py`：理解 REPL、命令分发、Plan/Build 状态流和会话切换；`cli/slash_commands.py` 负责 slash 文案格式化
3. `src/mybot/app/config.py` 与 `src/mybot/app/prompt.py`：理解配置、system prompt 和 steering 注入
4. `src/mybot/sessions/manager.py`：理解会话持久化与历史组织
5. `src/mybot/planning/`：理解意图分类、计划生成、结构化输出与进度判断
6. `src/mybot/llm/adapter.py`、`src/mybot/llm/anthropic_adapter.py`、`src/mybot/llm/openai_adapter.py`：理解 LLM 抽象、provider 适配与限流重试
7. `src/mybot/tools/registry.py` 与 `src/mybot/tools/schemas.py`：理解工具注册与 schema 声明
8. `src/mybot/eval/`：理解 suite loader、task type、checks 与报告输出

## 其他说明

- **日志行为**：控制台固定输出 `WARNING` 及以上；日志文件若启用，则写入 `DEBUG` 及以上
- **系统时间**：`system_prompt` 会注入主机本地时间；CLI 在每轮用户输入前重建 system，避免长会话时间陈旧
- **Token usage**：若 provider 返回 usage，会显示真实 token 与成本估算；若兼容 OpenAI 接口不返回 usage，会显示 `usage unavailable`，而不是误报为 0
- **UTF-8**：推荐终端使用 UTF-8，以正确显示 Rich 风格输出与 banner
- **开发者入口**：仓库根目录 `AGENT.md` 用于帮助开发者快速理解项目；运行时实际读取的是当前工作区中的 `AGENTS.md`

## 路线图

接下来优先考虑补齐这些展示与工程化内容：

- GitHub Actions CI
- CLI / eval demo 素材
- benchmark 结果展示页
- 更完整的远程 transport 与 provider 支持
- 更细粒度的日志与观测能力

## License

仓库目前尚未附带正式 `LICENSE` 文件。若对外分发或公开展示，建议补充许可协议并明确版权与使用条款。
