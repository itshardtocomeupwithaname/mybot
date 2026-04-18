你最该补的 2 周强化计划
第 1 周：把项目变“可信”

1. 补最小测试体系

- 目标：pytest + 10 到 15 个核心测试
- 优先模块：
  - session.py
  - skills_loader.py
  - steering_sync.py
  - tools/paths.py
  - tools/definitions.py
  - agent.build_api_messages

1. 补基础 CI

- GitHub Actions 跑：
  - 安装
  - 单测
  - 可选 lint

1. 补 README 的“架构与设计”部分

- 系统架构图
- Agent loop 流程图
- 工具层说明
- 上下文压缩策略
- 已知限制
第 2 周：把项目变“像 Agent 项目”

1. 做一套轻量 eval

- 准备 10 个任务样例
- 统计：
  - 成功/失败
  - 是否调用了正确工具
  - 是否完成最终目标

1. 做一个真实 demo case

- 例如：
  - 给定一个小仓库，让它定位 bug
  - 改一个文件
  - 跑一个命令验证
- 最好有录屏或 demo 文档

1. 补可观测性

- 每轮记录：
  - 请求次数
  - token
  - 工具调用次数
  - 耗时
  - stop_reason
- 最好能在 README 展示一张示意图或日志样例
最值得优先新增的功能
按求职加分排序，我建议是：

1. 测试
2. Eval
3. 非交互模式 mybot ask "..."
4. Git 能力
5. /doctor 健康检查
6. 更完整的 trace / telemetry