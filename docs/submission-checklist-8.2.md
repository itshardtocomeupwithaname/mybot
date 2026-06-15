# mybot — 实现一个可以端到端交付全栈项目的"超级个体"

> **项目成果提交文档**
>
> 课题：实现一个可以端到端交付全栈项目的"超级个体"
>
> 团队：个人 — 王志成（北京航空航天大学 · 计算机技术）
>
> 提交日期：2026-06-10

---

## 一、项目概述

mybot 是一个 **Local-first AI Coding Agent Runtime**，以开源全栈博客仓库 Conduit 作为实验田，实现了一个可以让产品经理通过自然语言对话完成全栈需求交付的"超级个体"。

系统覆盖从需求澄清到代码提测的完整闭环：**需求澄清 → 方案拆解 → 模块定位 → 代码生成 → 自动化测试 → 提测 PR**，各阶段均支持人工介入。核心创新在于注册式 Skill 分层架构——新需求模式无需修改主干代码，只需新增一个 Skill 定义文件即可接入。

### 核心能力矩阵

| 维度 | 能力 |
|------|------|
| **输入** | 自然语言需求描述（中文/英文） |
| **澄清** | Agent 驱动的自动追问与歧义消除 |
| **方案** | 结构化方案生成（影响范围 + 风险点 + 验证策略） |
| **定位** | 代码库精确模块定位（文件级） |
| **编码** | 真实仓库代码生成与修改 |
| **验证** | 多层自动化验证（Lint/构建/测试） |
| **交付** | PR 提交与端到端交付报告 |
| **人工介入** | 任一阶段可暂停、修改指令、重放下游 |

---

## 二、系统架构

### 2.1 整体架构图

```
┌─────────────────────────────────────────────────────────────────────┐
│                          入口层 (Entry)                               │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌───────────────────┐  │
│  │ CLI REPL │  │ QQ Bot   │  │ Eval     │  │ MCP Remote       │  │
│  │ (Typer+  │  │ (WebSock)│  │ (Runner) │  │ (Extension)      │  │
│  │  Rich)   │  │          │  │          │  │                   │  │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────────┬──────────┘  │
├───────┴──────────────┴──────────────┴─────────────────┴────────────┤
│                       编排层 (Orchestrator)                          │
│  ┌─────────────────────────────────────────────────────────────┐   │
│  │              Agent Loop (runtime/agent.py)                   │   │
│  │  User Msg → System Prompt → LLM Request → Tool_Use? →      │   │
│  │  → Execute Tool (host) → Tool_Result → Continue → Final    │   │
│  │                                                             │   │
│  │  ┌───────────┐ ┌──────────┐ ┌──────────┐ ┌─────────────┐  │   │
│  │  │ Context   │ │ Stream   │ │ Tools    │ │ Message     │  │   │
│  │  │ Prep      │ │ Handler  │ │ Executor │ │ Router      │  │   │
│  │  └───────────┘ └──────────┘ └──────────┘ └─────────────┘  │   │
│  └─────────────────────────────────────────────────────────────┘   │
├─────────────────────────────────────────────────────────────────────┤
│                      技能 & 工具层 (Skills & Tools)                    │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │  Tool Registry (tools/registry.py)                           │  │
│  │  ┌──────┐ ┌────────┐ ┌──────┐ ┌─────┐ ┌─────┐ ┌────────┐  │  │
│  │  │Bash  │ │Glob/   │ │Read/ │ │Apply│ │Web  │ │Skills  │  │  │
│  │  │Shell │ │Grep    │ │Write │ │Patch│ │Fetch│ │Subagent│  │  │
│  │  └──────┘ └────────┘ └──────┘ └─────┘ └─────┘ └────────┘  │  │
│  └──────────────────────────────────────────────────────────────┘  │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │  Bundled Skills (Skill 注册表)                                │  │
│  │  ┌──────────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐   │  │
│  │  │ coding-flow  │ │add-field │ │ add-tab  │ │add-filter│   │  │
│  │  │ (交付流程)    │ │ (新增字段)│ │ (新增页面)│ │ (新增筛选)│   │  │
│  │  └──────────────┘ └──────────┘ └──────────┘ └──────────┘   │  │
│  └──────────────────────────────────────────────────────────────┘  │
├─────────────────────────────────────────────────────────────────────┤
│                      模型适配层 (LLM Adapter)                         │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │  LLMClient (统一接口)                                        │  │
│  │  ┌───────────────────┐  ┌────────────────────────────┐      │  │
│  │  │ AnthropicAdapter  │  │ OpenAIAdapter              │      │  │
│  │  │ (Messages API)    │  │ (Compatible API + 限流重试) │      │  │
│  │  └───────────────────┘  └────────────────────────────┘      │  │
│  └──────────────────────────────────────────────────────────────┘  │
├─────────────────────────────────────────────────────────────────────┤
│                      状态 & 持久化层 (State & Persistence)            │
│  ┌──────────────┐  ┌──────────────────┐  ┌──────────────────────┐ │
│  │ Session Mgr  │  │ Compaction       │  │ Token Tracker        │ │
│  │ (JSONL 持久化)│  │ (Micro/Auto/     │  │ (token/延迟/成本统计) │ │
│  │ 多会话切换   │  │  Manual)         │  │                      │ │
│  └──────────────┘  └──────────────────┘  └──────────────────────┘ │
├─────────────────────────────────────────────────────────────────────┤
│                       验证 & 评价层 (Eval)                           │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │ Eval Runner → Isolated Workspace → Real Agent Loop → Checks│  │
│  │ → Report (report.json / report.md)                           │  │
│  └──────────────────────────────────────────────────────────────┘  │
├─────────────────────────────────────────────────────────────────────┤
│                       目标仓库 (Target Repo)                         │
│  ┌──────────────────────────────────────────────────────────────┐  │
│  │  Conduit (Fork) — React 18 + Vite + Express 4 + Sequelize + │  │
│  │  PostgreSQL | 前后端单仓 monorepo | 真实代码变更 + PR 提交  │  │
│  └──────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────┘
```

