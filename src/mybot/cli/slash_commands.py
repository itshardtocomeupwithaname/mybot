from __future__ import annotations

from typing import Any

from mybot.app.config import Settings
from mybot.sessions import DEFAULT_SESSION_TITLE, Session, SessionManager


def format_slash_help(*, mode: str) -> str:
    lines = [
        "可用命令：",
        "/help       显示帮助",
        "/status     查看当前状态",
        "/new        开启新会话",
        "/init       初始化或刷新项目 AGENTS.md",
        "/model      管理模型档案",
        "/mcp        查看 MCP 状态",
    ]
    if mode == "cli":
        lines.extend(
            [
                "/plan       生成当前任务计划",
                "/build      切回 build 模式，并执行已生成计划",
                "/clear-plan 清空当前计划",
                "/workflow   显式启动澄清→方案→编码→测试→提测工作流",
                "/ok         确认当前 workflow 阶段",
                "/change     修改当前 workflow 阶段",
                "/replay     从指定 workflow 阶段重放",
                "/cancel     取消当前 workflow",
                "/session    管理历史会话",
                "/compact    压缩当前会话",
                "q/exit/bye  退出",
            ]
        )
    return "\n".join(lines)


def format_status(
    *,
    mode: str,
    settings: Settings,
    session: Session,
    session_key: str | None = None,
) -> str:
    server = settings.server if isinstance(settings.server, dict) else {}
    lines = [
        "mybot status",
        "",
        f"mode: {mode}",
        f"session: {session_key or session.key}",
        f"title: {session.title or DEFAULT_SESSION_TITLE}",
        f"messages: {len(session.messages)}",
        f"active_model: {settings.active_model}",
        f"api_type: {settings.api_type}",
        f"model: {settings.model_id}",
        f"workdir: {settings.workdir}",
    ]
    plan_status = session.metadata.get("plan_status") if isinstance(session.metadata, dict) else None
    current_mode = session.metadata.get("mode") if isinstance(session.metadata, dict) else None
    if current_mode:
        lines.append(f"agent_mode: {current_mode}")
    if plan_status:
        lines.append(f"plan_status: {plan_status}")
    workflow = session.metadata.get("workflow") if isinstance(session.metadata, dict) else None
    if isinstance(workflow, dict):
        lines.append(f"workflow_status: {workflow.get('status')}")
        lines.append(f"workflow_stage: {workflow.get('current_stage')}")
        skills = workflow.get("matched_skills")
        if isinstance(skills, list) and skills:
            lines.append(f"workflow_skills: {', '.join(str(skill) for skill in skills)}")
    if mode == "cli":
        lines.append(f"stream_output: {settings.stream_output}")
    else:
        lines.append(f"remote_safe_mode: {bool(server.get('remote_safe_mode', True))}")
    lines.append(f"tool_event_mode: {server.get('tool_event_mode', 'start_and_finish')}")
    return "\n".join(lines)


def format_mcp_status(
    *,
    mcp_server_info: list[dict[str, Any]] | None = None,
    mcp_tools: list[dict[str, Any]] | None = None,
    max_tools: int = 12,
) -> str:
    infos = mcp_server_info or []
    tools = mcp_tools or []
    if not infos and not tools:
        return "未配置 MCP 服务器。"

    online = [str(i.get("name") or "") for i in infos if i.get("status") == "online"]
    failed = [str(i.get("name") or "") for i in infos if i.get("status") == "failed"]
    other = [
        f"{i.get('name')}:{i.get('status')}"
        for i in infos
        if i.get("status") not in {"online", "failed"}
    ]

    lines = ["MCP 状态", ""]
    if infos:
        lines.append(f"servers: {len(infos)}")
        lines.append(f"online: {', '.join(online) if online else '(none)'}")
        if failed:
            lines.append(f"failed: {', '.join(failed)}")
        if other:
            lines.append(f"other: {', '.join(other)}")
        lines.append("")

    lines.append(f"tools: {len(tools)}")
    for tool in tools[:max_tools]:
        name = str(tool.get("name") or "<unnamed>")
        lines.append(f"- {name}")
    if len(tools) > max_tools:
        lines.append(f"... 还有 {len(tools) - max_tools} 个")
    return "\n".join(lines)


def reset_remote_session(manager: SessionManager, key: str) -> Session:
    manager.delete(key)
    session = manager.get_or_create(key)
    manager.save(session)
    return session
