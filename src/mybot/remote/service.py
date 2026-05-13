from __future__ import annotations

from dataclasses import replace
import logging
from pathlib import Path

from mybot.app.config import ensure_config_file, load_settings, state_dir, user_skills_dir
from mybot.llm.client import create_llm_client
from mybot.app.logging_setup import setup_logging
from mybot.remote.mcp_manager import MCPManager
from mybot.runtime.message_dispatcher import MessageDispatcher
from mybot.runtime.message_router import MessageRouter
from mybot.sessions import SessionManager
from mybot.app.skills_loader import sync_bundled_into_user_skills
from mybot.app.steering_sync import sync_steering_templates
from mybot.tools.definitions import build_tool_registry
from mybot.transports.qq import QQTransport

log = logging.getLogger(__name__)


def _normalized_qq_config(settings) -> dict:
    server = settings.server if isinstance(settings.server, dict) else {}
    if not bool(server.get("enabled", False)):
        raise RuntimeError("远程服务未启用：请在 config.json 中将 server.enabled 设为 true")

    transport = str(server.get("transport") or "").strip().lower()
    if transport != "qq":
        raise RuntimeError(f"当前仅支持 qq transport，收到: {transport or '(empty)'}")

    transports = settings.transports if isinstance(settings.transports, dict) else {}
    raw = transports.get("qq")
    if not isinstance(raw, dict):
        raise RuntimeError("缺少 transports.qq 配置")
    if not bool(raw.get("enabled", False)):
        raise RuntimeError("qq transport 未启用：请将 transports.qq.enabled 设为 true")

    cfg = dict(raw)
    cfg["app_id"] = str(raw.get("app_id") or raw.get("appId") or "").strip()
    cfg["secret"] = str(raw.get("secret") or "").strip()
    cfg["sandbox"] = bool(raw.get("sandbox", True))

    missing = [
        name
        for name in ("app_id", "secret")
        if not cfg[name]
    ]
    if missing:
        joined = ", ".join(missing)
        raise RuntimeError(f"QQ 配置不完整，缺少: {joined}")

    allowed_users_raw = raw.get("allowed_users")
    if not isinstance(allowed_users_raw, list):
        raise RuntimeError("transports.qq.allowed_users 必须是数组")
    allowed_users = [str(item).strip() for item in allowed_users_raw if str(item).strip()]
    if not allowed_users:
        log.warning(
            "transports.qq.allowed_users is empty; starting in QQ openid discovery mode. "
            "Remote commands will be rejected until an allowed user is configured."
        )
    cfg["allowed_users"] = allowed_users
    cfg["allow_user_discovery"] = not allowed_users
    cfg["max_reply_images"] = max(1, int(server.get("max_reply_images", 5)))
    cfg["tool_event_mode"] = str(server.get("tool_event_mode") or "start_and_finish").strip()
    return cfg


def run_service(config_path: Path) -> None:
    ensure_config_file(config_path)
    settings = load_settings(config_path)
    settings = replace(settings, stream_output=False)
    settings.workdir.mkdir(parents=True, exist_ok=True)
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    sync_steering_templates(settings.workdir, state_dir())
    sync_bundled_into_user_skills(user_skills_dir())
    setup_logging(settings.log_level, log_file=settings.log_file)

    qq_cfg = _normalized_qq_config(settings)

    mcp_manager: MCPManager | None = None
    try:
        if settings.mcp_servers:
            mcp_manager = MCPManager(settings.mcp_servers, settings.workdir)
            mcp_manager.start()

        client = create_llm_client(settings)
        handlers, tools = build_tool_registry(settings, client, mcp_manager=mcp_manager)
        mcp_tools = mcp_manager.get_tools() if mcp_manager else []
        mcp_server_info = mcp_manager.get_server_info() if mcp_manager else []
        session_manager = SessionManager(settings.state_dir)

        router = MessageRouter(
            settings=settings,
            client=client,
            session_manager=session_manager,
            tool_handlers=handlers,
            tools=tools,
            config_path=config_path,
            mcp_manager=mcp_manager,
            mcp_tools=mcp_tools,
            mcp_server_info=mcp_server_info,
            allowed_users=set(qq_cfg["allowed_users"]),
            allow_user_discovery=bool(qq_cfg["allow_user_discovery"]),
            require_at=False,
            max_reply_images=int(qq_cfg["max_reply_images"]),
            tool_event_mode=str(qq_cfg["tool_event_mode"]),
        )
        dispatcher = MessageDispatcher(router)
        transport = QQTransport(qq_cfg)

        log.info(
            "starting remote service transport=%s allowed_users=%s workdir=%s",
            "qq",
            len(qq_cfg["allowed_users"]),
            settings.workdir,
        )
        transport.run(dispatcher.submit)
    finally:
        if mcp_manager is not None:
            mcp_manager.stop()
