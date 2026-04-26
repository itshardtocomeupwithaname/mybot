# mybot

本地运行的 **编程与自动化智能体**：基于 Anthropic Messages API，在可配置工作区内使用 **工具调用**、**三层上下文压缩**，并配有 **Typer + Rich** 终端界面（欢迎面板、流式着色输出、Markdown 面板）。

---

## 特性概览


| 模块        | 说明                                                                                                               |
| --------- | ---------------------------------------------------------------------------------------------------------------- |
| **Agent** | `messages.stream` 流式生成；`stop_reason == tool_use` 时执行工具并续写，直至普通文本结束。                                              |
| **工具**    | 在 `workdir` 沙箱内：`bash`、`glob`、`grep`、`read_file`、`write_file`、`replace_in_file`、`apply_patch`；联网：`web_search`（Tavily / ddgs）、`web_fetch`；以及 `compact` 手动压缩。 |
| **压缩**    | **micro**：较早 `tool_result` 占位；**auto**：`input_tokens` 超阈值时摘要老历史并追加到 `workdir/history/*.md`；**manual**：模型调用 `compact`。         |
| **CLI**   | Typer（`-h` / `--help`、`--config`）；Rich（横幅、`You ›` / `Assistant ›` 风格、非流式 Markdown 面板）。                           |
| **配置**    | 默认 `~/.mybot/config.json`，缺失键自动补全；系统提示含主机本地时间与工作区说明（英文）。                                                         |
| **Skills** | 工作区 `workdir/skills/<name>/SKILL.md` 与包内置 `bundled_skills`；系统提示中以 XML 列出，模型用 **`read_file`** 读取全文。 |
| **Steering** | 启动时会向 `workdir` 同步 `SOUL.md`、`AGENTS.md`、`TOOLS.md`、`USER.md` 模板；系统提示会读取这些文件作为长期行为约束。 |


---

## 环境要求

- **Miniconda** 或 **Anaconda**（用于创建与切换 Python 环境）
- Python **≥ 3.10**（示例命令使用 **3.11**）
- 有效的 **Anthropic API**（或兼容 `**anthropic_base_url`** 的代理/自建兼容端）与 `**model_id**`

---

## 安装

1. **创建并激活 Conda 环境**（将 `mybot` 换成你喜欢的环境名；`python=3.11` 可改为 `3.10`、`3.12` 等已安装的小版本）：

```bash
conda create -n mybot python=3.11 -y
conda activate mybot
```

1. **在项目根目录安装本包**（已克隆或解压后的 `mybot` 目录）：

```bash
cd mybot
python -m pip install -U pip
pip install -e .
```

说明：依赖来自 `pyproject.toml`，在已激活的 Conda 环境中用 **pip** 安装即可。若不再需要该环境，可执行 `conda remove -n mybot --all`。

---

## 配置


| 项目       | 说明                                                                                                                             |
| -------- | ------------------------------------------------------------------------------------------------------------------------------ |
| **配置文件** | 默认 `**~/.mybot/config.json`**（Windows：`%USERPROFILE%\.mybot\config.json`）。首次运行会创建目录与模板。也可用 `**mybot -c path/to/config.json**`。 |
| **沙箱目录** | 默认 `**~/.mybot/workspace`**；`workdir` 留空即用默认，亦可填绝对路径或 `~/...`。                                                                 |
| **必填**   | `model_id`、`anthropic_api_key`                                                                                                 |
| **常用可选** | `base_url`、`token_threshold`、`summarize_tail_messages`、`consolidate_min_tail_messages`、`consolidate_max_rounds`、`consolidated_prefix_max_chars`、`stream_output`、`web_search_provider`、`tavily_api_key`、`web_search_timeout`、`log_level`、`log_file` 等                               |


完整示例见仓库根目录 `**[config.example.json](config.example.json)`**。  
**勿**将含真实密钥的 `config.json` 提交到版本库。

### Web Search（可选）

- `web_search_provider` 支持 `auto`、`tavily`、`ddgs`。默认 `auto`：配置 `tavily_api_key` 时优先使用 Tavily，未配置时使用 ddgs fallback。
- `tavily_api_key` 用于 Tavily Search API；留空不会影响本地使用，只是搜索稳定性取决于 ddgs 与当前网络环境。
- `web_search_timeout` 控制单次搜索请求超时秒数，默认 `10`。

### 首次使用

