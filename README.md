# mybot

精简版**编程智能体**，带**三层上下文压缩**，从 `s06_context_compact.py` 教学模式中抽取并模块化（配套仓库 `learn-claude-code`）。

## 功能

- **智能体循环**：Anthropic Messages API + 工具调用，直到模型不再请求工具。
- **工具**（在 `config.json` 的 `workdir` 下沙箱执行）：`bash`、`read_file`、`write_file`、`edit_file`、`compact`。
- **第 1 层 — micro**：每次调用 LLM 前，将较早的 `tool_result` 字符串替换为简短占位符（保留最近 `keep_recent` 条结果）。
- **第 2 层 — auto**：若 `input_tokens` 超过 `token_threshold`，将完整历史写入 `.transcripts/*.jsonl`；对**较早**消息做结构化摘要（摘要输入为老段序列化的**后缀**截断至 `summarize_max_chars`），**列表末尾 `summarize_tail_messages` 条 message**保持原文接在后面（必要时微调分割点使尾部以 `user` 开头）；再交给后续 `messages.create`。
- **第 3 层 — manual**：模型可调用 `compact` 工具；宿主随后走与第 2 层相同的摘要流程。
- **UTF-8**：文件系统工具与 transcript JSONL 使用 UTF-8；摘要请求体使用 `ensure_ascii=False`，中文（及其他非 ASCII）在日志中可读。

## 环境要求

- Python **3.10+**
- Anthropic API Key（写入 `config.json` 的 `anthropic_api_key`）及有效的 `model_id`。

## 安装

```bash
cd mybot
python -m venv .venv
.venv\Scripts\activate   # Windows
pip install .
```

## 配置

默认配置文件路径为 **`~/.mybot/config.json`**（Windows 下为用户目录下的 `.mybot\config.json`）。若不存在，**首次启动会自动创建**目录与模板。

默认 **agent 沙箱目录**为 **`~/.mybot/workspace`**（对应 `config.json` 里 `workdir` 留空；亦可改为任意绝对路径或 `~/...`）。

编辑并至少填写：

- `model_id`：模型 ID
- `anthropic_api_key`：API Key

可选字段与默认值见仓库内 `config.example.json`。日志默认级别为 **INFO**；`log_file` 留空时写入 **`workdir/log/YYYY-MM-DD.log`**（按启动当天日期；跨天需重启进程才会换新文件）。`log_file` 填 **`null`** 则仅控制台。请勿将含真实密钥的 `config.json` 提交到 Git。

## 运行

```bash
mybot
```

或

```bash
python -m mybot
```

REPL：在 `mybot >>` 处输入消息。输入 `q`、`exit`、空行或按 Ctrl+C 退出。

## 项目结构

```text
src/mybot/
  config.py          # 读取 config.json
  logging_setup.py   # 控制台 + 可选文件日志
  llm/client.py      # Anthropic 客户端
  compaction/        # count_input_tokens, micro_compact, auto_compact
  tools/             # 路径、shell、文件系统、工具定义
  agent.py           # 主循环
  cli.py             # REPL 入口（控制台命令 `mybot`）
```

## 架构（单轮）

```mermaid
flowchart TD
  start[轮次开始] --> micro[micro_compact]
  micro --> est{count_tokens 大于阈值}
  est -->|是| auto[auto_compact]
  est -->|否| llm[LLM messages.create]
  auto --> llm
  llm --> stop{stop_reason 为 tool_use}
  stop -->|否| endNode[返回 REPL]
  stop -->|是| tools[执行工具 / compact 标志]
  tools --> append[追加带 tool_result 块的 user 消息]
  append --> manual{调用了 compact}
  manual -->|是| auto2[auto_compact]
  manual -->|否| start
  auto2 --> start
```



## 说明

- **`token_threshold`** 对标 **`messages.count_tokens` 的 `input_tokens`**（与下一轮 `messages.create` 使用相同的 `model` / `system` / `messages` / `tools`）。每轮循环会多一次计数 API 调用。请按任务与模型上下文在 `config.json` 中调整。
- 原始 s06 曾用字符粗估；默认 **5000** 现为真实 token 含义，若以前偏「晚触发」可酌情调大。
- **tool_result** 块由本宿主生成：在助手 `tool_use` 之后，结果以 `user` 消息附加，其 `content` 为含 `type: tool_result` 的字典列表。

## 许可

与您所参照的教程仓库精神一致；若对外分发本项目，请自行添加 `LICENSE`。