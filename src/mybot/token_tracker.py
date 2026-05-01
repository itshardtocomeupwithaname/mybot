"""Token usage tracking and cost estimation."""

from __future__ import annotations

from dataclasses import dataclass

# Pricing table: (input $/1M, output $/1M)
# Keys are prefixes matched against model_id.
PRICING_TABLE: list[tuple[str, float, float]] = [
    ("claude-3-5-sonnet", 3.0, 15.0),
    ("claude-sonnet-4", 3.0, 15.0),
    ("claude-3-opus", 15.0, 75.0),
    ("gpt-4o", 2.5, 10.0),
    ("gpt-4o-mini", 0.15, 0.6),
    ("gpt-4o-realtime", 5.0, 20.0),
]
_DEFAULT_PRICING = (3.0, 15.0)


@dataclass
class TokenUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None


def _format_count(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}k"
    return str(n)


class TokenTracker:
    def __init__(self, model_id: str = "") -> None:
        self.input_tokens = 0
        self.output_tokens = 0
        self.request_count = 0
        self.model_id = model_id
        self.has_usage_data = False

    def add(self, usage: TokenUsage) -> None:
        if usage.input_tokens is not None:
            self.input_tokens += usage.input_tokens
            self.has_usage_data = True
        if usage.output_tokens is not None:
            self.output_tokens += usage.output_tokens
            self.has_usage_data = True
        self.request_count += 1

    def _get_pricing(self) -> tuple[float, float]:
        mid = self.model_id.lower()
        for prefix, in_p, out_p in PRICING_TABLE:
            if prefix in mid:
                return in_p, out_p
        return _DEFAULT_PRICING

    def estimate_cost(self) -> float | None:
        if not self.has_usage_data:
            return None
        in_p, out_p = self._get_pricing()
        return (self.input_tokens * in_p + self.output_tokens * out_p) / 1_000_000

    def format_line(self) -> str:
        cost = self.estimate_cost()
        if not self.has_usage_data:
            return f"[dim]📊 in:? · out:? · {self.request_count} req · usage unavailable[/]"
        return (
            f"[dim]📊 in:{_format_count(self.input_tokens)} · "
            f"out:{_format_count(self.output_tokens)} · "
            f"{self.request_count} req · "
            f"~${cost:.2f}[/]"
        )
