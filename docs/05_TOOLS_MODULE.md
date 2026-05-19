# 05 tools 模块：模型如何真正读文件、改代码、跑命令

## 在主流程中的位置

tools 是 agent 的行动能力层。模型不会直接读文件或执行命令，它只返回结构化 `tool_use`；runtime 根据工具名找到 handler，在宿主侧执行。

主流程位置：

```text
LLM returns ToolUseBlock(name, input)
 -> runtime.agent_tools
 -> tools.registry handlers[name]
 -> run actual tool under workdir
 -> tool_result
 -> next LLM request
```

## 这个模块解决什么问题

Coding agent 要完成真实工程任务，必须能：

- 搜索文件。
- 读取代码。
- 修改代码。
- 运行测试和命令。
- 查询网页。
- 读取 skills。
- 操作桌面或截图。
- 调用 MCP 外部工具。

但工具越强，越需要安全边界，所以 tools 模块同时负责能力和约束。

## 关键文件

| 文件 | 职责 |
| --- | --- |
| `tools/schemas.py` | 模型可见的工具 schema |
| `tools/registry.py` | 工具名到 Python handler 的映射 |
| `tools/definitions.py` | 兼容导出入口 |
| `tools/filesystem.py` | `read_file`、`write_file`、`replace_in_file` |
| `tools/search.py` | `glob`、`grep` |
| `tools/shell.py` | `bash`、后台命令 |
| `tools/patch.py` | `apply_patch` |
| `tools/web.py` | `web_search`、`web_fetch` |
| `tools/skills.py` | `list_skills`、`read_skill` |
| `tools/user_profile.py` | `read_user_profile`、`update_user_profile` |
| `tools/desktop/` | Windows 桌面自动化、截图、OCR、点击文本 |

## schema 和 handler 为什么分开

- schema：给模型看的工具说明，包含 name、description、input_schema。
- handler：宿主实际执行的 Python 函数。

好处：

- 模型只知道工具接口，不直接拥有执行权。
- runtime 只按工具名调 handler，不关心具体实现。
- 新增工具主要改 schema 和 registry，不改 agent loop。
- MCP 动态工具也能合并到同一套列表。

## 工具注册流程

`build_tool_registry(settings, client, mcp_manager=None)` 返回：

- `handlers`：工具名 -> Python callable。
- `tools`：传给模型的 schema 列表。

注册过程：

1. `_standard_tool_handlers(settings)` 构造内置工具。
2. 创建 `SubagentManager`，注册 `run_subagent`。
3. 合并静态 `TOOLS` 和 `RUN_SUBAGENT_TOOL`。
4. 如果有 MCPManager，追加 MCP handlers 和 schemas。
5. 重写 `list_tools`，让它返回当前真实注册工具列表。

## handler factory 做什么

`_make_handler_factory(settings)` 统一处理：

- 合并默认参数。
- 把模型传入 kwargs 转成工具函数参数。
- 自动注入 `settings.workdir`。
- 对 `bash` 注入 `state_dir`。
- 注入 web search provider、Tavily key、timeout。
- 注入 user profile 根目录。

这样每个工具实现可以专注具体逻辑，不重复写配置注入代码。

## workdir 沙箱

路径类工具都围绕 `workdir` 解析路径，拒绝路径穿越。也就是说模型不能通过 `../` 随便读写宿主机任意文件。

这是 host-side check，不是单纯靠 prompt。

面试中可以强调：

> prompt 是行为指导，真正的安全边界在工具实现层。

## 关键工具类别

| 类别 | 工具 | 作用 |
| --- | --- | --- |
| Shell | `bash` | 运行测试、构建、脚本；支持后台进程 |
| 文件 | `read_file`, `write_file`, `replace_in_file` | 读文件、创建文件、精确替换 |
| 搜索 | `glob`, `grep` | 定位文件和代码内容 |
| Patch | `apply_patch` | 用 diff 形式做可审计编辑 |
| Web | `web_search`, `web_fetch` | 搜索和抓取网页正文 |
| Skills | `list_skills`, `read_skill` | 动态发现和读取技能 |
| 用户画像 | `read_user_profile`, `update_user_profile` | 维护全局 USER.md |
| Desktop | `open_app`, `open_url`, `list_windows`, `focus_window`, `type_text`, `press_keys`, `scroll`, `click`, `screenshot`, `crop_screenshot`, `ocr_screenshot`, `locate_text`, `click_text` | 本机 GUI 自动化 |
| 元工具 | `list_tools`, `compact`, `run_subagent` | 查询能力、压缩、委托子任务 |

