# 11 Skills、Steering 与用户画像：长期上下文如何进入 agent

## 在主流程中的位置

这组能力负责给模型提供长期规则和可复用知识，但不会把所有内容都塞进每轮 prompt。

主流程位置：

```text
CLI startup
 -> sync bundled skills / templates
 -> system_prompt injects USER.md and rules
 -> model uses list_skills/read_skill when needed
 -> model reads AGENTS.md when code task needs project rules
```

## 三类长期上下文

| 类型 | 作用域 | 用途 |
| --- | --- | --- |
| `AGENTS.md` | 当前项目 | 项目架构、命令、约定、工作流 |
| `USER.md` | 全局用户 | 跨项目偏好、长期事实、沟通风格 |
| Skills | 项目/用户/内置 | 某类任务的操作说明、脚本、模板 |

## 为什么不全部注入 system prompt

如果每轮都注入所有项目规则、用户画像和 skills：

- 固定 token 成本高。
- skills 列表可能动态变化。
- 大量无关规则会干扰简单任务。

当前策略是分层加载：

- `USER.md` 通常较短且长期重要，可以注入。
- `AGENTS.md` 可能很长，代码任务时按需读取。
- skills 动态发现，通过工具 list/read。

## Skills 机制

skills 是目录化能力说明，通常包含：

```text
skills/<name>/SKILL.md
skills/<name>/scripts/...
skills/<name>/templates/...
```

模型通过工具使用 skills：

- `list_skills`：列出当前可用 skills。
- `read_skill`：读取某个 skill 的 `SKILL.md` 或资源文件。

这样模型不需要凭静态 prompt 猜测有哪些 skill。

## AGENTS.md 项目规则

`AGENTS.md` 记录项目级知识，例如：

- Project overview。
- Commands。
- Architecture。
- Workflows。
- Manual Notes。

当前 system prompt 不再全文注入 AGENTS，而是告诉模型：涉及代码修改、调试、测试、构建或项目约定时，先读取 `workdir/AGENTS.md`。

## `/init` 如何生成 AGENTS.md

1. 检查当前工作区是否已有 AGENTS.md。
2. 用子 agent 分析项目结构和关键文件。
3. 生成自动区块。
4. 保留人工维护区块。
5. 分析结果为空或质量不足时，不覆盖已有有效内容。

核心原则：自动化生成，但不破坏人工知识。

## USER.md 用户画像

`USER.md` 位于全局状态目录，例如：

```text
~/.mybot/USER.md
```

它记录跨项目长期事实，例如：

- 用户偏好中文回答。
- 用户准备面试。
- 用户主要技术栈。
- 用户希望回答简洁或详细。

不应该记录一次性任务、临时日志或本轮 bug 细节。

## 为什么 USER.md 用专用工具

普通文件工具只能访问 `workdir`，而 `USER.md` 位于全局状态目录。如果允许普通文件工具访问它，会扩大文件权限边界。

所以项目提供：

- `read_user_profile`
- `update_user_profile`

这样既能维护长期用户画像，又不破坏 workdir 沙箱。

## 面试讲法

> 我把长期上下文分成三类。AGENTS.md 是项目规则，但不每轮注入，只有代码任务按需读取；USER.md 是全局用户画像，用专用工具读写，避免突破 workdir 边界；skills 是可复用操作说明，通过 `list_skills` 和 `read_skill` 动态发现。这样既减少 token 成本，也避免模型不知道当前有哪些技能。

## 常见追问

### skills 和 tools 有什么区别？

tools 是宿主可执行能力；skills 是给模型看的操作说明和资源。skill 通常指导模型如何组合工具完成某类任务。

### 为什么 USER.md 不放项目里？

用户画像属于个人长期偏好，不属于某个仓库。放全局状态目录可以跨项目共享，也避免误提交隐私。

### 长期记忆如何避免变垃圾桶？

system prompt 规定只记录 durable facts，更新前要先读，再小范围精确修改，不能把一次性任务流水写进去。