- 首次运行 **`mybot`** 时，若 `model_id` / `anthropic_api_key` 仍为空，且当前为**交互式终端**，会提示在终端内录入（含可选的 **`anthropic_base_url`**）并写入配置文件；完成后直接进入 REPL。
- 也可先执行 **`mybot init`**（或 **`mybot init -c path/to/config.json`**）完成同样配置；若已有 API key，可选择不更新密钥；向导中会询问兼容端/代理的 **API 基址**，留空表示官方 endpoint。
- 在**非交互**环境（如管道、部分 CI）下未配置密钥时，进程会以**退出码 2** 退出，并打印配置文件路径；请先在本地执行 `mybot init`、或事先写好 `config.json`。

### Skills（可选）

- 在 **`workdir/skills/<技能名>/SKILL.md`** 下添加 Markdown 说明；启动 REPL 时会把包内的 **`bundled_skills`** 中**尚不存在于工作区同名目录**的技能**复制**到 `workdir/skills/`（不覆盖已有目录）。
- 系统提示末尾会出现 **`# Skills`** 段与 **XML** 索引（`name`、`description`、`location`、`available`）。**`location`** 始终为 `skills/<name>/SKILL.md`，请用 **`read_file`** 加载。
- 可选 frontmatter 行：`**description:**` 一行摘要；`**requires_bins:**` 为空格或逗号分隔的可执行名（如 `git`）；本机 `PATH` 中缺任一命令时，该技能在索引里为 **`available="false"`**（提示词中会说明可用 apt/brew 等安装依赖）。

### MCP（可选）

- MCP 连接超时默认是 `30` 秒。
- 如果你用的是 `npx -y ...` 这类 stdio MCP，首次启动可能要先下载 npm 包，冷启动通常明显慢于后续缓存命中；把默认超时从旧的 `15` 秒提高到 `30` 秒，就是为了解决这类“第一次失败、第二次成功”的情况。

### Steering 文件（可选但推荐）

- 启动时会把包内模板同步到 `workdir` 根目录：`SOUL.md`、`AGENTS.md`、`TOOLS.md`、`USER.md`；只在文件缺失时复制，**不会覆盖**你已修改的版本。
- `system_prompt()` 每轮都会读取这些 steering 文件，并把内容拼进系统提示，用于定义 agent 的长期行为边界、工具约束和用户长期偏好。
- 一般用途可这样理解：`SOUL.md` 管整体角色，`AGENTS.md` 管 agent 工作方式，`TOOLS.md` 管工具使用规则，`USER.md` 管跨会话保留的用户画像。
- 仓库根目录的 `AGENT.md` 是给开发者或代码代理快速了解本项目用的摘要文档，不参与运行时 steering 注入；运行时读取的是 `workdir/AGENTS.md`。

### 日志行为简述

- **控制台**：固定 **WARNING 及以上**（与 `log_level` 解耦，避免刷屏）。
- **日志文件**（若启用）：**DEBUG 及以上** 落盘，便于排查。
- `log_file` 为 `**null`**：仅控制台；为 `**""**`：默认 `**workdir/log/YYYY-MM-DD.log**`（按进程启动日期）。

---

## 使用

```bash
mybot              # 进入交互 REPL（默认）
mybot init         # 交互式填写 model_id / API key / base_url（可选）
mybot -h           # 帮助（同 --help）
mybot -c ./cfg.json
python -m mybot.cli
```

REPL 中：`**You ›**` 输入消息；`**q` / `exit` / `bye**` 或 **Ctrl+C** 退出。  
`**stream_output: true`**（默认）时模型文本**边生成边输出**；为 `**false`** 时在回合结束后以 Rich 面板一次性展示。

---

## 工具一览


| 工具           | 作用                       |
| ------------ | ------------------------ |
| `bash`       | 在 `workdir` 下执行 shell 命令 |
| `glob`       | 按路径模式搜索文件               |
| `grep`       | 按正则搜索文件内容               |
| `read_file`  | 按窗口读文件，可带行号            |
| `write_file` | 写入或覆盖文件                  |
| `replace_in_file` | 严格精确字符串替换             |
| `apply_patch` | 用补丁形式新增、删除或局部更新文件       |
| `web_search` | Tavily 搜索（配置 API key 时）或 ddgs fallback  |
| `web_fetch`  | 用 httpx + BeautifulSoup 抓取 URL 正文文本      |
| `compact`    | 请求宿主对历史做与 auto 相同流水线摘要   |

---

## Agent Eval

- 仓库提供了一个最小任务评测集：`eval/tasks.json`
- 评测入口：`python -m mybot.eval_runner`
- 默认会在仓库根目录作为 `workdir` 运行，并输出结果到：`eval/results/latest.json` 和 `eval/results/latest.md`

示例：

```bash
python -m mybot.eval_runner
python -m mybot.eval_runner --task-id project_task_board
python -m mybot.eval_runner --workdir .
```

当前评测集只关注更真实的 **project-build** 能力：