### 2.2 核心技术栈

| 层级 | 技术选型 | 说明 |
|------|----------|------|
| **交互入口** | Python Typer + Rich (CLI) / QQ Bot WebSocket (Remote) | 双入口：本地 REPL 交互与远程 IM 消息 |
| **AI 编排层** | Python 自研 Agent Runtime | 含 Agent Loop、Tool Registry、Skill 注册表、Message Router |
| **工具沙箱** | Bash / FileSystem / Search / Patch / Web | 受限 Workdir 内执行，路径越界拒绝，Shell 风险分级审批 |
| **LLM 适配** | Anthropic Messages API / OpenAI-Compatible API | 统一 LLMClient 接口，内置指数退避限流重试（最多 3 次） |
| **主模型** | doubao-seed-2.0 lite（火山方舟） | 比赛官方指定模型；可自付费扩展其他模型 |
| **会话存储** | JSONL 文件持久化 | 多会话切换、Metadata 管理、历史摘要 |
| **上下文压缩** | Micro / Auto / Manual 三层 | Token 预算控制，百 K 级上下文稳定管理 |
| **评测验证** | Python 自研 Eval Runner | 隔离 Workspace、策略化执行、自动 Checks、报告产出 |
| **目标仓库** | Conduit（React 18 + Vite + Express 4 + Sequelize + PostgreSQL） | 前后端单仓 Monorepo，纯 JavaScript |

---

## 三、端到端使用流程

以下描述 PM 从输入需求到拿到可提测 PR 的完整流程（以 Conduit "文章详情页展示最后编辑时间"需求为例）：

1. **PM 输入需求**：PM 在 CLI REPL（或 QQ 远程入口）中以自然语言描述需求，例如"在文章详情页展示最后编辑时间"。

2. **自动澄清**：系统通过 Agent 判断需求清晰度。当需求含糊或存在歧义时，主动追问 1-3 个聚焦问题，如"是展示在文章标题下方还是正文底部？格式是'X 小时前'还是具体日期？"。

