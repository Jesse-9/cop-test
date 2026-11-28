"""验收只读投影 focused 测试 (不需要 CoppeliaSim).

覆盖应用编排模块边界规划 WP2 的四个无状态判定:

- 调度决策可解释性 (策略版本、候选、资源结果、实例决策存在);
- 运输优先级不被更低优先级反超;
- 运行中运输任务不被抢占;
- 任务时间线并发峰值.

这些函数只读取普通数据; 测试同时锁定它们不写回输入.
"""

from __future__ import annotations

import copy

from flexible_factory.application.acceptance import (max_concurrent_tasks,
                                                     no_preemption,
                                                     priority_acceptance,
                                                     scheduler_acceptance)
from flexible_factory.domain.operation_runtime import (OperationInstance,
                                                       TaskStatus)
from flexible_factory.domain.scheduling import SCHEDULER_POLICY_VERSION
from flexible_factory.domain.tasks import OperationTask


def _instance(instance_id: str = "i1", *, template_id: str = "op_A",
              run_id: str = "run_1", dispatched: bool = True,
              selected_device_id: str = "arm_A",
              candidates: tuple[str, ...] = ("arm_A",)) -> OperationInstance:
    return OperationInstance(
        instance_id=instance_id, template_id=template_id, kind="arm_pick",
        uid=1, source="line_s1a", destination="handoff_ac",
        run_id=run_id, dispatched=dispatched,
        selected_device_id=selected_device_id,
        candidate_device_ids=list(candidates))


def _decision(**overrides) -> dict:
    row = {
        "operation_instance_id": "i1",
        "policy_version": SCHEDULER_POLICY_VERSION,
        "candidates": [{"device_id": "arm_A", "accepted": True},
                       {"device_id": "arm_B", "accepted": False}],
        "selected_device_id": "arm_A",
        "execution_id": "exec_1",
        "resource_result": "ACQUIRED",
    }
    row.update(overrides)
    return row


def _task(task_id: str, *, started=None, finished=None) -> OperationTask:
    return OperationTask(
        task_id=task_id, kind="arm_pick", uid=1, source="line_s1a",
        destination="handoff_ac", started_sim_time=started,
        finished_sim_time=finished)


# ═══════════════════════════════════════════════════════════════
# 调度决策可解释
# ═══════════════════════════════════════════════════════════════

def test_scheduler_acceptance_accepts_consistent_decision():
    ok, detail = scheduler_acceptance(
        [_decision()], [_instance()], lambda _template_id: "arm", waits=3)
    assert ok, detail
    assert detail["checked_instances"] == 1
    assert detail["decisions"] == 1
    assert detail["waits"] == 3
    assert detail["policy_version"] == SCHEDULER_POLICY_VERSION
    assert detail["errors"] == []


def test_scheduler_acceptance_reports_policy_candidate_and_resource_errors():
    ok, detail = scheduler_acceptance(
        [_decision(policy_version="old", selected_device_id="arm_B",
                   resource_result="BUSY")],
        [], lambda _template_id: "arm")
    assert ok is False
    text = "\n".join(detail["errors"])
    assert "策略版本" in text
    assert "不在通过候选" in text
    assert "!= ACQUIRED" in text


def test_scheduler_acceptance_skips_logic_and_undispatched_instances():
    instances = [
        _instance("logic_1", template_id="kit_join"),
        _instance("pending_1", dispatched=False),
    ]
    ok, detail = scheduler_acceptance(
        [], instances, lambda template_id: (
            "logic" if template_id == "kit_join" else "arm"))
    assert ok is True
    assert detail["checked_instances"] == 0


def test_scheduler_acceptance_requires_decision_and_candidate_membership():
    no_decision, detail = scheduler_acceptance(
        [], [_instance("i1")], lambda _template_id: "arm")
    assert no_decision is False
    assert "缺少调度决策记录" in "\n".join(detail["errors"])

    outside, detail = scheduler_acceptance(
        [_decision()], [_instance("i1", selected_device_id="arm_B",
                                  candidates=("arm_A",))],
        lambda _template_id: "arm")
    assert outside is False
    assert "不在 recipe 候选" in "\n".join(detail["errors"])

    missing, detail = scheduler_acceptance(
        [], [_instance("i1", selected_device_id="")],
        lambda _template_id: "arm")
    assert missing is False
    assert "已派工但无选定设备" in "\n".join(detail["errors"])


def test_scheduler_acceptance_skips_unresolvable_template():
    def broken(_template_id: str) -> str:
        raise KeyError("missing")

    ok, detail = scheduler_acceptance(
        [_decision()], [_instance()], broken)
    assert ok is True
    assert detail["checked_instances"] == 0


# ═══════════════════════════════════════════════════════════════
# 优先级 / 无抢占
# ═══════════════════════════════════════════════════════════════

def test_priority_acceptance_checks_chosen_against_pending():
    decisions = [
        {"chosen_priority": 1, "pending": [{"priority": 2}]},
        {"chosen_priority": 3, "pending": [{"priority": 2}]},
    ]
    snapshot = copy.deepcopy(decisions)
    ok, rows = priority_acceptance(decisions)
    assert ok is False
    assert [row["ok"] for row in rows] == [True, False]
    assert decisions == snapshot


def test_priority_acceptance_empty_is_ok():
    assert priority_acceptance([]) == (True, [])


def test_no_preemption_rejects_aborted_or_unfinished_loaded_route():
    assert no_preemption([], []) is True
    assert no_preemption([{"kind": "ROUTE_PREEMPTED"}], []) is False
    assert no_preemption(
        [{"kind": "ROUTE_ABORTED"}], []) is False
    assert no_preemption([], [{"spec": {"loaded": True},
                               "state": "RUNNING"}]) is False
    assert no_preemption([], [{"spec": {"loaded": True},
                               "state": "DONE"}]) is True
    assert no_preemption([], [{"spec": {"loaded": False},
                               "state": "RUNNING"}]) is True


# ═══════════════════════════════════════════════════════════════
# 并发峰值
# ═══════════════════════════════════════════════════════════════

def test_max_concurrent_tasks_counts_interval_peak():
    tasks = [
        _task("a", started=0.0, finished=1.0),
        _task("b", started=0.5, finished=2.0),
        _task("c", started=1.5, finished=3.0),
        _task("pending"),
    ]
    assert max_concurrent_tasks(tasks, now=10.0) == 2
    assert max_concurrent_tasks([], now=10.0) == 0


def test_max_concurrent_tasks_uses_now_for_open_intervals():
    tasks = [
        _task("open", started=0.0),
        _task("later", started=1.0, finished=2.0),
    ]
    assert max_concurrent_tasks(tasks, now=0.5) == 1
    assert max_concurrent_tasks(tasks, now=3.0) == 2