## 每个工具的作用和存在原因

| 工具 | 作用 | 为什么存在 |
| --- | --- | --- |
| `list_tools` | 返回当前 session 实际可用的工具列表。 | 工具列表可能受配置、MCP server、运行环境影响；让模型在不确定能力边界时先自查，避免调用不存在的工具。 |
| `bash` | 在工作区内运行 shell 命令；可用 `background=true` 启动 dev server、watcher 等长进程。 | Coding agent 必须能运行测试、构建、lint、脚本和项目命令；单独封装 shell 可以集中控制 cwd、后台日志、风险判断和审批策略。 |
| `read_file` | 按路径读取文件，支持 offset、limit 和行号。 | 模型需要查看源码和配置，但不能直接访问宿主文件系统；专用读文件工具可以做 workdir 沙箱、分页读取和统一输出格式。 |
| `write_file` | 写入完整文件内容。 | 适合新建文件或生成完整小文件；与局部编辑工具分开，避免所有修改都走整文件覆盖。 |
| `replace_in_file` | 对文件中的精确文本做替换，支持期望匹配次数和 replace_all。 | 适合小范围确定性修改；通过精确匹配和 match-count 检查降低误改、漏改和替换到错误位置的风险。 |
| `read_user_profile` | 读取全局 `USER.md` 用户画像，缺失时按模板创建。 | 让 agent 能获取长期偏好和背景信息，但通过专用工具访问，避免把用户画像混在项目文件读写逻辑里。 |
| `update_user_profile` | 用精确替换更新全局 `USER.md`。 | 用户偏好需要跨项目持久化；单独工具可以限制它只保存耐久信息，不把一次性任务细节写入长期画像。 |
| `list_skills` | 列出当前项目和用户可用 skills。 | skills 是可插拔工作流，模型不能假设有哪些；先列出可以帮助模型选择合适流程。 |
| `read_skill` | 按 skill 名称读取 `SKILL.md` 或 skill 内资源。 | skills 不是普通项目源码，使用专用读取入口可以隐藏目录布局，并让模型按名称加载能力说明。 |
| `apply_patch` | 应用 `*** Begin Patch` / `*** End Patch` 格式的文件补丁，支持 add、delete、update。 | 代码修改需要可审计、局部、低覆盖风险；patch 比整文件写入更适合已有代码修改。 |
| `glob` | 按 glob pattern 查找工作区内文件路径。 | 在未知项目中先定位候选文件，比让模型猜路径可靠；也比 shell `find` 更容易做路径约束和结果截断。 |
| `grep` | 按正则搜索文件内容，支持 include/exclude、大小写、上下文和最大结果数。 | Coding agent 经常需要找符号、调用点、配置项；专用搜索工具比 shell grep 更安全、输出更结构化。 |
| `web_search` | 关键词搜索网页，优先 Tavily，否则使用 ddgs，返回标题、摘要和链接。 | 当项目问题依赖外部文档、错误信息或最新资料时，模型需要可控地获取外部线索。 |
| `web_fetch` | 抓取 http(s) URL 正文并转成可读文本，可限制最大字符数。 | 搜索结果只给摘要，不足以理解文档；fetch 让模型读取指定网页内容，同时集中处理截断和格式化。 |
| `open_app` | 启动本机桌面应用，可附带文件、URL 或参数。 | 有些任务需要打开浏览器、编辑器或其他 GUI 程序；桌面能力让 agent 不局限于终端。 |
| `open_url` | 用默认浏览器打开 URL。 | 适合需要人工可见页面、OAuth 登录、网页验证或 GUI 检查的场景。 |
| `list_windows` | 列出当前可见窗口，可按标题过滤。 | GUI 自动化前必须知道有哪些窗口和窗口 ID；这是后续聚焦、截图、点击的基础。 |
| `focus_window` | 根据窗口 ID 或标题把窗口切到前台。 | 键盘输入和点击依赖当前焦点；显式聚焦可以减少误操作到错误窗口。 |
| `type_text` | 向当前聚焦窗口输入或粘贴文本。 | 用于填写表单、输入命令、编辑 GUI 文本；和 shell 分开，因为目标是桌面窗口而不是终端进程。 |
| `press_keys` | 在当前聚焦窗口发送快捷键或按键序列。 | GUI 操作常依赖 Enter、Tab、Ctrl+L、Ctrl+S 等快捷键；封装后模型不用直接调用底层自动化库。 |
| `scroll` | 滚动当前活动窗口。 | 网页和长页面验证需要移动视口；独立工具让滚动动作可表达、可限制。 |
| `click` | 按屏幕坐标或窗口相对坐标点击。 | OCR 或截图定位后需要真实点击；封装点击可以统一按钮、次数和坐标基准。 |
| `screenshot` | 截取全屏或窗口截图并保存到工作区。 | agent 需要观察 GUI 当前状态；截图是桌面自动化的视觉输入。 |
| `crop_screenshot` | 裁剪已有截图中的局部区域。 | 全屏 OCR 成本高且噪声多；裁剪后可聚焦关键区域，提高识别和验证质量。 |
| `ocr_screenshot` | 对截图做 OCR，返回文本块和坐标。 | 模型不能直接读屏幕文字；OCR 把 GUI 视觉状态转换成可推理的结构化文本。 |
| `locate_text` | 在截图 OCR 结果中查找指定文本并返回坐标。 | GUI 自动化经常要点击“确定”“登录”等文字；该工具把文本目标转成坐标目标。 |
| `click_text` | 在截图中找到指定文本并点击其位置。 | 这是 OCR 定位和点击的组合快捷路径，减少多步 GUI 操作的中间误差。 |
| `run_subagent` | 把自包含子任务交给 fresh context 的子 agent，返回文本摘要。 | 大范围探索或多步调查会污染主上下文；subagent 可隔离上下文、并行化思考，但禁止递归调用和部分高风险工具。 |
| `compact` | 请求手动压缩当前上下文；实际压缩分支由 runtime 处理。 | 长任务可能在自动阈值前就需要整理历史；把压缩作为显式能力，可以让模型在上下文噪声过大时主动减负。 |
| MCP 动态工具 | 由 `MCPManager` 从外部 MCP server 注入，名称和 schema 运行时决定。 | 外部系统能力不应硬编码进内置工具；MCP 让数据库、浏览器、公司内部系统等能力按 server 动态接入，同时复用同一套 registry 和 agent loop。 |