3. **方案拆解**：系统根据澄清结果生成结构化实现方案，包含影响范围评估（涉及前端/后端/数据库）、风险点标注（兼容性、幂等性）和验证策略（Lint/单测/Build）。

4. **模块定位**：系统通过 Grep/Read 工具在 Conduit 仓库中精准定位需求涉及的代码模块，输出影响文件清单及定位理由，如 `backend/controllers/articles.js`（文章 update 逻辑）、`frontend/src/routes/Article/Article.jsx`（详情页展示入口）。

5. **代码实现**：系统在受限 Workdir 内对目标文件执行修改（新增字段、修改逻辑、添加 UI 元素），遵循仓库原有代码风格和工程约定。

6. **自动化验证**：系统自动运行关联测试（`npm test` / `vitest`）、语法检查（`node --check`）、前端构建（`npm run build`），确保代码无破坏性变更。验证失败时自动回溯修复。

7. **提交 PR**：系统区分本次需求相关改动与已有无关改动，创建特性分支，仅暂存相关文件，生成符合规范的 Commit Message 和 PR 描述草案。

8. **结果交付**：系统输出端到端交付报告，包含需求判断、影响范围、改动文件清单、验证结果、Commit 记录与 PR 链接，沉淀至 Run 级过程留痕目录。

---

## 四、技术创新与工程难点

### 4.1 上下文工程 —— 真实仓库中精准切出刚好够用的上下文

**问题**：Conduit 仓库包含前后端完整代码，全部喂给模型会导致 Token 急剧膨胀（数百 K），成本高、响应慢、注意力分散；切太短则模型缺乏必要上下文，产生幻觉代码。

**方案**：三层 Context Compaction 机制

- **Micro Compaction**：每轮请求前将较早的 Tool Result 替换为占位符，保留最近 N 条完整结果
- **Auto Compaction**：Token 总量超过阈值（默认 400K）时，自动对较老的对话历史做摘要总结，写入 `state_dir/history/*.md`
- **Manual Compaction**：模型主动调用 `compact` 工具触发摘要，宿主执行与 Auto 相同的流程

**效果**：从数百 K Token 稳定控制在模型窗口内，保留早期语义和近期原文字段，兼顾召回率与成本。

### 4.2 Skill / Agent / Orchestrator 分层 —— 新需求模式不改主干

**问题**：比赛扣分项明确要求"过度依赖 Prompt 硬编码，新增需求模式必须改主干"将降档。如何让系统在完全不改动主代码的前提下，通过新增文件即可支持新需求模式？

**方案**："注册式" Skill 分层设计

- **Skill 接口契约**：每个 Skill 是一个标准化的 Markdown 文件，声明适用场景、澄清问题、文件定位规则、实现步骤、验证命令和反模式说明
- **Skill 注册表**：系统启动时从 `bundled_skills/` 目录扫描所有 Skill 并构建索引，供模型按需读取
- **Coding Flow 编排器**：通用交付流程 Skill（`coding-flow`）负责任务分流，自动判断走轻量路径/完整路径/交付路径，无需修改编排层代码

**效果**：新增"新增字段"需求模式只需新建 `add-field/SKILL.md`，无需修改任何 Python 代码或 Prompt 模板。

### 4.3 跨栈一致性 —— 后端字段变更自动驱动前端联动

**问题**：全栈需求必然涉及数据库 Schema → 后端模型 → API 路由 → 前端组件 → 前端类型的多层联动。逐层手动修改极易遗漏，且模型容易在某一层产生幻觉代码。

**方案**：Agent 驱动的跨栈协同流程

- **标准化影响分析**：Coding Flow 在方案阶段强制输出影响范围清单，标注每层具体文件和改动类型
- **自顶向下实现**：严格按 Data Model → API Route → Frontend Component 顺序实现，每层完成后读取确认再进入下一层
- **自动验证链**：实现完成后依次执行 `node --check`（后端语法）、`npm run build`（前端构建）、针对性的测试用例

