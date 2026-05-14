# Skills、Steering 与用户画像面试笔记

## 模块定位

这一组能力负责给 agent 提供可复用知识和长期偏好：

- Skills：可发现、可读取的任务技能说明。
- Steering：项目规则文件，如 `AGENTS.md`。
- User profile：全局 `USER.md`，记录跨会话长期用户画像。

面试中可以说：这些能力解决的是 agent 的“长期上下文”和“可复用操作规范”问题，让模型不必每次都从零理解用户偏好和项目约定。

## 关键源码

| 文件/目录 | 作用 |
| --- | --- |
| `src/mybot/app/skills_loader.py` | 加载和同步 skills |
| `src/mybot/tools/skills.py` | `list_skills`、`read_skill` 工具实现 |
| `src/mybot/bundled_skills/` | 包内置技能，如 skill creator |
| `src/mybot/app/steering_sync.py` | steering 模板同步和读取 |
| `src/mybot/app/agents_init.py` | 创建/刷新 `AGENTS.md` |
| `src/mybot/app/agents_analyzer.py` | 分析代码库生成 AGENTS 自动区块 |
| `src/mybot/templates/USER.md` | 用户画像模板 |
| `src/mybot/tools/user_profile.py` | 用户画像读取和更新工具 |
| `src/mybot/app/prompt.py` | 注入 USER.md、skills 使用规则、AGENTS.md 读取规则 |

## Skills 机制

skills 是目录化的能力说明。项目支持从多个位置发现：

- 项目级 skills：适合和仓库一起共享。
- 用户级 skills：适合个人长期使用，通常位于 `~/.mybot/skills`。
- bundled skills：包内自带，启动时同步到用户 skills 目录。

模型不会依赖静态 prompt 猜测有哪些 skill，而是通过工具：

- `list_skills`：列出当前可用 skills。
- `read_skill`：读取某个 skill 的 `SKILL.md` 或资源文件。

这降低了技能幻觉和 prompt 过重问题。

## Steering：AGENTS.md

`AGENTS.md` 是项目级规则文件，类似 Claude Code/OpenCode 中的项目说明。它记录：

- 项目概览。
- 常用命令。
- 架构说明。
- 工作流。
- 人工备注。

当前 system prompt 不再全文注入 `AGENTS.md`，而是告诉模型：当任务涉及代码修改、调试、测试、构建、项目约定时，先读取 `AGENTS.md`。

这样兼顾了项目上下文和 token 成本。

## `/init` 自动生成 AGENTS.md

`/init` 会调用 `agents_init.py`：

1. 检查当前项目是否已有 AGENTS.md。
2. 用带工具的子 agent 分析代码库。
3. 生成自动区块。
4. 保留人工维护区块。
5. 如果分析结果为空或结构不完整，不覆盖已有有效内容。

这个设计重点是“自动化但不破坏人工内容”。

## USER.md 用户画像

`USER.md` 位于全局状态目录，例如：

```text
~/.mybot/USER.md
```

它保存跨项目、跨会话的长期用户信息，如：

- 用户常用语言。
- 沟通偏好。
- 技术栈。
- 身份背景。
- 长期规则。

system prompt 会在文件非空时注入 User profile 块，并明确要求：只有用户透露可持续信息时才更新，不要把一次性任务流水写进去。

## 专用用户画像工具

普通 workspace 文件工具不能访问全局 `USER.md`，必须使用：

- `read_user_profile`
- `update_user_profile`

这样可以把全局用户记忆和项目文件操作隔离，避免模型误把用户画像当成仓库文件修改。

如果 `USER.md` 不存在，`user_profile.py` 会从模板初始化，避免首次维护失败。

## 和其他模块的交互

- CLI 启动时同步 bundled skills 和 steering 模板。
- Prompt 注入 USER.md 内容和维护规则。
- Tools registry 注册 skills 和 user profile 工具。
- `/init` 通过 app/agents 模块生成项目 steering。
- Runtime 在代码任务中按 prompt 规则读取 AGENTS.md。

## 设计亮点

- skills 动态发现，避免静态 prompt 过期。
- AGENTS.md 按需读取，降低每轮固定 token。
- USER.md 只记录长期信息，避免污染记忆。
- 项目级规则和用户级画像分离，作用域清晰。
- 自动生成 AGENTS 时保留人工 notes，避免自动化覆盖人工知识。

## 面试讲法

