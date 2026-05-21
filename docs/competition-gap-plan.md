# 比赛要求差距评估与下一步计划

日期：2026-05-21

## 当前定位

`mybot` 当前已经具备一个 local-first AI coding agent runtime：可以通过 CLI / QQ 远程入口与用户交互，通过 Python runtime 承接会话状态、工具调用、计划生成、代码修改、测试执行和结果返回。

根据导师补充口径，比赛中的“前端”和“后端”不强制限定为 Web 页面和 Node 服务，重点是：

- 有可演示的人机交互入口。
- 有明确的服务层或流程编排层。
- 有真实 AI 编排能力，能操作目标仓库并完成工程交付。

因此，当前项目不需要优先重做 Web / Node 外壳。下一阶段重点应放在 Conduit 实仓端到端交付链路的固化。

## 已满足或基本满足的要求

| 要求 | 当前状态 | 说明 |
| --- | --- | --- |
| 人机交互入口 | 基本满足 | 已支持本地 CLI REPL、Plan / Build 模式、QQ 远程单聊入口。 |
| 服务 / 编排层 | 基本满足 | Python runtime 已包含 agent loop、session manager、message router、tool registry、planning、eval runner。 |
| AI 编排能力 | 基本满足 | 已支持 system prompt、skills、subagent、MCP、工具调用、上下文压缩。 |
| 真实仓库读写 | 已满足 | 可在目标项目目录运行 `mybot`，以该项目作为 workdir 进行搜索、读取、修改和命令执行。 |
| Conduit 实仓修改能力 | 初步满足 | 已在 Conduit 项目中完成“文章最后编辑时间展示”需求，涉及前端详情页、后端 update 逻辑、helper 与测试。 |
| 方案 / 执行过程 | 部分满足 | Plan / Build 能支持先规划后执行；实际执行中也有阶段性说明，但还缺固定结构化产物。 |
| 模块定位 | 部分满足 | agent 能通过 `grep` / `read_file` 定位相关文件，但最终报告中还缺结构化“模块定位结果”。 |
| 自动化验证 | 部分满足 | 已能运行 frontend build、后端 `node --check`、targeted vitest；全量 test 受 `jsdom` 缺失阻塞。 |
| 可观测性 | 部分满足 | 已输出 token、request 数和成本估算；还缺按 run 聚合的 latency / cost / 阶段日志。 |
| 安全与边界 | 较好 | 已有 workdir sandbox、外部文件读取审批、bash 风险控制等。 |
| 过程留痕 | 部分满足 | 有 session history、终端日志和开发记录；还缺按比赛阶段组织的 run 目录。 |

## 当前验证样例：第 17 项需求

已在 Conduit 目标项目中执行：

> 文章最后编辑时间展示：利用 `updatedAt` 在文章详情页展示“最后编辑于 X 小时前”，同时后端保证 update 会刷新该字段。

本次执行已完成：

- 定位后端 `Article` model、文章 controller、前端文章详情页、日期 helper。
- 修改后端 `backend/controllers/articles.js`，在文章 update 保存前刷新 `updatedAt`。
- 修改前端文章详情页，展示最后编辑时间。
- 新增 `relativeTimeFormatter` helper。
- 新增 helper 单测。
- 运行 targeted helper test，通过。
- 运行 frontend build，通过。
- 运行后端 controller 语法检查，通过。
- 发现全量 test 被现有环境问题阻塞：缺少 `jsdom`。

本次样例证明：

- `mybot` 可以在 Conduit 实仓中进行真实代码改动。
- 可以完成前后端协同修改。
- 可以新增测试并运行验证。
- 可以在验证失败时识别环境阻塞并做替代验证。

本次样例仍缺：

- 执行前的结构化需求判断。
- 明确的结构化方案拆解。
- 明确的模块定位报告。
- 明确 lint 检查结果。
- 干净 commit。
- PR 创建或 PR 草案。
- 按比赛阶段沉淀的 run 报告。