## 每个工具为什么存在：通俗解释

可以把 tools 模块理解成 agent 的“手、眼睛和外部接口”。模型本身只会生成文字，它不知道本地文件在哪里，也不能真的执行命令。工具存在的目的，就是把模型的意图变成受控的真实动作。

| 工具                    | 通俗解释                                                              |
| --------------------- | ----------------------------------------------------------------- |
| `list_tools`          | 像先问一句“我现在有哪些工具能用”。因为不同环境可能开了不同能力，模型不能靠猜。                          |
| `bash`                | 像给 agent 一只可以敲终端的手。没有它，agent 只能说“你可以运行测试”，但不能自己真的跑测试、构建或启动服务。     |
| `read_file`           | 像给 agent 一双能看源码的眼睛。模型不能凭空知道项目代码，所以必须能按文件读取内容。                     |
| `write_file`          | 像让 agent 能新建或重写文件。比如生成配置、小脚本、测试文件时，需要一次性写完整内容。                    |
| `replace_in_file`     | 像让 agent 拿着镊子改一小段代码。它要求精确匹配，适合把某一处旧文本换成新文本，避免整文件覆盖。               |
| `read_user_profile`   | 像让 agent 翻一眼“用户长期偏好笔记”。这样它能记住用户喜欢什么风格、有什么背景，而不是每次重新问。             |
| `update_user_profile` | 像把用户明确要求长期记住的偏好写进笔记本。它单独存在，是为了避免把临时任务细节误写成长期记忆。                   |
| `list_skills`         | 像查看“当前有哪些专家流程手册”。不同项目可能安装不同 skills，所以要先发现。                        |
| `read_skill`          | 像打开某一本具体流程手册。模型遇到调试、测试、写 skill 等场景时，可以按手册执行，而不是临场发挥。              |
| `apply_patch`         | 像用代码审查友好的补丁改文件。它告诉你加了什么、删了什么，比整文件重写更安全、更容易检查。                     |
| `glob`                | 像按文件名模式找东西。比如先找所有 `*.py`、所有测试文件、所有配置文件，解决“我不知道文件在哪”的问题。           |
| `grep`                | 像在整个项目里搜索一句话或一个函数名。它解决“我知道要找什么，但不知道在哪个文件”的问题。                     |
| `web_search`          | 像让 agent 出去搜索资料。遇到新库文档、报错信息、外部 API 变化时，不能只靠模型记忆。                  |
| `web_fetch`           | 像打开搜索结果中的某一页仔细阅读。搜索只给线索，fetch 才能读完整网页内容。                          |
| `open_app`            | 像让 agent 打开一个桌面软件。不是所有任务都在命令行里，有些需要浏览器、编辑器或 GUI 程序。               |
| `open_url`            | 像让 agent 在浏览器打开网页。适合登录、查看页面、做人工可见的验证。                             |
| `list_windows`        | 像让 agent 看一眼桌面上开了哪些窗口。做 GUI 操作前，必须知道目标窗口在哪里。                      |
| `focus_window`        | 像先把正确窗口点到最前面。否则后续输入文字或快捷键可能打到错误窗口。                                |
| `type_text`           | 像让 agent 在当前窗口里打字或粘贴。用于填写输入框、搜索框、编辑器内容等。                          |
| `press_keys`          | 像让 agent 按快捷键。GUI 里很多操作靠 Enter、Tab、Ctrl+S、Ctrl+L 完成。              |
| `scroll`              | 像让 agent 滚动页面。网页或长窗口看不到下方内容时，需要移动视野。                              |
| `click`               | 像让 agent 按坐标点鼠标。截图或 OCR 找到位置后，需要实际点击才能操作。                         |
| `screenshot`          | 像给 agent 拍一张屏幕照片。模型需要知道 GUI 当前长什么样，截图就是视觉输入。                      |
| `crop_screenshot`     | 像把截图裁成重点区域。全屏信息太杂，裁剪后更容易识别关键按钮或文字。                                |
| `ocr_screenshot`      | 像把截图里的文字读出来。模型不能直接操作像素，OCR 把屏幕文字转成可理解的文本和坐标。                      |
| `locate_text`         | 像在截图里找某个按钮或文字的位置。比如找到“确定”“登录”“提交”在哪里。                             |
| `click_text`          | 像告诉 agent“点那个写着登录的按钮”。它把找文字和点击合在一起，简化常见 GUI 操作。                   |
| `run_subagent`        | 像临时派一个助手去查资料或探索代码。主 agent 不想把上下文塞满时，可以让子 agent 做独立调查，再汇报结论。       |
| `compact`             | 像让 agent 整理聊天记录和工具输出。长任务里历史太多会干扰推理，压缩可以保留重点、丢掉噪声。                 |
| MCP 动态工具              | 像给 agent 外接插件。项目不需要把所有能力都写死，外部 MCP server 可以临时提供数据库、浏览器、公司系统等新工具。 |

