# mybot — 本地优先的 AI 编码代理

`mybot` 是一个 **本地优先的 AI 编码代理**，能够在沙箱工作区中自主执行真实的软件工程任务。它编排 LLM 交互、执行 shell/文件系统/搜索/网页工具、通过三层上下文压缩管理长会话、支持 Plan/Build 双模式交互，并内置基于任务的评测框架。

## 功能特性

- **Local-first** — 本地运行；工作区、会话、历史、steering 文件均可持久化到磁盘并可审计
- **沙箱工具** — 路径操作限制在 `workdir` 内，禁止 `..` 越界访问
- **三层压缩** — Micro（占位符替换）、Auto（摘要）、Manual（模型触发）— 缓解长会话 token 膨胀
- **Plan / Build 模式** — `Tab` 键切换规划和执行模式；plan 生成方案，build 执行已批准计划
- **会话持久化** — 多会话管理，JSONL 存储，标题裁剪，会话切换
- **可扩展运行时** — MCP 服务器支持、内置技能包、子代理隔离、QQ 远程传输
- **基于任务的评测** — 基于 suite 的评测框架，自动检查，结果报告，SWE-bench 适配器
- **限流韧性** — 所有 LLM provider 均支持指数退避 + 抖动重试
- **多 Provider** — 通过统一适配层支持 Anthropic Messages API 和 OpenAI 兼容 API
- **测试覆盖** — 319+ 个 pytest 测试，涵盖单元、行为、集成、冒烟四层

## 快速开始

### 环境要求

- Python **>= 3.10**
- 有效的 Anthropic API 密钥或 OpenAI 兼容 endpoint

### 安装与运行

```bash
pip install -e . --no-build-isolation
mybot init    # 交互式配置向导
mybot         # 进入 REPL
```

### REPL 斜杠命令

| 命令 | 作用 |
|------|------|
| `/help` | 显示帮助 |
| `/status` | 查看模式、会话、工作目录、模型 |
| `/init` | 通过子代理分析代码库生成/刷新 `AGENTS.md` |
| `/model` | 查看/切换/添加模型档案 |
| `/plan` | 切换到规划模式 |
| `/build` | 切换到执行模式（批准草稿计划） |
| `/clear-plan` | 清空当前计划 |
| `/new` | 开始新会话 |
| `/session` | 列出/切换会话 |
| `/compact` | 手动触发上下文压缩 |
| `/mcp` | 显示 MCP 服务器状态 |

### 非交互模式

```bash
python -m mybot.cli run-task --task "add logging to src/main.py"
mybot -c ./custom-config.json
mybot serve    # 启动 QQ 远程服务
mybot doctor   # 检查配置、依赖、API 连通性
```

## 配置说明

配置文件位于 `~/.mybot/config.json`（Windows：`%USERPROFILE%\.mybot\config.json`）。可通过 `mybot -c <path>` 指定自定义路径。

| 配置项 | 类型 | 默认值 | 说明 |
|--------|------|--------|------|
| `active_model` | string | `""` | 当前使用的模型档案名称 |
| `models` | object | `{}` | 模型档案表（api_type, model_id, api_key, base_url） |
| `workdir` | string | `""` | 沙箱工作区目录 |
| `state_dir` | string | `""` | 项目状态目录（`~/.mybot/projects/<id>`） |
| `token_threshold` | int | `400000` | 自动压缩触发阈值 |
| `max_tokens` | int | `32768` | LLM 最大响应 token 数 |
| `stream_output` | bool | `true` | 是否流式输出 LLM 文本 |
| `web_search_provider` | string | `"auto"` | `auto`、`tavily` 或 `ddgs` |

完整示例见 [`config.example.json`](config.example.json)。

## 架构概览

```
User / QQ Transport
        |
        v
   Typer + REPL (prompt_toolkit)
        |
        v
     Agent Loop (runtime/agent.py)
        |
        +--> Session / History / Compaction
        |
        +--> Tool Registry (15 个工具)
        |      |- shell, filesystem, search
        |      |- web, patch, skills
        |      |- subagent, compact, mcp
        |
        +--> MCP Manager / Skills / Steering
        |
        `--> LLM Adapter (Anthropic / OpenAI)
                  `- 限流重试（指数退避，最多 3 次）

独立路径：
Eval Runner -> 隔离任务工作区 -> agent 执行 -> 检查 -> 报告
```

### 核心模块

| 模块 | 路径 | 职责 |
|------|------|------|
| `runtime/agent.py` | 核心 agent 循环 — 编排流式请求、工具执行、重试、中断处理 |
| `cli/commands.py` | Typer 应用、REPL 循环、斜杠命令分发、会话/模式管理 |
| `app/config.py` | Settings 数据类、配置加载/解析、路径管理 |
| `app/prompt.py` | 系统提示组装 — 运行时信息、工具描述、steering、用户画像 |
| `llm/` | Provider 抽象 — AnthropicAdapter、OpenAIAdapter、重试逻辑、客户端工厂 |
| `tools/` | 15 个工具实现、schema 定义、路径沙箱、命令风险评估 |
| `compaction/` | Micro（占位符）、Auto（摘要）、Estimate（token 计数） |
| `planning/` | 意图分类、结构化规划器、计划进度跟踪 |
| `sessions/` | JSONL 会话持久化、管理器、多会话切换 |
| `eval/` | 基于 suite 的评测 — 加载器、运行器、检查器、任务类型、报告生成、SWE-bench 适配器 |
| `remote/` | MCP 管理器（stdio/http）、QQ 远程服务引导 |