## 未完成的关键要求

### 1. 固定比赛交付链路

当前可以通过自然语言提示让 agent 完成任务，但还没有固定命令或固定流程来表达：

```text
PM 需求 -> 澄清 -> 方案 -> 模块定位 -> 实现 -> 验证 -> 提交 / PR
```

需要补齐：

- 固定执行模板。
- 固定阶段输出。
- 每个阶段可保存结果。
- 最终生成可提交报告。

### 2. 结构化澄清能力

当前已通过 system prompt 增强模糊需求判断，但还缺独立结构化产物。

建议输出：

```json
{
  "clarity": "clear | needs_clarification | risky",
  "questions": [],
  "assumptions": [],
  "riskNotes": []
}
```

### 3. 结构化模块定位能力

当前模块定位依赖 agent 搜索与阅读，过程可行，但结果没有固定格式。

建议输出：

```json
{
  "targetFiles": [
    {
      "path": "frontend/src/routes/Article/Article.jsx",
      "reason": "文章详情页展示入口"
    }
  ],
  "verificationCommands": []
}
```

### 4. Lint / 单测闭环

当前能运行测试和构建，但还需要明确：

- 当前 Conduit 项目是否有 lint script。
- 如果有，必须运行并记录结果。
- 如果没有，必须说明没有 lint，并给出替代验证。
- 全量 test 被 `jsdom` 阻塞时，要记录为环境阻塞，并运行 targeted tests / build / syntax check 作为替代验证。

### 5. Git commit / PR 闭环

当前还没有把执行结果进入 commit / PR 阶段。

需要补齐：

- 区分本次需求相关改动和已有无关改动。
- 只暂存相关文件。
- 生成 commit。
- 创建分支。
- 推送并创建 PR，或至少生成 PR 标题与描述草案。

### 6. Run 级过程留痕

当前 session history 是通用会话记录，不够贴合比赛展示。

建议新增每次需求执行的 run 目录：

```text
runs/<run-id>/
  requirement.md
  clarification.json
  plan.md
  locate.json
  patch.diff
  test.log
  summary.md
  pr.md
  events.jsonl
```

### 7. 通用 Coding Flow Skill 与需求模式 Skills

当前 skills 基础存在，但需要一个把“代码任务 -> 澄清 -> 方案 -> 模块定位 -> 实现 -> 验证 -> 提交 / PR”固化下来的通用 coding flow Skill。

第一优先级不是写死 Conduit，而是新增通用 `coding-flow` Skill。Conduit 只是比赛指定的 sandbox repo，用来验证这套通用工作流是否有效。

建议优先补：

- `coding-flow`：通用代码任务与端到端交付流程 Skill。
- `add-tab`：新增 Tab 类需求模式 Skill。
- `add-field`：新增字段类需求模式 Skill。
- `add-filter`：新增筛选类需求模式 Skill。
- `add-interaction`：新增交互类需求模式 Skill。

每个 Skill 应包含：

- 适用场景。
- 需要澄清的问题。
- 常见涉及文件。
- 实现步骤。
- 验证命令。
- 常见反模式。

## 下一步执行计划

### P0：把第 17 项样例补成完整 MVP 链路

目标：把已经完成的“文章最后编辑时间展示”整理成可展示的完整比赛样例。

任务：

1. 让 agent 生成第 17 项的结构化链路报告：需求判断、方案拆解、模块定位、改动文件、验证结果、阻塞说明。
2. 检查 Conduit 是否存在 lint script，并运行或记录缺失原因。
3. 检查 `git status` / `git diff`，区分本次相关改动和无关改动。
4. 只暂存第 17 项相关文件。
5. 提交 commit。
6. 生成 PR 标题和描述草案；如果环境允许，创建真实 PR。
7. 保存本次执行报告到 `runs/<run-id>/summary.md` 或文档中。

完成标准：

- 有一份完整 run 报告。
- 有明确验证结果。
- 有干净 commit。
- 有 PR 链接或 PR 草案。

