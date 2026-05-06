"""MCP 服务器连接管理器：支持 stdio 和 Streamable HTTP 传输。

生命周期与 REPL 一致：start() 启动后台线程连接所有配置的服务器，
stop() 断开连接。工具通过 Anthropic 格式的 schema 注册，调用经由
后台 event loop 异步执行。
"""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)

_MCP_TOOL_PREFIX = "mcp__"
_MCP_CONNECT_TIMEOUT_SECONDS = 30.0


@dataclass
class MCPServerConfig:
    """单个 MCP 服务器的连接配置。"""

    command: str | None = None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] | None = None
    url: str | None = None
    transport: str = "stdio"


def _parse_mcp_servers(raw: dict) -> dict[str, MCPServerConfig]:
    """将 config.json 中的 mcp_servers 字典解析为 MCPServerConfig 映射。"""
    result: dict[str, MCPServerConfig] = {}
    for name, cfg in raw.items():
        if not isinstance(cfg, dict):
            log.warning("mcp_servers.%s: 跳过，值不是字典", name)
            continue
        transport = str(cfg.get("transport", "stdio")).strip().lower()
        url = cfg.get("url") or None
        if url:
            url = str(url).strip()
        command = cfg.get("command") or None
        if command:
            command = str(command).strip()
        args = cfg.get("args", [])
        if isinstance(args, list):
            args = [str(a) for a in args]
        else:
            args = []
        env = cfg.get("env") or None
        if env and isinstance(env, dict):
            env = {str(k): str(v) for k, v in env.items()}
        result[name] = MCPServerConfig(
            command=command,
            args=args,
            env=env,
            url=url,
            transport=transport,
        )
    return result


