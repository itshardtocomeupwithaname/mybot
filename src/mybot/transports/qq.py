from __future__ import annotations

import logging
import asyncio
import base64
import inspect
import re
from pathlib import Path
import threading
from typing import Any, Callable

from mybot.transports.base import IncomingMessage, ReplyCallback, ReplyPayload, SubmitHandler

log = logging.getLogger(__name__)

QQ_FILE_TYPE_IMAGE = 1
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}


def _field(source: Any, *names: str) -> Any:
    if isinstance(source, dict):
        for name in names:
            if name in source:
                return source[name]
        return None
    for name in names:
        if hasattr(source, name):
            return getattr(source, name)
    return None


def _author_openid(message: Any) -> str:
    author = _field(message, "author")
    return str(
        _field(author, "user_openid", "id", "openid", "open_id")
        or _field(message, "user_openid", "openid", "open_id")
        or ""
    ).strip()


def parse_qq_message(raw: Any) -> IncomingMessage | None:
    text = str(_field(raw, "content", "text") or "").strip()
    if not text:
        return None
    openid = _author_openid(raw)
    if not openid:
        return None
    return IncomingMessage(
        transport="qq",
        conversation_id=openid,
        sender_id=openid,
        text=text,
        is_group=False,
        mentioned=True,
        raw=raw if isinstance(raw, dict) else None,
    )