### P1：用内置 `coding-flow` Skill 固化代码交付流程

目标：以后每个比赛需求都能按固定链路执行，而不是临时手写长 prompt。

任务：

1. 新增内置 `coding-flow` Skill：任务分流 -> 澄清 -> 方案 -> 模块定位 -> 实现 -> 验证 -> 提交。
2. 在 Conduit 目标项目中使用该 Skill 跑第 17 项和至少 1 条 L1 需求。
3. 规定最终回答必须包含：需求判断、影响范围、风险点、模块定位、验证命令、提交文件、PR 草案。
4. 后续再将高频需求模式抽象成 `add-tab` / `add-field` / `add-filter` 等 Skill。

完成标准：

- 不依赖临场发挥，也能稳定跑出比赛链路。
- 至少有 2 条 Conduit 样例记录。

### P2：补通用需求模式 Skill

目标：回应比赛对 Skill 抽象的要求，避免被认为只是 prompt 硬编码。

任务：

1. 新增 `add-tab` Skill。
2. 新增 `add-field` Skill。
3. 每个 Skill 写清楚适用场景、澄清问题、文件定位规则、实现步骤和验证方式。
4. 用 `add-tab` 在 Conduit 上跑“个人主页 About Me Tab”。
5. 用 `add-field` 在 Conduit 上跑“文章加封面图字段”。

完成标准：

- 新需求模式能通过选择 Skill 提升稳定性。
- 至少一个现场题型可以主要靠新增 / 读取 Skill 支撑。

### P3：补 run 级留痕与观测

目标：增强答辩展示和加分项。

任务：

1. 保存每次需求执行的事件流 `events.jsonl`。
2. 保存 token、request 数、耗时、成本估算。
3. 保存 patch diff、test log、最终 summary。
4. CLI 输出 run summary 表格。

完成标准：

- 每次需求执行后可复盘。
- 可展示 token / latency / cost。
- 可说明失败点和重试过程。

### P4：准备提交材料

目标：满足比赛材料完整度。

任务：

1. 更新 README，增加比赛场景说明和 Conduit 运行方式。
2. 绘制架构图：交互入口、Python runtime、Agent loop、Tools、Conduit repo、Git/PR。
3. 整理 AI 使用记录：关键对话、Prompt 版本迭代、Skill 定义、Agent 调用日志。
4. 录制 3-8 分钟演示视频。
5. 清理文档中的真实 API key 或敏感信息，避免公开泄露。

完成标准：

- README 可独立说明如何运行 demo。
- 有架构图和演示视频。
- 有 AI 使用说明和关键工程难点说明。
- 仓库公开前无敏感 key。

## 推荐优先级

当前最应该先做：

1. 补第 17 项的结构化链路报告。
2. 跑 lint 检查或记录无 lint。
3. 区分相关 / 无关改动并提交干净 commit。
4. 生成 PR 草案或真实 PR。
5. 将这条样例作为 MVP demo case。

暂时不优先做：

- 重做 Web UI。
- 重写为 Node 后端。
- 复杂监控面板。
- 复杂自动重放系统。

原因：根据导师口径，当前 CLI / QQ + Python runtime 已能覆盖交互层和服务编排层。比赛成败关键在于 Conduit 实仓端到端交付闭环，而不是技术栈形式。

## 当前结论

`mybot` 的底座能力已经较强，已经能够在 Conduit 目标项目中真实完成代码修改和验证。当前距离比赛 MVP 的主要差距不是“没有前端/后端”，而是缺少固定、可展示、可复盘的 Conduit 交付流程。

下一阶段应围绕一条已完成的真实需求，把它补全为：

```text
结构化需求判断 -> 方案拆解 -> 模块定位 -> 代码实现 -> Lint/测试验证 -> 干净 commit -> PR 草案/链接 -> run 报告
```

这条链路跑通后，再扩展到 Conduit Skills、更多需求模式和可观测性加分项。
