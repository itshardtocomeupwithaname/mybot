# tools 模块面试笔记

## 模块定位

`src/mybot/tools/` 是 agent 的行动能力层，定义模型能调用哪些工具、工具参数 schema、具体执行逻辑和安全边界。它让模型可以从“只会生成文本”变成能读文件、搜代码、运行命令、修改项目、查网页、操作桌面的 agent。

面试中可以说：tools 模块是 agent 从 ChatBot 变成 Coding Agent 的关键，但也带来了安全和边界问题，所以项目通过 registry、schema、workdir 约束和专用 handler 管理工具。

## 关键源码

| 文件 | 作用 |
| --- | --- |
| `src/mybot/tools/schemas.py` | 声明工具 schema，传给模型作为可调用工具列表 |
| `src/mybot/tools/registry.py` | 把工具名映射到 Python handler，并合并 MCP 工具 |
| `src/mybot/tools/definitions.py` | 对外导出工具注册构建入口 |
| `src/mybot/tools/filesystem.py` | `read_file`、`write_file`、`replace_in_file` |
| `src/mybot/tools/search.py` | `glob`、`grep` |
| `src/mybot/tools/shell.py` | `bash`，含后台命令支持 |
| `src/mybot/tools/patch.py` | `apply_patch` 补丁编辑 |
| `src/mybot/tools/web.py` | `web_search`、`web_fetch` |
| `src/mybot/tools/bg_registry.py` | 后台进程注册表和日志路径 |
| `src/mybot/tools/desktop/` | Windows 桌面自动化、截图、OCR、点击文字 |
| `src/mybot/tools/skills.py` | `list_skills`、`read_skill` |
| `src/mybot/tools/user_profile.py` | `read_user_profile`、`update_user_profile` |

## 工具注册流程

`registry.py` 的 `build_tool_registry(settings, client, mcp_manager=None)` 返回两个对象：

- `handlers`：工具名到 Python 函数的映射。
- `tools`：传给模型的工具 schema 列表。

`_standard_tool_handlers()` 会生成内置工具 handler。handler factory 会自动注入：

- `settings.workdir`：文件、搜索、shell、patch 等工具的沙箱根目录。
- `settings.state_dir`：后台进程注册和日志状态。
- web search 配置，如 provider、Tavily key、timeout。
- 用户画像根目录。

## schema 和 handler 分离

工具系统刻意把 schema 和执行函数分开：

- `schemas.py` 负责告诉模型工具叫什么、参数是什么。
- `registry.py` 负责告诉宿主这个工具名对应哪个 Python handler。

好处是模型可见接口和宿主实现解耦，也方便 MCP 工具动态合并。

## workdir 沙箱

路径类工具都围绕 `workdir` 解析相对路径，拒绝路径穿越。这样模型不能随便读写宿主机任意路径。

面试中可以强调：coding agent 调工具能力越强，越需要权限边界。这个项目的边界不是靠 prompt 口头约束，而是在工具实现层检查路径。

## 文件与补丁工具

常用文件工具：

- `read_file`：带行号、offset、limit，适合读取大文件片段。
- `write_file`：写新文件或完整覆盖。
- `replace_in_file`：精确字符串替换，支持 expected_count。
- `apply_patch`：更适合局部补丁和多文件改动。

设计上 prompt 鼓励优先 `apply_patch`，因为补丁更容易审计，不容易误覆盖整文件。

## shell 和后台进程

`bash` 支持前台命令和后台命令。后台命令会登记到 `state_dir/background/registry.json`，日志写到 `state_dir/background/logs/`。

这样可以支持 dev server、watcher 等长时间运行任务，同时避免把运行时状态写到用户工作区。

## search/web/desktop

- `glob` 和 `grep` 用于快速定位代码文件和内容。
- `web_search` 支持 Tavily 和 ddgs fallback。
- `web_fetch` 抓取网页正文。
- desktop 工具支持打开应用、聚焦窗口、截图、OCR、定位文本和点击文本。

这些工具让 agent 不只局限于代码文件，也能完成网页查询和本地 GUI 自动化。

## MCP 工具合并

`build_tool_registry()` 如果收到 `mcp_manager`，会：

1. 调用 `mcp_manager.get_handlers()` 获取外部工具 handler。
2. 调用 `mcp_manager.get_tools()` 获取外部工具 schema。
3. 把它们合并到内置工具列表。

MCP 工具使用 `mcp__` 前缀，避免和内置工具重名。

## 设计亮点

- 工具 schema 与 handler 分离，便于扩展。
- handler factory 统一注入 workdir/state_dir，减少重复代码。
- `list_tools` 根据当前实际工具列表生成，避免模型凭记忆幻觉工具。
- 支持 subagent 工具，但排除不适合子 agent 的危险或递归工具。
- 背景进程状态放在 state_dir，而不是业务仓库。

## 面试讲法

> tools 模块把模型的能力扩展到真实工程环境。模型看到的是 `schemas.py` 中的工具声明，runtime 执行时通过 `registry.py` 查找对应 handler。注册器会自动注入 `workdir`，所以文件、搜索、patch 和 shell 都运行在受限工作区内。工具结果会回填给模型形成多轮闭环。为了降低工具幻觉，我还做了 `list_tools`，让模型在用户询问能力时查询当前实际注册的工具，包括动态 MCP 工具。

