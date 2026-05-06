from mybot.runtime.agent import agent_loop
from mybot.llm.adapter import LLMClient, LLMResponse, LLMStream, TextBlock, TokenUsage
from mybot.sessions import Session
from mybot.runtime.token_tracker import TokenTracker


class _OneShotStream(LLMStream):
    @property
    def text_stream(self):
        yield "still thinking"

    def get_final_response(self) -> LLMResponse:
        return LLMResponse(
            content=[TextBlock(text="still thinking")],
            stop_reason="end_turn",
            usage=TokenUsage(input_tokens=1, output_tokens=1),
        )


class _FakeClient(LLMClient):
    def stream_create(self, *, model: str, system: str, messages: list, tools: list, max_tokens: int) -> LLMStream:
        return _OneShotStream()

    def create(self, *, model: str, system: str, messages: list, tools: list, max_tokens: int) -> LLMResponse:
        raise NotImplementedError

    def count_tokens(self, *, model: str, system: str, messages: list, tools: list) -> int | None:
        return 0


def test_agent_loop_respects_request_limit(settings):
    session = Session.empty("limit")
    session.messages.append({"role": "user", "content": "hello"})
    tracker = TokenTracker(model_id=settings.model_id)
    tracker.request_count = 1

    try:
        agent_loop(
            session,
            settings=settings,
            client=_FakeClient(),
            system="system",
            tool_handlers={},
            tools=[],
            console=None,
            tracker=tracker,
            max_requests=1,
        )
        assert False, "expected request limit error"
    except RuntimeError as exc:
        assert str(exc) == "agent request limit reached (1)"