- 给 agent 一个独立小项目目录和 `SPEC.md`
- 让它自己读规格、创建代码、完成实现
- 再由 eval runner 自动执行命令验证“能运行、不报错、输出符合预期”

当前内置两个更高复杂度的 benchmark：

- `project_task_board`：从零完成一个多文件任务看板 Web App，必须包含后端、模板、静态资源、持久化层
- `project_inventory_fixup`：接手一个已有多模块库存服务，修复 bug 并补完缺失接口，再通过 smoke 测试
- `project_issue_tracker_fullstack`：从零完成一个更复杂的多文件 Issue Tracker，全量覆盖 create/search/filter/update/close/reopen/delete 业务链路

每个项目任务会记录：

- 最终答案
- 工具调用轨迹
- request 数、token、耗时
- 自动判分结果


路径类工具限制在 `**workdir**` 内解析，禁止用 `..` 越界。

---

## 上下文压缩（三层）

1. **Micro** — 每次请求模型前：较早的 `**tool_result`** 可被替换为短占位符；保留最近 `**keep_recent**` 条等（见 `min_replace_len`）。
2. **Auto** — 当官方 `**messages.count_tokens`** 大于 `**token_threshold**`：会话全文仍保留在 session 存储中；先以 **`summarize_tail_messages`** 为「保留原文 tail」条数 **k** 做一轮整合；若仍超阈则对 **k** 做减半（不低于 **`consolidate_min_tail_messages`**），重复直至低于阈值或达到 **`consolidate_max_rounds`**。摘要追加到 `**workdir/history/<session>.md**`，前移 `**last_consolidated**`，前缀受 `**consolidated_prefix_max_chars**` / **`summarize_max_chars**` 约束。
3. **Manual** — 模型调用 `**compact`** 工具时，宿主执行与 auto **相同的 HISTORY 整合逻辑**。

`token_threshold` 与 `**messages.stream` / `count_tokens`** 使用一致的 `model`、`system`、`messages`、`tools`，语义为**真实 input token**，非字符估算。

---

## 项目结构

```text
mybot/
├── AGENT.md             # 仓库协作文档，帮助开发者/agent 快速理解项目
├── config.example.json
├── docs/
│   └── DEVELOPMENT_NOTES.md
├── pyproject.toml
└── src/mybot/
    ├── agent.py           # 主循环：stream、工具、压缩触发
    ├── bundled_skills/    # 内置技能（首次启动可复制到 workdir/skills）
    ├── cli.py             # Typer + Rich 入口
    ├── config.py          # 配置、system_prompt
    ├── logging_setup.py
    ├── llm/client.py      # Anthropic 客户端
    ├── compaction/        # estimate, micro, auto
    ├── skills_loader.py   # 技能发现、XML 摘要、同步到工作区
    ├── steering_sync.py   # steering 模板同步与读取
    ├── templates/         # SOUL/AGENTS/TOOLS/USER 模板
    └── tools/             # shell, filesystem, web, definitions
```

---

## 单轮请求流程（示意）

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



---

## 其他说明

- **联网能力**：`web_search_provider: "auto"` 时，配置 `tavily_api_key` 会优先使用 Tavily；未配置时回退到 `ddgs`。`web_fetch` 依赖目标站点可达性；部分网络环境下搜索/抓取可能失败或超时，属环境与引擎限制。
- **系统时间**：`system_prompt` 内注入主机本地时间；CLI **每轮用户输入**前重建 system，避免长会话时间陈旧（见 `**docs/DEVELOPMENT_NOTES.md`**）。
- **UTF-8**：推荐终端使用 UTF-8（如 Windows Terminal + 代码页 65001），以正确显示欢迎横幅与 Rich 符号。

---

## 开发者说明

- 先看仓库根目录 `AGENT.md`，再结合 `README.md` 和 `docs/DEVELOPMENT_NOTES.md` 理解实现和历史决策。
- 若改动提示词、技能或长期记忆相关逻辑，优先检查 `src/mybot/config.py`、`src/mybot/skills_loader.py`、`src/mybot/steering_sync.py` 与 `src/mybot/templates/`。
- 若改动文件系统工具，确保继续满足 `workdir` 沙箱约束，不允许通过 `..` 越界。
- 代码修改优先遵循 `glob` / `grep` -> `read_file` -> `replace_in_file` 的链路，避免在未读上下文时直接替换文本。
- 当前仓库没有完整 CI；提交较大改动前，至少本地执行一次 `mybot -h`、`mybot init -h` 或对应的入口命令做基本 smoke test。

---

## 许可

仓库若对外分发，请自行添加 `**LICENSE`** 文件并声明版权与条款。
