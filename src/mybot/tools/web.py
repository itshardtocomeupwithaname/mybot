"""网页工具：web_search（搜索）与 web_fetch（抓取 URL 并提取正文）。"""

from __future__ import annotations

import logging
import re

log = logging.getLogger(__name__)

_DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0 Safari/537.36 mybot/0.1"
)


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


def run_web_search(
    query: str,
    max_results: int | None = None,
    *,
    provider: str = "auto",
    tavily_api_key: str = "",
    timeout: int = 10,
) -> str:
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

    provider_name = (provider or "auto").strip().lower()
    api_key = (tavily_api_key or "").strip()
    if provider_name == "tavily" or (provider_name == "auto" and api_key):
        return _run_tavily_search(q, n, api_key=api_key, timeout=timeout)
    if provider_name not in ("auto", "ddgs"):
        return f"Error: unsupported web search provider: {provider_name}"

    return _run_ddgs_search(q, n, timeout=timeout)


def _run_tavily_search(query: str, n: int, *, api_key: str, timeout: int) -> str:
    if not api_key:
        return "Error: tavily_api_key is required when web_search_provider is 'tavily'"

    try:
        import httpx
    except ImportError as e:
        return f"Error: httpx not installed ({e}). Run: pip install httpx"

    payload = {
        "query": query,
        "max_results": n,
        "search_depth": "basic",
        "include_answer": False,
        "include_raw_content": False,
    }
    try:
        with httpx.Client(timeout=max(1, timeout)) as client:
            response = client.post(
                "https://api.tavily.com/search",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
    except Exception as e:
        log.warning("web_search (tavily) failed: %s", e)
        return f"Error: web search provider tavily failed ({e})"

    if response.status_code < 200 or response.status_code >= 300:
        detail = response.text.strip()[:500]
        suffix = f": {detail}" if detail else ""
        return f"Error: web search provider tavily returned HTTP {response.status_code}{suffix}"

    try:
        data = response.json()
    except Exception as e:
        return f"Error: web search provider tavily returned invalid JSON ({e})"

    raw = data.get("results") if isinstance(data, dict) else None
    if not isinstance(raw, list) or not raw:
        return f"No results for: {query}"

    items: list[dict[str, str]] = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        items.append(
            {
                "title": str(r.get("title", "") or ""),
                "url": str(r.get("url", "") or ""),
                "content": str(r.get("content", "") or ""),
            }
        )

    if not items:
        return f"No results for: {query}"

    return _format_results(query, items, n)


def _run_ddgs_search(query: str, n: int, *, timeout: int) -> str:

    try:
        from ddgs import DDGS
    except ImportError as e:
        return f"Error: ddgs not installed ({e}). Run: pip install ddgs"

    try:
        ddgs = DDGS(timeout=max(1, timeout))
        raw = ddgs.text(query, max_results=n)
    except Exception as e:
        log.warning("web_search (ddgs) failed: %s", e)
        return f"Error: web search provider ddgs failed ({e})"

    if not raw:
        return f"No results for: {query}"
    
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
        return f"No results for: {query}"

    format_results = _format_results(query, items, n)
    # log.info(f"web_search format_results: {format_results}")
    return format_results


def run_web_fetch(url: str, max_chars: int | None = None) -> str:
    """
    抓取指定 URL 的页面，并用 BeautifulSoup 提取可读文本。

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
        import httpx
        from bs4 import BeautifulSoup
    except ImportError as e:
        return (
            f"Error: web fetch dependencies missing ({e}). "
            "Run: pip install httpx beautifulsoup4"
        )

    try:
        with httpx.Client(
            timeout=30,
            follow_redirects=True,
            headers={"User-Agent": _DEFAULT_USER_AGENT},
        ) as client:
            response = client.get(u)
    except Exception as e:
        log.warning("web_fetch failed: %s", e)
        return f"Error: web fetch failed ({e})"

    if response.status_code < 200 or response.status_code >= 300:
        return f"Error: HTTP {response.status_code} fetching {u}"

    content_type = response.headers.get("content-type", "").split(";", 1)[0].lower()
    final_url = str(response.url)

    if content_type.startswith("text/plain"):
        text = response.text.strip()
        return _format_fetch_output(final_url, "", "", text, limit)

    allowed_html_types = {"", "text/html", "application/xhtml+xml"}
    if content_type not in allowed_html_types:
        return f"Error: unsupported content type {content_type or '(unknown)'} from {u}"

    soup = BeautifulSoup(response.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()

    title = _clean_whitespace(soup.title.get_text(" ")) if soup.title else ""
    description = ""
    meta = soup.find("meta", attrs={"name": re.compile("^description$", re.I)})
    if meta is not None:
        description = _clean_whitespace(str(meta.get("content") or ""))

    body = soup.body if soup.body is not None else soup
    text = _clean_whitespace(body.get_text("\n"))
    if not text:
        return (
            f"No extractable text from {u!r} "
            "(empty body, blocked, or unsupported content type)."
        )

    return _format_fetch_output(final_url, title, description, text, limit)


def _clean_whitespace(text: str) -> str:
    lines = [re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in text.splitlines()]
    lines = [line for line in lines if line]
    return "\n".join(lines)


def _format_fetch_output(
    final_url: str,
    title: str,
    description: str,
    text: str,
    limit: int,
) -> str:
    parts = [f"URL: {final_url}"]
    if title:
        parts.append(f"Title: {title}")
    if description:
        parts.append(f"Description: {description}")
    parts.append("")
    parts.append(text)
    return "\n".join(parts)[:limit]