## 常见追问

### 为什么不让模型直接执行任意 shell？

shell 能力风险很高，必须绑定 cwd、限制危险模式、记录后台进程，并在 prompt 和工具实现层共同约束。路径类操作更推荐专用工具，因为更可控。

### apply_patch 和 write_file 有什么区别？

`write_file` 是整文件写入或覆盖，适合新建文件。`apply_patch` 是局部 diff，适合修改已有代码，审计性更好，误伤更少。

### MCP 怎么接入？

MCP manager 发现外部 server 工具后返回 schema 和 handler，registry 把它们合并到当前工具列表。对 agent loop 来说，MCP 工具和内置工具调用方式一致。

## `build_tool_registry()` 详细拆解

`build_tool_registry(settings, client, mcp_manager=None)` 可以拆成四步：

1. `_standard_tool_handlers(settings)` 构造内置工具 handler。
2. 创建 `SubagentManager`，并注册 `run_subagent`。
3. 把静态 `TOOLS` schema 和 `RUN_SUBAGENT_TOOL` 合并成模型可见工具列表。
4. 如果存在 MCPManager，把 MCP tools 和 handlers 追加进去。

最后还会重写 `list_tools` handler：

```python
handlers["list_tools"] = lambda **_kwargs: run_list_tools(tools)
```

这意味着 `list_tools` 返回的是“当前 session 实际注册的工具”，包括 MCP 动态工具，而不是硬编码清单。

## handler factory 的价值

`_make_handler_factory(settings)` 是一个小但重要的抽象。它避免每个工具都手写类似代码：

- 合并默认参数。
- 从 kwargs 取 positional 参数。
- 自动把 `workdir` 插到第一个或最后一个参数。
- 对 `run_bash` 额外注入 `state_dir`。
- 固定一些配置，例如 web search provider、用户根目录。

面试可以说：这是典型的 adapter/factory 思路，把工具实现的函数签名和模型传入参数解耦。

## 工具类别详细说明

| 类别 | 工具 | 面试解释 |
| --- | --- | --- |
| Shell | `bash` | 执行验证命令、测试、构建、脚本；支持后台进程 |
| 文件 | `read_file`、`write_file`、`replace_in_file` | 读取带行号上下文、创建文件、精确替换 |
| 补丁 | `apply_patch` | 以 diff 形式做局部可审计修改 |
| 搜索 | `glob`、`grep` | 用路径模式和正则快速定位文件/代码 |
| 网页 | `web_search`、`web_fetch` | 搜索外部资料和抓取网页正文 |
| Skills | `list_skills`、`read_skill` | 动态发现和读取技能说明 |
| 用户画像 | `read_user_profile`、`update_user_profile` | 读取/维护全局 USER.md |
| 桌面 | `screenshot`、`ocr_screenshot`、`click_text` 等 | 控制本机 GUI 和截图/OCR |
| 元工具 | `list_tools`、`compact`、`run_subagent` | 查询工具、触发压缩、运行子 agent |

## 安全边界详细说明

工具安全不是只靠 prompt，而是多层组合：

1. system prompt 明确告诉模型路径工具只能在 workdir 内操作。
2. 文件和路径工具实现层解析路径并拒绝 `..` 越界。
3. shell 在 `workdir` 作为 cwd 运行。
4. 远程入口用白名单限制谁能触发工具。
5. eval 用 `modified_files_only`、`modified_files_none_of` 检查修改边界。

面试中可以强调：prompt 是行为指导，host-side check 才是安全边界。

## 工具结果为什么要截断

工具调用可能返回非常长的内容，例如完整日志、大文件、测试输出。如果全部塞回 session，会造成：

- token 成本暴涨。
- 下一轮模型注意力被噪音占据。
- 更容易触发上下文窗口限制。

所以 runtime 会限制 `tool_result_max_chars`，旧工具结果还会被 micro compaction 进一步压缩。

## 面试 30 秒版本

> tools 模块定义 agent 能做什么。`schemas.py` 提供模型可见的工具参数 schema，`registry.py` 把工具名映射到本地 handler，并自动注入 workdir/state_dir 等上下文。所有路径工具都限制在 workdir 内，工具结果回填给模型形成多轮闭环。MCP 工具也会动态合并进同一套 registry。

## 面试 1 分钟版本

> 工具系统分成 schema 和 handler 两层。schema 告诉模型有哪些工具、参数是什么；handler 是宿主实际执行函数。`build_tool_registry()` 会构造内置工具、subagent 工具和 MCP 动态工具，并返回 handlers 与 tools。handler factory 会统一注入 workdir、state_dir、web search 配置和默认参数。这样新增工具只需要补 schema 和实现函数，不需要改 agent loop。安全上，文件、搜索、patch 等路径工具都围绕 workdir 解析，远程入口还有白名单保护。

## 深挖追问：如何新增一个工具

可以回答：

1. 在 `tools/schemas.py` 增加工具 schema，定义 name、description、input_schema。
2. 在对应工具实现文件中写 `run_xxx()`。
3. 在 `tools/registry.py` 的 `_standard_tool_handlers()` 中注册 handler。
4. 如果工具会访问路径，要使用 workdir 解析并做越界校验。
5. 增加单元测试覆盖成功、失败和边界场景。