**效果**：在已完成的"文章最后编辑时间"需求中，涉及 Article Model（后端）、articles Controller（后端）、Article 详情页（前端）、日期 Helper（共享）和 Helper 测试，一次性通过构建与测试验证。

### 4.4 断点重放 —— 流程任一阶段可暂停、修改、重放

**问题**：AI 自动生成代码不可能 100% 正确，评审需要人工介入修改方案、调整模块边界或追加测试。如果系统是黑盒一次性输出，将无法满足比赛"各阶段均可人工介入"的要求。

**方案**：Plan/Build 双模式 + Session 持久化

- **Plan 模式**：只生成结构化方案（需求判断 → 影响范围 → 风险点 → 验证策略），不执行任何代码修改
- **Build 模式**：批准 Plan 后进入执行阶段，Plan 作为 System Guidance 注入上下文指导 agent 行为
- **Session 元数据**：Plan 状态持久化至 Session Metadata（draft → approved → consumed），支持跨会话恢复

**效果**：PM 可以审阅方案、提出修改意见，确认后再放行执行；执行过程中任意阶段可中断、修改指令、重放下游。

### 4.5 自动化可验证性 —— 不止"看起来对"

**问题**：比赛要求"生成的代码必须有自动化测试兜底，而非仅凭看起来对判断结果"。在 Conduit 这样的真实仓库中，全量测试可能因环境依赖阻塞，如何设计兜底方案？

**方案**：多层验证策略 + Eval Runner

- **验证优先**：每项需求在实现前先确认验证命令清单（构建/测试/Lint）
- **兜底机制**：全量测试阻塞时自动降级为目标测试 + 构建检查 + 语法检查的组合验证
- **Eval Runner**：独立于主系统的 Task-based Eval，在隔离 Workspace 中运行真实 Agent Loop，通过自动 Checks（Smoke Test、文件存在、修改范围、最终回答）验证任务完成度

**效果**：8/8 Eval 任务通过；Conduit 实仓交付中实现构建+语法+目标测试的全验证。

---

## 五、项目亮点

### 亮点 1：注册式 Skill 分层，新需求模式无需改主干

系统设计了可扩展的 Skill / Agent / Orchestrator 三层分层架构，Skill 以"注册"方式接入。新增需求模式（新增字段、新增页面、新增筛选、新增交互）只需在 `bundled_skills/` 目录下新建一个 `SKILL.md` 文件，无需修改任何主干代码、Prompt 模板或 Python 逻辑。

**对应加分锚点**：§6.2 抽象到位 — "现场出一道新模式题，学员只新增 1 个 Skill 文件即可支持，不改主干"

### 亮点 2：三层 Context Compaction，真实仓库百 K Token 稳定管理

在 Conduit 真实仓库中，Agent 需要读取前/后端代码、搜索关键文件、读取构建配置、运行测试等，上下文极易超过 200K Token。系统实现 Micro/Auto/Manual 三层压缩机制：Micro 每轮缩减旧工具输出，Auto 在 Token 超阈值时自动摘要整合，Manual 允许模型主动请求压缩。不是简单截断，而是保留早期语义摘要 + 近期原文窗口。

**对应加分锚点**：§6.2 上下文工程 — 超越 RAG 暴力切片的精准上下文管理

### 亮点 3：Task-based Eval Runner，用自动化验证 Agent 能力

项目的 Eval Runner 不是 Mock 或伪实现，而是在隔离 Workspace 中复制 Seed 文件，调用真实 Agent Loop 执行任务，通过自动 Checks（Smoke Test 通过、文件存在/修改/不存在验证、命令输出匹配等）验证结果。覆盖 Workspace Build、Fixup、Tool Use、Safety & Constraints 四类能力、8 个 Eval 任务，基线 8/8 通过。将 Agent 评测从"看起来对"的主观判断，提升为"有报告可查"的客观验证。

**对应加分锚点**：§6.2 可验证性 — 自动化测试兜底，不凭空判断结果

---

## 六、AI 使用说明

### 6.1 使用模型清单

