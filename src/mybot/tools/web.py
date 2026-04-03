"""网页工具：web_search（搜索）与 web_fetch（抓取 URL 并转为 Markdown，依赖 ddgs）。"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)


def _format_results(query: str, items: list[dict[str, str]], n: int) -> str:
    """将结构化结果转成给模型读的纯文本。"""
    lines: list[str] = [
        f"Web search: {query!r} ({len(items)} results, max {n})",
        "",
    ]
    for i, it in enumerate(items, 1):
        title = (it.get("title") or "").strip()
        url = (it.get("url") or "").strip()
        body = (it.get("content") or "").strip().replace("\n", " ")
        head = f"{i}. {title}" if title else f"{i}."
        chunk = [head]
        if url:
            chunk.append(f"   URL: {url}")
        if body:
            chunk.append(f"   {body[:1500]}")
        lines.append("\n".join(chunk))
    return "\n".join(lines)[:50000]


def run_web_search(query: str, max_results: int | None = None) -> str:
    """
    使用 ddgs.DDGS().text() 做网页搜索（同步）。

    max_results：最多返回几条（默认 8，上限 20）。
    """
    q = (query or "").strip()
    if not q:
        return "Error: empty query"

    try:
        n = 8 if max_results is None else max(1, min(int(max_results), 20))
    except (TypeError, ValueError):
        n = 8

    try:
        from ddgs import DDGS
    except ImportError as e:
        return f"Error: ddgs not installed ({e}). Run: pip install ddgs"

    try:
        ddgs = DDGS(timeout=20)
        raw = ddgs.text(q, max_results=n)
    except Exception as e:
        log.warning("web_search (ddgs) failed: %s", e)
        return f"Error: web search failed ({e})"

    if not raw:
        return f"No results for: {q}"
    
    # log.info(f"web_search raw: {raw}")

    items: list[dict[str, str]] = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        body = r.get("body") or r.get("snippet") or ""
        items.append(
            {
                "title": str(r.get("title", "") or ""),
                "url": str(r.get("href", "") or r.get("url", "") or ""),
                "content": str(body or ""),
            }
        )

    if not items:
        return f"No results for: {q}"

    format_results = _format_results(q, items, n)
    # log.info(f"web_search format_results: {format_results}")
    return format_results


def run_web_fetch(url: str, max_chars: int | None = None) -> str:
    """
    抓取指定 URL 的页面，并用 ddgs 内置抽取得到 text_markdown。

    仅允许 http/https，防止 file:// 等危险 scheme。
    max_chars：返回正文上限（默认 50000，最大 200000）。
    """
    u = (url or "").strip()
    if not u:
        return "Error: empty url"
    if not u.startswith(("http://", "https://")):
        return "Error: only http:// and https:// URLs are allowed"

    try:
        limit = 50000 if max_chars is None else max(1000, min(int(max_chars), 200_000))
    except (TypeError, ValueError):
        limit = 50000

    try:
        from ddgs import DDGS
    except ImportError as e:
        return f"Error: ddgs not installed ({e}). Run: pip install ddgs"

    try:
        ddgs = DDGS(timeout=30)
        result = ddgs.extract(u, fmt="text_markdown")
        # log.info(f"web_fetch result: {result}")
    except Exception as e:
        log.warning("web_fetch failed: %s", e)
        return f"Error: web fetch failed ({e})"

    content = result.get("content", "")
    if isinstance(content, bytes):
        content = content.decode("utf-8", errors="replace")
    text = str(content or "").strip()
    if not text:
        return (
            f"No extractable markdown from {u!r} "
            "(empty body, blocked, or unsupported content type)."
        )

    # final_url 是最终的 URL，即请求 URL 的 URL
    final_url = str(result.get("url") or u)
    out = f"URL: {final_url}\n\n{text}"
    return out[:limit]