这套设计的核心思想是：模型负责“想下一步做什么”，工具负责“把这一步安全地做出来”。每个工具单独存在，不是为了堆功能，而是为了把不同风险、不同输入输出、不同安全边界的动作拆开管理。

## 为什么推荐 `apply_patch`

`write_file` 是整文件写入，适合新建文件；`apply_patch` 是局部 diff，适合改已有代码。

对 coding agent 来说，patch 更安全：

- 修改范围清晰。
- 容易审计。
- 不容易误覆盖用户改动。
- 支持多文件小改动。

## `apply_patch` 和 `replace_in_file` 的区别

两者都会改文件，但粒度不同。

| 对比 | `replace_in_file` | `apply_patch` |
| --- | --- | --- |
| 修改方式 | 精确 old text -> new text | diff patch |
| 修改粒度 | 小、直接 | 中大型、结构化 |
| 适合文件数 | 通常单文件 | 单文件或多文件 |
| 能否新增文件 | 否 | 是 |
| 能否删除文件 | 否 | 是 |
| 能否移动或重命名文件 | 否 | 是 |
| 对上下文表达 | 弱 | 强 |
| 可 review 性 | 一般 | 更好 |
| 典型场景 | 改一行文案、变量、小段逻辑 | 改函数、加测试、写文档、新增模块 |

`replace_in_file` 适合“我已经确定某个文件里有一段完整旧文本，现在只想换成另一段”。它像拿镊子换一小块代码。