> 我把长期上下文拆成三类：项目规则 `AGENTS.md`、用户画像 `USER.md` 和可复用 skills。AGENTS 记录仓库命令和架构，但不每轮全文注入，而是在代码任务时按需读取；USER.md 是全局长期记忆，用专用工具读写，避免和项目文件混在一起；skills 则通过 `list_skills` 和 `read_skill` 动态发现，避免模型凭 prompt 记忆可用技能。

## 常见追问

### 为什么 USER.md 不放在项目里？

用户画像是跨项目的个人偏好，不属于某个仓库。放在全局状态目录更符合作用域，也避免误提交隐私信息。

### 为什么 AGENTS.md 不全文注入？

全文注入会增加每轮固定 token 成本。项目任务需要时读取即可，闲聊或简单远程命令不需要携带整份项目说明。

### skills 和 tools 有什么区别？

tools 是宿主提供的可执行能力；skills 是给模型看的操作说明、流程或知识资源。skill 通常指导如何使用工具完成某类任务。

## Skills 发现顺序与作用域

skills 有作用域概念：

- 项目级 skill：适合当前仓库共享，例如项目内部发布流程、测试流程。
- 用户级 skill：适合个人长期使用，例如常用写作风格、部署习惯。
- bundled skill：随 mybot 分发，例如 skill creator。

读取时通常项目级优先，再找用户级。这样项目特定规则可以覆盖个人通用规则。

## Skill 文件结构可以如何理解

一个 skill 通常包含：

- `SKILL.md`：核心说明，告诉模型何时使用、怎么使用。
- 资源文件：脚本、模板、示例等。

`read_skill(name, resource="SKILL.md")` 允许读取 skill 内资源，但需要限制 resource 不能逃逸出 skill 目录。这个边界和 workdir 沙箱类似，都是为了防止任意路径读取。

## AGENTS.md 自动区块与人工区块

`/init` 生成 AGENTS.md 时，要避免覆盖用户手写内容。一个合理结构通常是：

```text
# AGENTS.md

<!-- BEGIN MYBOT AUTO -->
自动分析生成的项目概览、命令、架构、工作流
<!-- END MYBOT AUTO -->

## Manual Notes
用户自己维护的说明
```

刷新时只更新 auto 区块，保留 manual notes。若缺少标记或分析结果为空，则不盲目覆盖。

## USER.md 更新策略

USER.md 只应该记录“长期事实”，不记录临时任务。

适合记录：

- 用户偏好中文回答。
- 用户准备实习面试。
- 用户主要技术栈是 Python/React。
- 用户希望回答简洁或详细。

不适合记录：

- 本轮让我改某个 bug。
- 临时贴的一段错误日志。
- 一次性命令输出。

面试可以说：长期记忆要有写入门槛，否则会变成垃圾桶。

## 为什么 USER.md 用专用工具

普通文件工具只能访问 `workdir`，而 USER.md 位于全局 `~/.mybot/USER.md`。如果开放普通文件工具访问它，会破坏 workdir 边界。

所以项目提供专用工具：

- `read_user_profile`
- `update_user_profile`

这样既能维护长期用户画像，又不扩大普通文件工具权限。

## token 成本优化视角

skills、AGENTS 和 USER.md 都和 prompt token 有关：

- USER.md 内容通常较短且长期重要，可以注入。
- AGENTS.md 可能很长，所以按需读取。
- skills 数量可能动态变化，所以通过 list/read 工具发现。

这体现了不同上下文来源的加载策略不同，不是一股脑全塞进 system prompt。

## 面试 30 秒版本

> skills、AGENTS 和 USER.md 提供长期上下文。AGENTS.md 是项目规则，代码任务时按需读取；USER.md 是全局用户画像，用专用工具维护；skills 是可复用能力说明，通过 `list_skills` 和 `read_skill` 动态发现。这样既减少 prompt token，又避免模型不知道有哪些技能。

## 面试 1 分钟版本

> 我把长期上下文分成三个作用域。项目级的 AGENTS.md 记录仓库架构、命令和工作流，但不每轮注入，只有代码任务按需读取。用户级的 USER.md 保存跨项目偏好和长期事实，由专用 user_profile 工具读写，避免突破 workdir 文件边界。skills 则是可复用操作说明，项目级优先于用户级，模型通过 list/read 工具动态发现，而不是依赖静态 prompt。这个设计兼顾上下文质量、token 成本和作用域隔离。

## 深挖追问：长期记忆如何避免越写越乱

可以回答：

> system prompt 明确规定只记录 durable facts，不记录一次性任务。更新时要求先读 USER.md，再做小范围精确修改，而不是每轮重写。未来还可以增加 profile lint 或用户确认机制，进一步控制长期记忆质量。