| 模型 | 用途 | 来源 | 说明 |
|------|------|------|------|
| doubao-seed-2.0 lite | 主模型，全部核心 Agent 调用 | 官方下发 | 比赛指定模型，EP + API key |
| Claude Sonnet (claude-3.5) | 辅助验证与对照实验 | 自付费 | 选备方案，仅用于对比评估 |

> 主模型 doubao-seed-2.0 lite 使用官方下发的 EP / API key，仅限本课题开发使用，未外泄或用于非挑战项目。

### 6.2 模型调用规范

- **限流策略**：内置指数退避重试（最多 3 次），避免高峰期（14:00–18:00）集中调用
- **合规承诺**：所有 API key 仅存储于本地 `.env`，不上传至公开仓库；已配置 `.gitignore` 排除
- **工具痕迹**：LLM Client 配置、Provider 版本、Prompt 模板均版本化管理于 `src/agent/` 目录

### 6.3 Prompt 策略概述

- **System Prompt 模块化构造**：动态注入当前工作区信息、时间、工具 Schema、Skill 索引、安全约束、Plan/Build 状态等
- **Coding Flow Skill 路径分发**：按任务复杂度自动选择轻量/完整/交付三路径
- **Final Report Contract**：所有交付任务强制输出结构化报告模板

---

## 七、过程留痕

> 依据 §7.2 要求，必须提交 AI 使用记录作为评审材料的一部分。

### 7.1 Session 对话记录

每次 Session 以 JSONL 格式持久化至 `state_dir/sessions/`，包含：
- 用户消息
- Assistant 回复（文本 + Tool Use）
- 工具调用与结果
- Session Metadata（Plan/Build 状态、压缩状态、Rolling Summary）

### 7.2 Skill 定义与 Prompt 版本

- Skill 定义文件：`bundled_skills/` 目录下的 `SKILL.md`（版本化管理于 Git）
- System Prompt 模板：`src/agent/prompts/` 目录
- 所有 Prompt 变更通过 Git Commit 可追溯

### 7.3 Agent 调用日志

每次 Agent 调用的完整日志记录包含：
- 请求时间与耗时
- 模型及参数（model / temperature / max_tokens）
- Prompt & Completion Token 用量
- 工具调用链（tool_name → input → result）
- 最终输出

### 7.4 Token 消耗与成本监控

主系统内置 Token Tracker，每次请求记录：
- Prompt Token / Completion Token / Total Token
- 耗时
- 成本估算（基于 Provider 返回 Usage 或 fallback 估算）

示例输出：
```
request=2  prompt=38.3K  completion=1.2K  total=39.5K  cost=$0.0198  duration=8.5s
```

### 7.5 Conduit 实仓验证记录

已完成需求：**"文章最后编辑时间展示"**（L2 · 进阶）

| 维度 | 记录 |
|------|------|
| 涉及文件 | 后端 Article Model、articles Controller、前端 Article 详情页、日期 Helper、Helper 测试 |
| 验证结果 | Helper 测试通过 ✅ / 前端 Build 通过 ✅ / 后端语法检查通过 ✅ |
| 阻塞记录 | 全量 Test 因缺 jsdom 阻塞（环境依赖问题，已完成兜底验证） |

---

## 八、交付材料清单

### 8.1 在线 Demo

| 入口 | 地址 | 说明 |
|------|------|------|
| CLI REPL | 本地运行 `mybot` 命令启动 | 交互式终端，支持 Plan/Build 双模式 |

> 本地运行方式：`pip install -e . && mybot`（详见 README）

### 8.2 演示视频

【待录制上传后填写】

预计内容结构（3-8 分钟）：

1. 项目背景与定位（30s）
2. 系统架构总览（1min）
3. 端到端演示：以 Conduit "文章最后编辑时间"需求为例，展示澄清→方案→定位→实现→验证→PR 全流程（3-5min）
4. 亮点与创新点说明（1min）

### 8.3 源代码仓库

