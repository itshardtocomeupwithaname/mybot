# app 模块面试笔记

## 模块定位

`src/mybot/app/` 是项目的应用基础设施层，负责配置、system prompt、日志、doctor 诊断、AGENTS 初始化、skills 同步和 steering 文件读取。它不直接执行 agent 推理，但决定 runtime 启动时有哪些配置、规则和上下文。

面试中可以把 `app` 模块解释为：agent 的运行环境准备层，负责把磁盘配置、用户画像、项目规则和运行时信息转成稳定的 `Settings` 和 system prompt。

## 关键源码

| 文件 | 作用 |
| --- | --- |
| `src/mybot/app/config.py` | 配置文件创建、默认值合并、模型档案解析、`Settings` dataclass |
| `src/mybot/app/prompt.py` | 构造 system prompt，注入工作区、当前时间、模型档案、工具策略、USER.md、skills 规则 |
| `src/mybot/app/doctor.py` | 运行环境诊断，例如配置、路径、依赖或运行状态检查 |
| `src/mybot/app/logging_setup.py` | 控制台和文件日志初始化 |
| `src/mybot/app/skills_loader.py` | 同步 bundled skills 到用户 skills 目录，加载可用技能 |
| `src/mybot/app/steering_sync.py` | 读取和同步 steering 模板，如 `AGENTS.md`、`USER.md` |
| `src/mybot/app/agents_init.py` | `/init` 创建或刷新 `AGENTS.md` |
| `src/mybot/app/agents_analyzer.py` | 用子 agent 分析项目结构并生成 AGENTS 自动区块 |

## 配置模型

`config.py` 中的 `Settings` 是 runtime 的核心配置对象。它把 JSON 配置解析成强类型字段：

```python
@dataclass(frozen=True)
class Settings:
    workdir: Path
    state_dir: Path
    active_model: str
    models: dict
    model_id: str
    api_key: str
    base_url: str | None
    token_threshold: int
    ...
    api_type: str
    server: dict
    transports: dict
```

这里有两个重要设计：

- `workdir` 表示 agent 能操作的项目沙箱根目录。
- `state_dir` 表示 mybot 自己的运行状态目录，如 sessions、history、background logs。

这能避免把用户代码和 agent 运行状态混在一起。

## 多模型档案

配置结构使用 `active_model + models`：

```json
{
  "active_model": "gpt",
  "models": {
    "gpt": {
      "api_type": "openai",
      "model_id": "...",
      "api_key": "...",
      "base_url": "..."
    }
  }
}
```

`_resolve_active_model_profile()` 会校验：

- `models` 必须是非空对象。
- `active_model` 必须存在。
- `api_type` 只能是 `anthropic` 或 `openai`。
- `model_id` 和 `api_key` 不能为空。

面试中可以强调：这里把 `api_type` 命名为 API 协议类型，而不是 provider，避免把 OpenAI-compatible 误解成 OpenAI 官方模型。

## system prompt 构造

`prompt.py` 的 `system_prompt(settings, mcp_tools=None)` 会注入：

- 当前系统、Python 版本、模型档案和模型 ID。
- 主机本地时间，用于回答“今天”“现在几点”。
- `workdir` 和 `state_dir/history` 的路径。
- 路径工具的 sandbox 规则。
- 编码任务工作流，例如先 `glob/grep/read_file`，再 `apply_patch`，最后验证。
- Windows/POSIX 平台策略。
- `USER.md` 用户画像内容和维护规则。
- Skills 发现与读取规则。

关键设计是：`AGENTS.md` 不再全文注入，而是按需读取。这样可以降低轻量消息的固定 token 开销。

## `/init` 与 AGENTS.md

`agents_init.py` 和 `agents_analyzer.py` 支持通过 `/init` 生成项目规则文档。它会分析项目结构，然后写入 `AGENTS.md` 的自动区块，同时保留人工维护区块。

这个功能的工程价值：

- 让 agent 在项目级别学习命令、架构和约定。
- 自动区块可以刷新，但不覆盖手写备注。
- 当分析结果为空或质量不足时，不覆盖已有有效内容。

## 和其他模块的交互

- CLI 启动时调用 `ensure_config_file()`、`load_settings()`、`system_prompt()`。
- Runtime 每轮请求使用 `Settings` 和 system prompt。
- Tools registry 根据 `Settings` 注入 `workdir`、`state_dir`、web search 配置。
- LLM client factory 根据 `settings.api_type` 选择 adapter。
- Remote service 使用 `settings.server` 和 `settings.transports` 启动 transport。

## 设计亮点

- 默认配置自动补齐：`load_and_sync_config_keys()` 合并默认值，不覆盖用户已有自定义键。
- 状态目录稳定：默认 `state_dir` 基于 git repo root 哈希生成，跨启动稳定。
- system prompt 动态刷新：本地时间和当前模型信息每轮可以更新。
- 用户画像持久化：`USER.md` 作为跨会话、跨项目长期记忆来源。

## 面试讲法

> app 模块是整个 agent 的启动和上下文准备层。我把配置解析成不可变的 `Settings`，并把 workdir、state_dir、当前模型、平台、时间、用户画像、skills 规则等拼进 system prompt。这样 runtime 不需要到处读配置，只要依赖 `Settings` 和 prompt。为了降低 token 成本，项目规则 `AGENTS.md` 改成按需读取，而不是每轮都全文注入。

## 常见追问

### 为什么 `Settings` 用 frozen dataclass？

因为它表示一轮运行时配置快照。不可变能减少运行中被误改的风险。模型切换时不是原地修改，而是重新 `load_settings()` 并重建 client、tools、tracker。

