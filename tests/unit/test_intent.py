from mybot.planning.intent import IntentType, classify_intent_rule_based


def test_rule_classifier_detects_debug_fix():
    policy = classify_intent_rule_based("帮我修复这个 traceback 报错")
    assert policy.intent == IntentType.DEBUG_FIX
    assert policy.needs_plan is True
    assert policy.allow_edits is True


def test_rule_classifier_detects_project_build():
    policy = classify_intent_rule_based("帮我从零实现一个任务看板项目")
    assert policy.intent == IntentType.PROJECT_BUILD
    assert policy.needs_plan is True