例子：

```python
# old
return settings.workdir / "history"

# new
return settings.state_dir / "history"
```

这种一行或一小段精确替换，用 `replace_in_file` 很合适。

`apply_patch` 适合更结构化的编辑，例如：

- 新增文件。
- 删除文件。
- 多处修改。
- 插入一段内容。
- 删除一段内容。
- 调整函数结构。
- 改多个文件并补测试。

patch 示例：

```diff
*** Begin Patch
*** Update File: src/mybot/runtime/agent_context.py
@@
 def _history_path_for_session(settings: Settings, session: Session) -> Path:
-    return (settings.workdir / "history" / f"{safe_session_filename(session.key)}.md").resolve()
+    return (settings.state_dir / "history" / f"{safe_session_filename(session.key)}.md").resolve()
*** End Patch
```

经验规则：

- 知道完整旧文本，只改很小一段：用 `replace_in_file`。
- 需要插入、删除、重排、多处修改、新增文件：用 `apply_patch`。
- 不确定要改哪里：先用 `glob` / `grep` / `read_file`。
- 改完要确认影响：看 `git diff`，再跑相关测试。

## `glob` 和 `grep` 的区别

两者都用于查找，但查找对象不同。

| 对比 | `glob` | `grep` |
| --- | --- | --- |
| 搜索对象 | 文件路径 / 文件名 | 文件内容 |
| 输入 | glob pattern | regex pattern |
| 返回 | 匹配文件列表 | 匹配文件和行号 |
| 是否读取文件内容 | 否 | 是 |
| 典型问题 | “有哪些 task.json？” | “哪里引用了 consolidate_session？” |

`glob` 用来按路径模式找文件，不看文件内容。

例子：

```text
找所有 Python 文件：
**/*.py

找 eval 任务文件：
eval/suites/**/task.json

找 docs 下所有 Markdown：
docs/**/*.md
```

适合场景：

- 不知道文件在哪，只知道文件名模式。
- 想找某类文件。
- 想快速了解项目结构。
- 找配置文件、测试文件、文档文件。

`grep` 用来按文件内容搜索，返回匹配位置和行号。

例子：

```text
找函数定义：
def _handle_slash_compact

找类定义：
class TokenTracker

找某个字段：
consolidated_prefix

找某个日志：
input_tokens \(estimate\)
```

适合场景：

- 找函数、类、变量、配置项。
- 找错误文案来自哪里。
- 找某个工具在哪注册。
- 找某个行为的实现路径。
- 分析调用链。

经验规则：

- 找文件名或路径：用 `glob`。
- 找代码内容或文本：用 `grep`。
- 找到候选文件后：用 `read_file` 看上下文。
- 确认修改方式后：小替换用 `replace_in_file`，结构化改动用 `apply_patch`。

典型工作流：

```text
glob "**/*.py"
grep "SubagentManager|run_subagent" src/mybot
read_file matching files
apply_patch or replace_in_file
run tests
git diff
```

## 工具结果为什么要截断

工具结果可能非常长，例如测试日志、大文件、网页正文。如果完整保留，会导致：

- input tokens 暴涨。
- 后续每轮都携带大量噪声。
- 更容易触发 context limit。

所以 runtime 会用 `tool_result_max_chars` 截断工具结果，后续 micro compaction 还会压缩旧工具结果。

## 面试讲法

> tools 模块让模型从“只能说”变成“能行动”。模型看到的是 `schemas.py` 里的工具声明，真正执行由 `registry.py` 映射到本地 handler。handler factory 会自动注入 workdir、state_dir 和 web 配置。所有路径工具都在 workdir 内做解析和越界校验；工具结果会回填给模型形成多轮闭环。这样新增工具不需要改 agent loop，MCP 工具也能动态合并进同一套 registry。

## 常见追问

### 为什么不让模型直接执行任意 shell？

shell 风险高，必须绑定 cwd、做风险判断和审批策略。文件读写优先用专用工具，因为专用工具更容易做路径校验。

### MCP 工具和内置工具有什么区别？

内置工具是本项目实现的通用能力；MCP 工具来自外部 server。进入 registry 后，对模型和 agent loop 来说调用方式一致。

### 如果工具调用失败怎么办？

失败信息作为 tool_result 回填给模型，模型下一轮可以换策略，而不是 runtime 直接崩溃。