### 为什么区分 `workdir` 和 `state_dir`？

`workdir` 是用户项目，`state_dir` 是 agent 自己的运行状态。会话、历史摘要、后台进程日志不应该混入业务仓库，避免误提交和清理丢失状态。

### 为什么不一直注入 AGENTS.md？

因为 system prompt 是每轮固定成本。轻量闲聊或远程指令不需要项目规则。按需读取可以显著降低 token，同时保留项目任务时读取规则的能力。

## 配置生命周期详细拆解

配置从磁盘到 runtime 大致经历这些阶段：

1. `resolve_config_path()` 决定默认配置路径，通常是 `~/.mybot/config.json`。
2. `ensure_config_file(path)` 如果文件不存在，就写入 `default_config_data()`。
3. `load_and_sync_config_keys(path)` 读取用户配置，并用默认配置递归补齐缺失键。
4. `_resolve_active_model_profile(data)` 解析当前 `active_model` 对应模型档案。
5. `load_settings(path)` 把 JSON dict 转成不可变 `Settings`。
6. CLI/remote 使用 `Settings` 创建 LLM client、工具注册表、session manager 和 prompt。

这个生命周期解决两个问题：

- 首次启动有默认配置结构，用户知道需要填什么。
- 项目版本升级新增配置键时，旧配置能自动补齐默认值。

## Settings 字段按职责分类

`Settings` 字段很多，面试时不需要逐个背，但要能按职责讲清楚。

| 类别 | 字段 | 面试解释 |
| --- | --- | --- |
| 工作区 | `workdir` | agent 允许操作的项目根目录 |
| 状态目录 | `state_dir` | sessions、history、background logs 等运行状态目录 |
| 模型档案 | `active_model`、`models`、`model_id`、`api_key`、`base_url`、`api_type` | 当前使用哪个模型以及通过哪种 API 协议调用 |
| 压缩配置 | `token_threshold`、`keep_recent`、`summarize_*`、`consolidate_*` | 控制长会话压缩触发和摘要大小 |
| 工具配置 | `web_search_provider`、`tavily_api_key`、`mcp_servers` | 控制 web search 和 MCP 扩展 |
| 远程配置 | `server`、`transports` | 控制 remote service 和 QQ transport |
| 输出与日志 | `stream_output`、`log_level`、`log_file` | 控制流式输出和日志 |

## system_prompt 详细设计

`system_prompt()` 不是简单的身份提示词，它承担运行时协议说明。可以拆成几块：

1. Identity：告诉模型自己是 `mybot`，负责本地自动化和 coding tasks。
2. Runtime：注入 OS、Python 版本、当前模型档案、当前模型 ID 和本地时间。
3. Workspace：说明 `workdir` 是 sandbox root，路径工具如何解析。
4. Guidelines：说明 coding workflow、工具使用策略、验证要求、失败处理。
5. Platform policy：Windows/POSIX 的命令差异。
6. User profile：从 `USER.md` 读取长期偏好。
7. Skills：告诉模型如何发现和读取 skills。

面试重点可以说：prompt 中有些是“业务身份”，但更多是“宿主协议”，它告诉模型如何和工具、工作区、session history 协作。

## AGENTS.md 按需读取的取舍

旧方案常见做法是每轮把项目规则全文拼进 system prompt。这个项目改成只注入路径和读取时机：

```text
Project guidance may exist at <workdir>/AGENTS.md.
When the task involves code changes, debugging, tests, builds...
read AGENTS.md first if it exists.
```

取舍：

- 优点：轻量闲聊、远程命令和简单问答不会为项目文档付固定 token 成本。
- 优点：AGENTS.md 内容很大时不会拖慢每轮请求。
- 风险：模型可能忘记读取，所以 prompt 中明确规定涉及代码任务时要先读。

## 配置异常与兜底

`_resolve_active_model_profile()` 会主动报错，而不是让错误延迟到请求模型时才发生：

- `models` 为空会报配置错误。
- `active_model` 不存在会报配置错误。
- `api_type` 不在 `anthropic/openai` 会报配置错误。
- `model_id` 或 `api_key` 为空会报配置错误。

这属于 fail fast：配置问题应该在启动时暴露，而不是用户发起任务后才失败。

## 面试 30 秒版本

> app 模块负责运行环境准备，包括配置加载、模型档案解析、system prompt 构造、日志、skills 和 AGENTS 初始化。配置会被解析成不可变 `Settings`，后续 LLM client、工具注册、runtime 都依赖它。system prompt 里注入 workdir、安全规则、当前时间、用户画像和 skills 规则，但 AGENTS.md 只按需读取，以降低固定 token 成本。

## 面试 1 分钟版本

> 我把 app 模块设计成基础设施层。`config.py` 负责从 `~/.mybot/config.json` 加载配置，自动补齐默认键，并解析 `active_model + models` 这种多模型档案结构。`prompt.py` 根据 Settings 生成 system prompt，里面包含当前运行环境、本地时间、workdir 沙箱规则、coding workflow、用户画像和 skills 使用规则。AGENTS.md 不再每轮全文注入，而是代码任务时按需读取。这样既保留项目规则，又降低轻量请求的 token 成本。

## 深挖追问：为什么模型档案在配置中而不是环境变量

可以回答：

> 环境变量适合简单部署，但这个项目支持多个模型档案和运行时 `/model` 切换。把档案结构放在 config.json 中，可以同时保存 api_type、model_id、base_url 和 key，切换时只需要改 active_model，再重建 runtime 依赖。API key 仍然属于本地用户配置，不进入仓库。
