from __future__ import annotations

from dataclasses import replace
import logging
from pathlib import Path

from mybot.config import ensure_config_file, load_settings
from mybot.llm.client import create_llm_client
from mybot.logging_setup import setup_logging
from mybot.mcp_manager import MCPManager
from mybot.message_dispatcher import MessageDispatcher
from mybot.message_router import MessageRouter
from mybot.session import SessionManager
from mybot.skills_loader import sync_bundled_into_workspace
from mybot.steering_sync import sync_steering_templates
from mybot.tools.definitions import build_tool_registry
from mybot.transports.dingtalk import DingtalkTransport

log = logging.getLogger(__name__)


def _normalized_dingtalk_config(settings) -> dict:
    server = settings.server if isinstance(settings.server, dict) else {}
    if not bool(server.get("enabled", False)):
        raise RuntimeError("远程服务未启用：请在 config.json 中将 server.enabled 设为 true")

    transport = str(server.get("transport") or "").strip().lower()
    if transport != "dingtalk":
        raise RuntimeError(f"当前仅支持 dingtalk transport，收到: {transport or '(empty)'}")

    transports = settings.transports if isinstance(settings.transports, dict) else {}
    raw = transports.get("dingtalk")
    if not isinstance(raw, dict):
        raise RuntimeError("缺少 transports.dingtalk 配置")
    if not bool(raw.get("enabled", False)):
        raise RuntimeError("dingtalk transport 未启用：请将 transports.dingtalk.enabled 设为 true")

    mode = str(raw.get("mode") or "stream").strip().lower()
    if mode != "stream":
        raise RuntimeError(f"当前仅支持 dingtalk stream 模式，收到: {mode or '(empty)'}")

    cfg = dict(raw)
    cfg["mode"] = mode
    cfg["client_id"] = str(raw.get("client_id") or "").strip()
    cfg["client_secret"] = str(raw.get("client_secret") or "").strip()
    cfg["robot_code"] = str(raw.get("robot_code") or "").strip()
    cfg["require_at"] = bool(raw.get("require_at", True))

    missing = [
        name
        for name in ("client_id", "client_secret", "robot_code")
        if not cfg[name]
    ]
    if missing:
        joined = ", ".join(missing)
        raise RuntimeError(f"DingTalk stream 配置不完整，缺少: {joined}")

    allowed_users_raw = raw.get("allowed_users")
    if not isinstance(allowed_users_raw, list):
        raise RuntimeError("transports.dingtalk.allowed_users 必须是数组")
    allowed_users = [str(item).strip() for item in allowed_users_raw if str(item).strip()]
    if not allowed_users:
        raise RuntimeError(
            "DingTalk transport requires at least one allowed user. Refusing to start remote control service."
        )
    cfg["allowed_users"] = allowed_users
    cfg["max_reply_images"] = max(1, int(server.get("max_reply_images", 5)))
    cfg["tool_event_mode"] = str(server.get("tool_event_mode") or "start_and_finish").strip()
    return cfg


def run_service(config_path: Path) -> None:
    ensure_config_file(config_path)
    settings = load_settings(config_path)
    settings = replace(settings, stream_output=False)
    settings.workdir.mkdir(parents=True, exist_ok=True)
    sync_steering_templates(settings.workdir)
    sync_bundled_into_workspace(settings.workdir)
    setup_logging(settings.log_level, log_file=settings.log_file)

    dingtalk_cfg = _normalized_dingtalk_config(settings)

    mcp_manager: MCPManager | None = None
    try:
        if settings.mcp_servers:
            mcp_manager = MCPManager(settings.mcp_servers, settings.workdir)
            mcp_manager.start()

        client = create_llm_client(settings)
        handlers, tools = build_tool_registry(settings, client, mcp_manager=mcp_manager)
        mcp_tools = mcp_manager.get_tools() if mcp_manager else []
        mcp_server_info = mcp_manager.get_server_info() if mcp_manager else []
        session_manager = SessionManager(settings.workdir)

        router = MessageRouter(
            settings=settings,
            client=client,
            session_manager=session_manager,
            tool_handlers=handlers,
            tools=tools,
            mcp_tools=mcp_tools,
            mcp_server_info=mcp_server_info,
            allowed_users=set(dingtalk_cfg["allowed_users"]),
            require_at=bool(dingtalk_cfg["require_at"]),
            max_reply_images=int(dingtalk_cfg["max_reply_images"]),
            tool_event_mode=str(dingtalk_cfg["tool_event_mode"]),
        )
        dispatcher = MessageDispatcher(router)
        transport = DingtalkTransport(dingtalk_cfg)

        log.info(
            "starting remote service transport=%s allowed_users=%s workdir=%s",
            "dingtalk",
            len(dingtalk_cfg["allowed_users"]),
            settings.workdir,
        )
        transport.run(dispatcher.submit)
    finally:
        if mcp_manager is not None:
            mcp_manager.stop()
