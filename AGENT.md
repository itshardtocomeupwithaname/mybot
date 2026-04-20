# AGENT.md

## 项目简介

MyBot 是一个本地运行的 Python CLI 智能体，基于 Anthropic Messages API，提供 Rich 驱动的交互式 REPL、工具调用、上下文压缩和会话管理。

## 快速启动

```bash
conda create -n mybot python=3.11 -y
conda activate mybot
pip install -e .

mybot
mybot init
python -m mybot.cli
```

- 默认配置文件：`~/.mybot/config.json`
- 默认工作区：`~/.mybot/workspace`
- 当前仓库无完善的测试、lint、CI 流程

## 核心流程

用户输入后，`src/mybot/cli.py` 会调用 `src/mybot/agent.py:agent_loop()`：

1. 执行 micro compaction，压缩较早的 `tool_result`
2. 检查 token；超阈值时执行 auto compaction，并写入 `workdir/history/`
3. 通过 `client.messages.stream()` 流式生成回复
4. 若模型请求工具，则执行工具并继续下一轮 loop

## 关键模块

- `src/mybot/cli.py`：Typer + Rich REPL 入口
- `src/mybot/agent.py`：主 agent loop、工具调度、压缩触发
- `src/mybot/config.py`：配置加载与 `system_prompt()` 构建
- `src/mybot/session.py`：会话 JSONL 持久化
- `src/mybot/subagent.py`：子任务 agent 管理
- `src/mybot/compaction/`：token 估算、micro/auto/manual compaction
- `src/mybot/tools/`：shell、filesystem、web、tool schema
- `src/mybot/skills_loader.py`：skills 发现、同步、注入 system prompt

## 重要约束

- 所有文件系统工具都限制在 `workdir` 内，禁止 `..` 越界
- 会话和后台进程注册表使用原子写入
- 后台 shell 在 Windows 使用 `DETACHED_PROCESS`，在 POSIX 使用 `start_new_session`
- 代码注释中英混合，修改时保持现有风格即可

## 目录约定

- 源码：`src/mybot/`
- 模板：`src/mybot/templates/`
- 内置技能：`src/mybot/bundled_skills/`
- 运行期数据：`workdir/sessions/`、`workdir/history/`、`workdir/skills/`

## 对 agent 的建议

- 优先做小而正确的修改，避免无必要重构
- 修改前先阅读相关模块，尤其是 `agent.py`、`config.py`、`tools/`、`compaction/`
- 代码变更优先走 `glob` / `grep` -> `read_file` -> `replace_in_file`，减少误改
- 若涉及提示词、技能或工作区行为，额外检查 `skills_loader.py`、`steering_sync.py` 与 `src/mybot/templates/`
- 若涉及路径或文件操作，确认没有破坏 `safe_path()` 的沙箱约束