class _SdkQQRuntime:
    def __init__(self, config: dict) -> None:
        self._config = config
        self._client: Any | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._msg_seq_by_reply_key: dict[tuple[str, str | None], int] = {}
        self._msg_seq_lock = threading.Lock()
        self._outbound_queue: asyncio.Queue[tuple[Any, Any, ReplyPayload]] | None = None
        self._outbound_task: asyncio.Task | None = None

    def run(self, on_message: Callable[[Any, ReplyCallback], None]) -> None:
        try:
            import botpy
        except ImportError as exc:
            raise RuntimeError("缺少 qq-botpy 依赖，请先安装后再运行 mybot serve") from exc

        outer = self
        intents = botpy.Intents(public_messages=True, direct_message=True)

        class _Client(botpy.Client):
            def __init__(self):
                botpy_log_config = {
                    "version": 1,
                    "disable_existing_loggers": False,
                    "formatters": {
                        "plain": {"format": "%(asctime)s %(levelname)s: %(name)s: %(message)s"}
                    },
                    "handlers": {
                        "console": {
                            "class": "logging.StreamHandler",
                            "level": "INFO",
                            "formatter": "plain",
                            "stream": "ext://sys.stderr",
                        }
                    },
                    "loggers": {
                        "botpy": {
                            "level": "INFO",
                            "handlers": ["console"],
                            "propagate": False,
                        }
                    },
                }
                super().__init__(
                    intents=intents,
                    ext_handlers=False,
                    is_sandbox=bool(outer._config.get("sandbox", True)),
                    timeout=20,
                    bot_log=None,
                    log_config=botpy_log_config,
                )

            async def on_ready(self):
                robot = getattr(self, "robot", None)
                log.warning("QQ bot ready: %s", getattr(robot, "name", "(unknown)"))

            async def on_c2c_message_create(self, message):
                await outer._process_message(self, message, on_message)

            async def on_direct_message_create(self, message):
                await outer._process_message(self, message, on_message)

        mode = "sandbox" if bool(self._config.get("sandbox", True)) else "production"
        log.warning("starting QQ bot WebSocket connection (%s mode)...", mode)
        asyncio.run(self._run_client(_Client))

    async def _run_client(self, client_cls: Callable[[], Any]) -> None:
        self._loop = asyncio.get_running_loop()
        self._outbound_queue = asyncio.Queue()
        client = client_cls()
        self._client = client
        self._outbound_task = self._loop.create_task(self._run_outbound_sender())
        await self._log_login_probe(client)
        await client.start(
            appid=self._config["app_id"],
            secret=self._config["secret"],
        )

    async def _run_outbound_sender(self) -> None:
        queue = self._outbound_queue
        if queue is None:
            return
        while True:
            client, message, payload = await queue.get()
            try:
                await self._send_payload(client, message, payload)
            except Exception as exc:
                log.warning("QQ reply task failed: %s", exc, exc_info=True)
            finally:
                queue.task_done()

    async def _log_login_probe(self, client: Any) -> None:
        try:
            from botpy.robot import Token

            token = Token(self._config["app_id"], self._config["secret"])
            robot = await client.http.login(token)
            share_url = str(robot.get("share_url", "")) if isinstance(robot, dict) else ""
            url_appid = _extract_query_value(share_url, "robot_appid")
            log.warning(
                "QQ bot login ok: username=%s id=%s share_appid=%s configured_app_id=%s sandbox=%s",
                robot.get("username") if isinstance(robot, dict) else "(unknown)",
                robot.get("id") if isinstance(robot, dict) else "(unknown)",
                url_appid or "(unknown)",
                self._config["app_id"],
                bool(self._config.get("sandbox", True)),
            )
            if url_appid and url_appid != str(self._config["app_id"]):
                log.warning(
                    "QQ bot share URL appid differs from configured app_id. Make sure the phone opens the QR/profile for app_id=%s, not %s.",
                    self._config["app_id"],
                    url_appid,
                )
        except Exception as exc:
            log.warning("QQ bot login probe failed: %s", exc, exc_info=True)

    async def _process_message(
        self,
        client: Any,
        message: Any,
        on_message: Callable[[Any, ReplyCallback], None],
    ) -> None:
        def reply(payload: ReplyPayload) -> None:
            self._reply_payload(client, message, payload)

        log.info("qq message received: %s", _truncate(str(message)))
        on_message(message, reply)

    def _reply_payload(self, client: Any, message: Any, payload: ReplyPayload) -> None:
        if not (payload.text or payload.image_paths):
            return
        loop = self._loop
        queue = self._outbound_queue
        if loop is not None and loop.is_running() and queue is not None:
            loop.call_soon_threadsafe(queue.put_nowait, (client, message, payload))
            return
        self._run_sync_payload(client, message, payload)

    async def _send_payload(self, client: Any, message: Any, payload: ReplyPayload) -> None:
        text, msg_id, openid = self._prepare_reply(client, message, payload)
        await self._send_reply(client, openid, msg_id, text, payload.image_paths)

    def _run_sync_payload(self, client: Any, message: Any, payload: ReplyPayload) -> None:
        text, msg_id, openid = self._prepare_reply(client, message, payload)
        self._run_sync_send(client, openid, msg_id, text, payload.image_paths)

    def _prepare_reply(self, client: Any, message: Any, payload: ReplyPayload) -> tuple[str, str | None, str]:
        text = payload.text or ""

        api = getattr(client, "api", None)
        method = getattr(api, "post_c2c_message", None) if api is not None else None
        if not callable(method):
            raise RuntimeError("当前 qq-botpy client 不支持 C2C 文本回复")
        msg_id = str(_field(message, "id") or "") or None
        openid = _author_openid(message)
        if not openid:
            raise RuntimeError("QQ 消息缺少 sender openid，无法回复")
        return text, msg_id, openid

    async def _send_reply(
        self,
        client: Any,
        openid: str,
        msg_id: str | None,
        text: str,
        image_paths: tuple[str, ...],
    ) -> None:
        log.info("QQ reply start openid=%s msg_id=%s images=%s text_len=%s", openid, msg_id, len(image_paths), len(text))
        failed_images = 0
        for image_path in image_paths:
            try:
                media = await self._upload_c2c_image(client, openid, image_path)
                if not media:
                    failed_images += 1
                    continue
                seq = self._next_msg_seq(openid=openid, msg_id=msg_id)
                log.info("QQ send image openid=%s msg_id=%s seq=%s path=%s", openid, msg_id, seq, image_path)
                await self._post_c2c_message(
                    client,
                    openid=openid,
                    msg_id=msg_id,
                    msg_type=7,
                    media=media,
                    msg_seq=seq,
                )
            except Exception as exc:
                failed_images += 1
                log.warning("QQ image reply failed path=%s: %s", image_path, exc, exc_info=True)

        if failed_images:
            text = (
                text.rstrip()
                + f"\n\n有 {failed_images} 张图片发送失败，文件已保存在本地工作区。"
            ).strip()
        if text:
            seq = self._next_msg_seq(openid=openid, msg_id=msg_id)
            log.info("QQ send text openid=%s msg_id=%s seq=%s text_len=%s", openid, msg_id, seq, len(text))
            await self._post_c2c_message(
                client,
                openid=openid,
                msg_id=msg_id,
                msg_type=0,
                content=text,
                msg_seq=seq,
            )

    def _run_sync_send(
        self,
        client: Any,
        openid: str,
        msg_id: str | None,
        text: str,
        image_paths: tuple[str, ...],
    ) -> None:
        log.info("QQ sync reply start openid=%s msg_id=%s images=%s text_len=%s", openid, msg_id, len(image_paths), len(text))
        failed_images = 0
        for image_path in image_paths:
            media = self._upload_c2c_image_sync(client, openid, image_path)
            if not media:
                failed_images += 1
                continue
            seq = self._next_msg_seq(openid=openid, msg_id=msg_id)
            log.info("QQ sync send image openid=%s msg_id=%s seq=%s path=%s", openid, msg_id, seq, image_path)
            self._post_c2c_message_sync(
                client,
                openid=openid,
                msg_id=msg_id,
                msg_type=7,
                media=media,
                msg_seq=seq,
            )
        if failed_images:
            text = (
                text.rstrip()
                + f"\n\n有 {failed_images} 张图片发送失败，文件已保存在本地工作区。"
            ).strip()
        if text:
            seq = self._next_msg_seq(openid=openid, msg_id=msg_id)
            log.info("QQ sync send text openid=%s msg_id=%s seq=%s text_len=%s", openid, msg_id, seq, len(text))
            self._post_c2c_message_sync(
                client,
                openid=openid,
                msg_id=msg_id,
                msg_type=0,
                content=text,
                msg_seq=seq,
            )

    async def _post_c2c_message(self, client: Any, **kwargs: Any) -> Any:
        result = self._post_c2c_message_sync(client, **kwargs)
        if inspect.isawaitable(result):
            return await result
        return result

    def _post_c2c_message_sync(self, client: Any, **kwargs: Any) -> Any:
        api = getattr(client, "api", None)
        method = getattr(api, "post_c2c_message", None) if api is not None else None
        if not callable(method):
            raise RuntimeError("当前 qq-botpy client 不支持 C2C 文本回复")
        return method(**kwargs)

    def _next_msg_seq(self, *, openid: str, msg_id: str | None) -> int:
        key = (openid, msg_id)
        with self._msg_seq_lock:
            current = self._msg_seq_by_reply_key.get(key, 0) + 1
            self._msg_seq_by_reply_key[key] = current
            return current

    async def _upload_c2c_image(self, client: Any, openid: str, image_path: str) -> Any | None:
        result = self._upload_c2c_image_sync(client, openid, image_path)
        if inspect.isawaitable(result):
            return await result
        return result

    def _upload_c2c_image_sync(self, client: Any, openid: str, image_path: str) -> Any | None:
        path = Path(image_path)
        if not path.is_file():
            log.warning("QQ image reply file not found: %s", image_path)
            return None
        if path.suffix.lower() not in _IMAGE_EXTS:
            log.warning("QQ image reply unsupported file type: %s", image_path)
            return None
        api = getattr(client, "api", None)
        http = getattr(api, "_http", None) if api is not None else None
        request = getattr(http, "request", None) if http is not None else None
        if not callable(request):
            raise RuntimeError("当前 qq-botpy client 不支持 C2C 图片上传")

        try:
            from botpy.http import Route
        except ImportError as exc:
            raise RuntimeError("缺少 qq-botpy Route，无法上传 QQ 图片") from exc

        data = base64.b64encode(path.read_bytes()).decode()
        route = Route("POST", "/v2/users/{openid}/files", openid=openid)
        result = request(
            route,
            json={
                "openid": openid,
                "file_type": QQ_FILE_TYPE_IMAGE,
                "file_data": data,
                "srv_send_msg": False,
            },
        )
        return result


class QQTransport:
    name = "qq"

    def __init__(
        self,
        config: dict,
        *,
        runtime_factory: Callable[[dict], Any] | None = None,
    ) -> None:
        self._config = config
        self._runtime_factory = runtime_factory or _SdkQQRuntime

    def run(self, handler: SubmitHandler) -> None:
        runtime = self._runtime_factory(self._config)

        def _on_message(raw: Any, reply: ReplyCallback) -> None:
            incoming = parse_qq_message(raw)
            if incoming is not None:
                handler(incoming, reply)

        runtime.run(_on_message)


def _truncate(text: str, limit: int = 1000) -> str:
    return text if len(text) <= limit else text[:limit] + "..."


def _extract_query_value(url: str, key: str) -> str | None:
    match = re.search(rf"[?&]{re.escape(key)}=([^&]+)", url)
    return match.group(1) if match else None