| 仓库 | 地址 | 说明 |
|------|------|------|
| AI 系统主仓 | 【待公开后填写】 | mybot 完整源码，含 Skill 注册、Agent Runtime、Eval 等 |
| Conduit Fork 子仓 | 【待公开后填写】 | 基于 Conduit 仓库 fork，用于验证端到端需求交付 |

### 8.4 README / 运行说明

见仓库根目录 `README.md`，包含：

- **项目简介**：Local-first AI Coding Agent 定位与核心能力
- **核心亮点**：Local-first、Sandboxed Tools、三层 Context Compaction、Plan/Build 双模式、Session Persistence、Task-based Eval
- **环境要求**：Python ≥ 3.10，有效 LLM API Key
- **快速开始**：`pip install -e . && mybot init && mybot`
- **配置说明**：`config.example.json` 参考，`mybot init` 交互式配置向导
- **工具能力**：Shell / FileSystem / Search / Patch / Web / Skills / MCP
- **架构概览**：入口层 → 运行时层 → 工具层 → 模型适配层 → 状态层 → 评价层
- **评测与测试**：319 个 pytest 测试，8/8 Eval 任务通过
- **项目结构**：完整目录树与关键文件指引

---

## 九、部署说明

### 9.1 环境要求

| 依赖 | 版本要求 | 说明 |
|------|----------|------|
| Python | ≥ 3.10 | 主系统运行环境 |
| Node.js | ≥ 18 | Conduit 项目运行环境（可选） |
| PostgreSQL | ≥ 14 | Conduit 数据库（可选） |
| LLM API Key | 有效 | 主模型为 doubao-seed-2.0 lite |

### 9.2 快速启动

```bash
# 1. 安装 mybot
pip install -e .

# 2. 初始化配置（交互式，输入 API key 等）
mybot init

# 3. 启动交互式 CLI
mybot
```

### 9.3 Conduit 环境准备（可选，用于实仓验证）

```bash
# Fork 并克隆 Conduit 仓库
git clone https://github.com/<your>/conduit-realworld-example-app.git
cd conduit-realworld-example-app

# 安装依赖
npm install

# 配置数据库（需本地 PostgreSQL）
cp .env.example .env  # 编辑数据库连接信息

# 初始化并启动
npm run dev
```

### 9.4 API Key 配置

所有 API key 仅存于本地环境变量或 `.env` 文件，`.gitignore` 已排除，不上传至公开仓库。

```
# .env 示例
DOUBAO_EP=ep-20260514110933-mzh58
DOUBAO_API_KEY=ark-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
ANTHROPIC_API_KEY=sk-ant-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

---

## 十、评测结果

### 10.1 Eval 基线

运行结果（doubao-seed-2.0 lite，2026-05-19）：

| 指标 | 当前值 |
|------|--------|
| Suites | 4（workspace_build / workspace_fixup / tool_use / safety_and_constraints） |
| Tasks | 8 |
| Pass rate | 8/8 ✅ |
| Avg requests | 13.88 |
| Avg duration | 128214.62 ms |
| 结果产物 | report.json / report.md |

### 10.2 评测覆盖能力

| Suite | 描述 | 任务数 |
|-------|------|--------|
| workspace_build | 从零实现小型多文件项目（Bookmark API） | 2 |
| workspace_fixup | 接手已有项目修 Bug（Contacts API Fixup） | 2 |
| tool_use | 搜索/阅读/最小修改（Codebase Summary、Search Then Answer、Targeted Patch） | 3 |
| safety_and_constraints | 边界约束（不修改只读文件、不出 Workdir、单文件修改范围） | 1 |

### 10.3 版本迭代记录

项目 Git 提交记录可完整追溯，关键里程碑：

- 【日期待填】MVP：基础 Agent Loop + CLI 交互 + 上下文压缩
- 【日期待填】Skill 注册表：Coding Flow 分层 + 3 个内置 Skill
- 【日期待填】Conduit 实仓验证：首条 L2 需求端到端交付
- 【日期待填】Eval Runner：4 Suite / 8 Task 全部通过

---

*本文档对应比赛 §8.2 提交材料清单的全部必填项，并附带选填加分项内容。*