class MCPManager:
    """管理所有 MCP 服务器连接。

    在后台线程中运行 asyncio event loop，通过 stdio 或 HTTP 连接 MCP 服务器，
    发现并暴露其工具供 MyBot agent 调用。
    """

    def __init__(self, servers_config: dict, workdir: Path) -> None:
        self._raw_config = servers_config
        self._workdir = workdir
        self._configs = _parse_mcp_servers(servers_config)

        # server_name → _ConnectionHolder
        self._connections: dict[str, _ConnectionHolder] = {}
        self._tools: list[dict[str, Any]] = []
        self._tool_to_server: dict[str, str] = {}
        self._server_original_names: dict[str, str] = {}
        self._server_status: dict[str, str] = {}

        # 后台线程和 event loop
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()

    def start(self) -> list[str]:
        """启动后台线程，连接所有 MCP 服务器。返回成功连接的 server 名列表。"""
        if not self._configs:
            return []
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()
        self._ready.wait(timeout=30)
        connected = [
            name
            for name, status in self._server_status.items()
            if status == "online"
        ]
        return connected

    def stop(self) -> None:
        """断开所有 MCP 连接，停止后台线程。"""
        if self._loop is None:
            return
        future = asyncio.run_coroutine_threadsafe(self._disconnect_all(), self._loop)
        try:
            future.result(timeout=10)
        except Exception:
            log.warning("MCP 断开连接时出错", exc_info=True)
        self._loop.call_soon_threadsafe(self._loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._loop = None
        self._thread = None

    def get_tools(self) -> list[dict[str, Any]]:
        """返回所有 MCP 工具的 Anthropic 格式 schema 列表。"""
        return list(self._tools)

    def get_handlers(self) -> dict[str, Callable[..., str]]:
        """返回工具名 → 同步调用 handler 的映射。"""
        handlers: dict[str, Callable[..., str]] = {}
        for tool_schema in self._tools:
            full_name = tool_schema["name"]

            def _make_handler(fn: str) -> Callable[..., str]:
                def handler(**kwargs: Any) -> str:
                    return self.call_tool(fn, kwargs)

                handler.__name__ = fn
                return handler

            handlers[full_name] = _make_handler(full_name)
        return handlers

    def call_tool(self, full_name: str, arguments: dict) -> str:
        """同步调用 MCP 工具。通过 run_coroutine_threadsafe 提交到后台 loop。"""
        server_name = self._tool_to_server.get(full_name)
        if server_name is None:
            return f"Error: unknown MCP tool '{full_name}'"
        holder = self._connections.get(server_name)
        if holder is None or holder.session is None:
            return f"Error: MCP server '{server_name}' is not connected"
        original_name = self._server_original_names.get(full_name, full_name)
        if self._loop is None:
            return "Error: MCP event loop not running"

        async def _call() -> str:
            try:
                result = await holder.session.call_tool(original_name, arguments)
                texts: list[str] = []
                for content in result.content:
                    if hasattr(content, "text"):
                        texts.append(content.text)
                    else:
                        texts.append(str(content))
                output = "\n".join(texts) if texts else "(no output)"
                if result.isError:
                    output = f"Error: {output}"
                return output
            except Exception as exc:
                return f"Error calling MCP tool '{full_name}': {exc}"

        future = asyncio.run_coroutine_threadsafe(_call(), self._loop)
        try:
            return future.result(timeout=120)
        except asyncio.TimeoutError:
            return f"Error: MCP tool '{full_name}' timed out"
        except Exception as exc:
            return f"Error: MCP tool '{full_name}' failed: {exc}"

    def get_server_info(self) -> list[dict[str, Any]]:
        """返回每个 server 的连接状态和工具列表。"""
        infos: list[dict[str, Any]] = []
        for name, cfg in self._configs.items():
            status = self._server_status.get(name, "disconnected")
            server_tools = [
                t for t in self._tools if self._tool_to_server.get(t["name"]) == name
            ]
            tool_names = [t["name"] for t in server_tools]
            infos.append(
                {
                    "name": name,
                    "transport": cfg.transport,
                    "status": status,
                    "tools": tool_names,
                }
            )
        return infos

    # ── 内部方法 ──────────────────────────────────────────────

    def _run_loop(self) -> None:
        """后台线程入口：创建 event loop 并连接所有服务器。"""
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._connect_all())
        self._ready.set()
        try:
            self._loop.run_forever()
        except Exception:
            pass

    async def _connect_all(self) -> None:
        """并行连接所有配置的 MCP 服务器，每个服务器独立超时。"""
        tasks = []
        for name, cfg in self._configs.items():
            tasks.append(self._connect_one(name, cfg))
        await asyncio.gather(*tasks)

    async def _connect_one(self, name: str, cfg: MCPServerConfig) -> None:
        """连接单个 MCP 服务器，带独立超时控制。

        使用 asyncio.wait 而非 asyncio.wait_for / anyio.move_on_after，
        因为后两者超时时会取消任务/取消 cancel scope，与 mcp 内部的
        anyio TaskGroup cancel scope 冲突，导致 RuntimeError。
        asyncio.wait 不会取消未完成的任务，只是停止等待，
        避免注入 CancelledError，从而不干扰 anyio 的 cancel scope 栈。
        """
        coro = (
            self._connect_http(name, cfg)
            if cfg.transport == "http" and cfg.url
            else self._connect_stdio(name, cfg)
        )
        task = asyncio.create_task(coro)
        done, pending = await asyncio.wait([task], timeout=_MCP_CONNECT_TIMEOUT_SECONDS)

        if pending:
            log.warning("MCP server '%s' 连接超时 (%ss)", name, _MCP_CONNECT_TIMEOUT_SECONDS)
            self._server_status[name] = "timeout"
            task.add_done_callback(
                lambda t: t.exception() if not t.cancelled() else None
            )
            return

        exc = task.exception()
        if exc is not None:
            if isinstance(exc, (SystemExit, KeyboardInterrupt)):
                raise exc
            log.warning("MCP server '%s' 连接失败: %s", name, exc)
            self._server_status[name] = "failed"

    async def _connect_stdio(self, name: str, cfg: MCPServerConfig) -> None:
        """通过 stdio 传输连接 MCP 服务器。"""
        from mcp.client.stdio import stdio_client, StdioServerParameters
        from mcp import ClientSession

        if not cfg.command:
            raise ValueError(f"MCP server '{name}' missing 'command' for stdio transport")

        resolved = shutil.which(cfg.command)
        if not resolved:
            raise FileNotFoundError(
                f"MCP server '{name}': command '{cfg.command}' not found in PATH"
            )

        env = {**os.environ, **(cfg.env or {})}
        server_params = StdioServerParameters(
            command=resolved,
            args=cfg.args,
            env=env,
            cwd=str(self._workdir),
        )

        # 进入上下文管理器并保持活跃
        cm = stdio_client(server_params)
        read_stream, write_stream = await cm.__aenter__()
        session_cm: Any = None
        try:
            session_cm = ClientSession(read_stream, write_stream)
            session = await session_cm.__aenter__()
            await session.initialize()
        except BaseException:
            if session_cm is not None:
                try:
                    await session_cm.__aexit__(None, None, None)
                except Exception:
                    pass
            try:
                await cm.__aexit__(None, None, None)
            except Exception:
                pass
            raise

        await self._register_tools(name, session)

        self._connections[name] = _ConnectionHolder(
            session=session,
            session_cm=session_cm,
            transport_cm=cm,
        )
        self._server_status[name] = "online"
        log.info("MCP server '%s' (stdio) 已连接", name)

    async def _connect_http(self, name: str, cfg: MCPServerConfig) -> None:
        """通过 Streamable HTTP 传输连接 MCP 服务器。"""
        from mcp.client.streamable_http import streamablehttp_client
        from mcp import ClientSession

        cm = streamablehttp_client(url=cfg.url)
        read_stream, write_stream, _ = await cm.__aenter__()
        session_cm: Any = None
        try:
            session_cm = ClientSession(read_stream, write_stream)
            session = await session_cm.__aenter__()
            await session.initialize()
        except BaseException:
            if session_cm is not None:
                try:
                    await session_cm.__aexit__(None, None, None)
                except Exception:
                    pass
            try:
                await cm.__aexit__(None, None, None)
            except Exception:
                pass
            raise

        await self._register_tools(name, session)

        self._connections[name] = _ConnectionHolder(
            session=session,
            session_cm=session_cm,
            transport_cm=cm,
        )
        self._server_status[name] = "online"
        log.info("MCP server '%s' (http) 已连接", name)

    async def _register_tools(self, server_name: str, session: Any) -> None:
        """从 MCP 服务器发现工具并注册到本地。"""
        tools_result = await session.list_tools()
        for tool in tools_result.tools:
            safe_name = tool.name
            full_name = f"{_MCP_TOOL_PREFIX}{server_name}__{safe_name}"
            description = tool.description or f"MCP tool from server '{server_name}'"
            input_schema = tool.inputSchema
            if isinstance(input_schema, dict):
                schema = input_schema
            else:
                schema = {"type": "object", "properties": {}}

            self._tools.append(
                {
                    "name": full_name,
                    "description": description,
                    "input_schema": schema,
                }
            )
            self._tool_to_server[full_name] = server_name
            self._server_original_names[full_name] = tool.name
        log.info(
            "MCP server '%s' 发现 %d 个工具: %s",
            server_name,
            len(tools_result.tools),
            [t.name for t in tools_result.tools],
        )

    async def _disconnect_all(self) -> None:
        """断开所有 MCP 服务器连接。"""
        for name, holder in list(self._connections.items()):
            try:
                await holder.close()
            except Exception as exc:
                log.warning("断开 MCP server '%s' 时出错: %s", name, exc)
        self._connections.clear()
        log.info("所有 MCP 服务器已断开")


class _ConnectionHolder:
    """持有 MCP 连接的所有上下文管理器，确保正确清理。"""

    def __init__(
        self,
        session: Any,
        session_cm: Any = None,
        transport_cm: Any = None,
    ) -> None:
        self.session = session
        self._session_cm = session_cm
        self._transport_cm = transport_cm

    async def close(self) -> None:
        """按相反顺序退出上下文管理器。"""
        # 先关闭 session，再关闭 transport
        if self._session_cm is not None:
            try:
                await self._session_cm.__aexit__(None, None, None)
            except Exception:
                pass
        if self._transport_cm is not None:
            try:
                await self._transport_cm.__aexit__(None, None, None)
            except Exception:
                pass