## 工具列表

Agent 可在沙箱 `workdir` 中调用以下工具：

| 工具 | 作用 |
|------|------|
| `bash` | 在 `workdir` 下执行 shell 命令 |
| `read_file` | 按窗口读取文件并返回行号上下文 |
| `write_file` | 写入或覆盖文件 |
| `replace_in_file` | 精确字符串替换 |
| `apply_patch` | 通过补丁新增/删除/更新文件 |
| `glob` | 按路径模式搜索文件 |
| `grep` | 按正则搜索文件内容 |
| `web_search` | Tavily / DuckDuckGo 搜索 |
| `web_fetch` | HTTP 抓取 + BeautifulSoup 解析 |
| `compact` | 请求手动上下文压缩 |
| `subagent` | 启动隔离子工作器（全新上下文、工具子集） |
| `list_skills` / `read_skill` | 列出和读取技能文件 |
| `read_user_profile` / `update_user_profile` | 读写用户画像 |

## Plan / Build 模式

两种工作模式通过 `Tab` 键切换：

- **Build**（默认）— 执行工具、修改文件、运行命令。已批准计划会注入 system prompt 作为执行指南。
- **Plan** — 只生成方案，不执行代码改动。计划状态流转：`draft → approved → consumed`。

推荐工作流：`Tab` → plan 模式 → 描述需求 → 审查生成方案 → `Tab` 或 `/build` → 执行。

## 上下文压缩

三层压缩应对长会话 token 膨胀：

1. **Micro** — 每次请求前，将较早的大型 `tool_result` 替换为短占位符，保留最近结果原文
2. **Auto** — 当 `count_tokens > token_threshold` 时，将较老历史摘要写入 `state_dir/history/*.md`
3. **Manual** — 模型调用 `compact` 工具触发相同的摘要流程

## 评测

### 内置 Eval Runner

```
python -m mybot.eval                        # 运行所有 suite
python -m mybot.eval --suite local_swebench # 运行指定 suite
python -m mybot.eval --task-id <id>         # 运行单个任务
```

- Suite 位于 `eval/suites/`，每个包含 `task.json` 和可选的 `seed/` 目录
- 结果输出到 `eval/results/<timestamp>-<model>/report.json` + `report.md`
- 13 种检查类型：`file_exists`、`file_contains`、`command`、`answer_contains`、`tool_any_of`、`ground_truth_check` 等
- 6 种执行策略：`direct_execute`、`inspect_only`、`plan_then_execute`、`plan_then_execute_fixup`、`fixup_strict`、`real_repo_fixup`
- 效率保护：重复读取拦截、阶段预算控制、重复命令检测

### 当前评测集

- **local_swebench** — 50 个 SWE-bench 风格本地离线任务。基于问题描述，seed 目录包含有缺陷的小代码库，agent 需修改源码并通过随附的 smoke test。无需 GitHub、Docker 或 HuggingFace 数据集。

### 测试

```
pytest    # 319+ 个测试
```

| 层 | 侧重 |
|----|------|
| 单元测试（45 文件） | 配置、路径、工具、压缩、规划、会话、LLM 适配器 |
| 行为测试（9 文件） | Agent 循环、工具失败、plan/build 流程、CLI 处理器 |
| 集成测试（3 文件） | 自动压缩、子代理 |
| 冒烟测试（3 文件） | CLI 帮助、非交互无配置 |

## 项目结构

```
src/mybot/
├── app/             配置、系统提示、日志、技能加载器、steering 同步、doctor
├── cli/             Typer CLI、REPL、斜杠命令、配置向导、plan/session 处理器
├── compaction/      Micro、Auto、Estimate
├── eval/            Suite 加载器、运行器、检查器、任务类型、策略、报告、SWE-bench 适配器
├── llm/             适配器基类、Anthropic + OpenAI 实现、客户端工厂、模型引用、provider 策略
├── planning/        意图分类、结构化规划器、进度跟踪
├── remote/          MCP 管理器、服务引导
├── runtime/         Agent 循环、上下文准备、流式处理、工具执行、子代理、token 跟踪
├── sessions/        JSONL 持久化、会话管理器
├── tools/           工具注册、schema、实现（shell、filesystem、search、web、patch）
├── transports/      基础传输、QQ 传输
├── bundled_skills/  内置技能模板（5 个技能包）
└── templates/       Steering 文件模板（AGENTS.md、SOUL.md、TOOLS.md、USER.md）
```

建议阅读顺序：

1. `runtime/agent.py` — Agent 主循环编排
2. `cli/commands.py` — REPL、命令分发、Plan/Build 状态、会话切换
3. `app/config.py` + `app/prompt.py` — 配置加载和系统提示组装
4. `sessions/manager.py` — 会话持久化和历史组织
5. `llm/adapter.py` + `llm/anthropic_adapter.py` + `llm/openai_adapter.py` — Provider 抽象和限流重试
6. `tools/registry.py` + `tools/schemas.py` — 工具注册和 schema 定义

## 说明

- 控制台日志：默认 `WARNING+`；文件日志：`DEBUG+`
- 系统提示包含主机本地时间；CLI 在每轮用户输入前重建 system prompt
- Token 用量：优先显示 provider 返回的真实用量；OpenAI 兼容接口未返回 usage 时显示 `usage unavailable`
- `AGENTS.md`（运行时项目规则）通过 `/init` 自动维护；`AGENT.md`（开发者上手文档）为独立文件
- 全局用户画像位于 `~/.mybot/USER.md`，通过专用工具读写
