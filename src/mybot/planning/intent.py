from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from mybot.llm.adapter import LLMClient
from mybot.planning.structured import create_structured


RULE_CONFIDENCE_THRESHOLD = 0.75


class IntentType(str, Enum):
    CHAT = "chat"
    CODE_EXPLAIN = "code_explain"
    CODE_EDIT = "code_edit"
    PROJECT_BUILD = "project_build"
    DEBUG_FIX = "debug_fix"
    EVAL_TASK = "eval_task"


class IntentPolicy(BaseModel):
    intent: IntentType
    needs_tools: bool
    needs_plan: bool
    allow_edits: bool
    should_run_verification: bool
    confidence: float = Field(ge=0.0, le=1.0)
    reason: str


def classify_intent(
    text: str,
    *,
    client: LLMClient | None = None,
    model_id: str = "",
    use_llm_fallback: bool = True,
) -> IntentPolicy:
    policy = classify_intent_rule_based(text)
    if policy.confidence >= RULE_CONFIDENCE_THRESHOLD:
        return policy
    if client is None or not use_llm_fallback:
        return policy
    try:
        return classify_intent_with_llm(client, model_id=model_id, text=text)
    except Exception:
        return policy


def classify_intent_rule_based(text: str) -> IntentPolicy:
    lower = text.lower()
    if _has_any(lower, ["eval", "评测", "benchmark"]):
        return _policy(IntentType.EVAL_TASK, True, True, True, True, 0.9, "request mentions eval/benchmark")
    if _has_any(lower, ["修复", "bug", "报错", "traceback", "error", "failed", "failing", "fix", "debug"]):
        return _policy(IntentType.DEBUG_FIX, True, True, True, True, 0.9, "request asks to fix/debug a problem")
    if _has_any(lower, ["实现", "开发", "做一个", "从零", "项目", "web app", "implement", "build", "create app"]):
        return _policy(IntentType.PROJECT_BUILD, True, True, True, True, 0.9, "request asks to build or implement a project")
    if _has_any(lower, ["修改", "添加", "重构", "优化", "rename", "refactor", "update", "add"]):
        return _policy(IntentType.CODE_EDIT, True, False, True, True, 0.8, "request asks for a code edit")
    if _has_any(lower, ["解释", "总结", "分析", "怎么看", "说明", "explain", "summarize", "what does"]):
        return _policy(IntentType.CODE_EXPLAIN, True, False, False, False, 0.75, "request asks to explain or summarize code")
    if _has_any(lower, ["hi", "hello", "你好", "谢谢", "thanks"]):
        return _policy(IntentType.CHAT, False, False, False, False, 0.85, "simple chat")
    return _policy(IntentType.CHAT, False, False, False, False, 0.4, "ambiguous request; conservative chat fallback")


def classify_intent_with_llm(client: LLMClient, *, model_id: str, text: str) -> IntentPolicy:
    system = """You classify a user request for a local coding agent.
Return only JSON matching the schema. Prefer conservative classification and do not invent user intent."""
    return create_structured(
        client,
        model=model_id,
        system=system,
        messages=[{"role": "user", "content": f"User request:\n{text}"}],
        schema=IntentPolicy,
        max_tokens=512,
        retries=1,
    )


def _policy(intent: IntentType, tools: bool, plan: bool, edits: bool, verify: bool, confidence: float, reason: str) -> IntentPolicy:
    return IntentPolicy(
        intent=intent,
        needs_tools=tools,
        needs_plan=plan,
        allow_edits=edits,
        should_run_verification=verify,
        confidence=confidence,
        reason=reason,
    )


def _has_any(text: str, needles: list[str]) -> bool:
    return any(needle in text for needle in needles)
