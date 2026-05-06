from mybot.runtime.token_tracker import TokenTracker
from mybot.llm.adapter import TokenUsage


def test_token_tracker_adds_usage_and_estimates_cost():
    tracker = TokenTracker(model_id="gpt-4o-mini")
    tracker.add(TokenUsage(input_tokens=1000, output_tokens=2000))
    tracker.add(TokenUsage(input_tokens=500, output_tokens=500))

    assert tracker.input_tokens == 1500
    assert tracker.output_tokens == 2500
    assert tracker.request_count == 2
    assert tracker.estimate_cost() > 0


def test_token_tracker_format_line_uses_default_pricing_for_unknown_model():
    tracker = TokenTracker(model_id="unknown-model")
    tracker.add(TokenUsage(input_tokens=1000, output_tokens=1000))

    line = tracker.format_line()

    assert "in:1.0k" in line
    assert "out:1.0k" in line
    assert "1 req" in line


def test_token_tracker_marks_usage_unavailable_when_missing():
    tracker = TokenTracker(model_id="gpt-5.5")
    tracker.add(TokenUsage(input_tokens=None, output_tokens=None))

    line = tracker.format_line()

    assert "in:?" in line
    assert "out:?" in line
    assert "usage unavailable" in line
    assert "1 req" in line
