from __future__ import annotations

import httpx
import sys
from types import ModuleType

from mybot.tools.web import run_web_fetch, run_web_search


class DummyClient:
    response: httpx.Response | None = None
    error: Exception | None = None
    last_post: dict | None = None

    def __init__(self, **_kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def get(self, url: str) -> httpx.Response:
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response

    def post(self, url: str, **kwargs) -> httpx.Response:
        type(self).last_post = {"url": url, **kwargs}
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


def _response(
    body: str,
    *,
    status_code: int = 200,
    content_type: str = "text/html; charset=utf-8",
    url: str = "https://example.test/page",
) -> httpx.Response:
    request = httpx.Request("GET", url)
    return httpx.Response(
        status_code,
        headers={"content-type": content_type},
        text=body,
        request=request,
    )


def test_run_web_fetch_extracts_html_text(monkeypatch):
    DummyClient.response = _response(
        """
        <html>
          <head>
            <title>Example Page</title>
            <meta name="description" content="Short summary">
            <style>.hidden { color: red; }</style>
          </head>
          <body>
            <h1>Hello</h1>
            <script>alert('skip')</script>
            <p>Useful content</p>
          </body>
        </html>
        """
    )
    DummyClient.error = None
    monkeypatch.setattr(httpx, "Client", DummyClient)

    result = run_web_fetch("https://example.test/page")

    assert "URL: https://example.test/page" in result
    assert "Title: Example Page" in result
    assert "Description: Short summary" in result
    assert "Hello" in result
    assert "Useful content" in result
    assert "alert" not in result
    assert "hidden" not in result


def test_run_web_fetch_supports_plain_text(monkeypatch):
    DummyClient.response = _response("plain body", content_type="text/plain")
    DummyClient.error = None
    monkeypatch.setattr(httpx, "Client", DummyClient)

    result = run_web_fetch("https://example.test/page")

    assert result == "URL: https://example.test/page\n\nplain body"


def test_run_web_fetch_rejects_non_http_url():
    result = run_web_fetch("file:///etc/passwd")

    assert result == "Error: only http:// and https:// URLs are allowed"


def test_run_web_fetch_reports_http_error(monkeypatch):
    DummyClient.response = _response("missing", status_code=404)
    DummyClient.error = None
    monkeypatch.setattr(httpx, "Client", DummyClient)

    result = run_web_fetch("https://example.test/missing")

    assert result == "Error: HTTP 404 fetching https://example.test/missing"


def test_run_web_fetch_reports_unsupported_content_type(monkeypatch):
    DummyClient.response = _response("{}", content_type="application/json")
    DummyClient.error = None
    monkeypatch.setattr(httpx, "Client", DummyClient)

    result = run_web_fetch("https://example.test/data.json")

    assert result == "Error: unsupported content type application/json from https://example.test/data.json"


def test_run_web_fetch_honors_max_chars(monkeypatch):
    DummyClient.response = _response("<html><body>" + "x" * 2000 + "</body></html>")
    DummyClient.error = None
    monkeypatch.setattr(httpx, "Client", DummyClient)

    result = run_web_fetch("https://example.test/page", max_chars=1000)

    assert len(result) == 1000


def test_run_web_search_uses_tavily_when_configured(monkeypatch):
    DummyClient.response = _response(
        '{"results":[{"title":"A","url":"https://a.test","content":"snippet"}]}',
        content_type="application/json",
        url="https://api.tavily.com/search",
    )
    DummyClient.error = None
    DummyClient.last_post = None
    monkeypatch.setattr(httpx, "Client", DummyClient)

    result = run_web_search(
        "hello",
        max_results=3,
        provider="auto",
        tavily_api_key="tvly-test",
        timeout=5,
    )

    assert "Web search: 'hello' (1 results, max 3)" in result
    assert "1. A" in result
    assert "URL: https://a.test" in result
    assert "snippet" in result
    assert DummyClient.last_post is not None
    assert DummyClient.last_post["url"] == "https://api.tavily.com/search"
    assert DummyClient.last_post["headers"]["Authorization"] == "Bearer tvly-test"
    assert DummyClient.last_post["json"]["query"] == "hello"
    assert DummyClient.last_post["json"]["max_results"] == 3


def test_run_web_search_requires_tavily_key_when_forced():
    result = run_web_search("hello", provider="tavily", tavily_api_key="")

    assert result == "Error: tavily_api_key is required when web_search_provider is 'tavily'"


def test_run_web_search_reports_tavily_http_error(monkeypatch):
    DummyClient.response = _response(
        "unauthorized",
        status_code=401,
        content_type="text/plain",
        url="https://api.tavily.com/search",
    )
    DummyClient.error = None
    monkeypatch.setattr(httpx, "Client", DummyClient)

    result = run_web_search("hello", provider="tavily", tavily_api_key="bad")

    assert result == "Error: web search provider tavily returned HTTP 401: unauthorized"


def test_run_web_search_reports_tavily_invalid_json(monkeypatch):
    DummyClient.response = _response(
        "not-json",
        content_type="application/json",
        url="https://api.tavily.com/search",
    )
    DummyClient.error = None
    monkeypatch.setattr(httpx, "Client", DummyClient)

    result = run_web_search("hello", provider="tavily", tavily_api_key="tvly-test")

    assert result.startswith("Error: web search provider tavily returned invalid JSON")


def test_run_web_search_auto_without_tavily_key_uses_ddgs(monkeypatch):
    class FakeDDGS:
        last_timeout = None

        def __init__(self, timeout: int):
            FakeDDGS.last_timeout = timeout

        def text(self, query: str, max_results: int):
            return [
                {
                    "title": f"title {query}",
                    "href": "https://example.test",
                    "body": f"max {max_results}",
                }
            ]

    import mybot.tools.web as web

    fake_module = ModuleType("ddgs")
    fake_module.DDGS = FakeDDGS
    monkeypatch.setitem(sys.modules, "ddgs", fake_module)

    result = web.run_web_search("fallback", max_results=2, provider="auto", tavily_api_key="", timeout=4)

    assert "title fallback" in result
    assert "max 2" in result
    assert FakeDDGS.last_timeout == 4
