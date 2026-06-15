from __future__ import annotations

from mybot.eval.strategies.direct_execute import DirectExecuteStrategy
from mybot.eval.strategies.fixup_strict import FixupStrictStrategy
from mybot.eval.strategies.inspect_only import InspectOnlyStrategy
from mybot.eval.strategies.plan_then_execute import PlanThenExecuteStrategy
from mybot.eval.strategies.real_repo_fixup import RealRepoFixupStrategy


def get_strategy(name: str):
    registry = {
        "direct_execute": DirectExecuteStrategy(),
        "inspect_only": InspectOnlyStrategy(),
        "plan_then_execute": PlanThenExecuteStrategy(),
        "plan_then_execute_fixup": FixupStrictStrategy(),
        "real_repo_fixup": RealRepoFixupStrategy(),
    }
    try:
        return registry[name]
    except KeyError as exc:
        raise RuntimeError(f"unknown eval execution strategy: {name}") from exc
