"""acceptance.py — 运行验收的只读投影函数 (应用编排模块边界规划 WP2).

本模块只读取调度决策、工序实例、任务时间线和路线/事件历史, 计算可序列化
的验收字段:

  - 不申请/释放资源, 不改变任务、工序、物料或车辆状态;
  - 不调用 ``sim.step()``, 不持有仿真对象;
  - 唯一状态所有者仍是协调器持有的 ``OperationRuntime``、``TaskQueue``、
    ``ResourceTable`` 与 ``MaterialRegistry``.

协调器保留公开验收入口和场景分支, 只把四个无状态判定委托给这里; 返回值
字段、排序和错误语义与迁移前保持一致.
"""

from __future__ import annotations

from typing import Any, Callable, Iterable, Mapping, Sequence

from ..domain.operation_runtime import OperationInstance
from ..domain.scheduling import SCHEDULER_POLICY_VERSION
from ..domain.tasks import OperationTask
from ..simulation.agv_route import RouteState


def scheduler_acceptance(
        decisions: Iterable[Mapping[str, Any]],
        instances: Iterable[OperationInstance],
        executor_kind_of: Callable[[str], str], *,
        waits: int = 0) -> tuple[bool, dict]:
    """核对派工决策可解释: 每个已派工工序都有选定设备与策略记录.

    ``executor_kind_of`` 只解析模板的执行类别 (arm/agv/logic), 保持订单
    模式与配方模式的模板查找仍由协调器唯一决定. ``waits`` 是等待记录数,
    只用于验收摘要, 不参与判定.
    """
    rows = tuple(decisions)
    errors: list[str] = []
    decided: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        instance_id = str(row.get("operation_instance_id", ""))
        decided[instance_id] = row
        if row.get("policy_version") != SCHEDULER_POLICY_VERSION:
            errors.append(
                f"{instance_id}: 策略版本 "
                f"{row.get('policy_version')!r} != "
                f"{SCHEDULER_POLICY_VERSION!r}")
        accepted = [candidate.get("device_id") for candidate
                    in row.get("candidates", [])
                    if candidate.get("accepted")]
        if row.get("selected_device_id") not in accepted:
            errors.append(
                f"{instance_id}: 选定设备 "
                f"{row.get('selected_device_id')!r} 不在通过候选 "
                f"{accepted}")
        if row.get("execution_id") and \
                row.get("resource_result") != "ACQUIRED":
            errors.append(
                f"{instance_id}: 已启动但资源结果 "
                f"{row.get('resource_result')!r} != ACQUIRED")
    checked = 0
    for instance in instances:
        if not instance.run_id:
            continue
        try:
            executor_kind = executor_kind_of(instance.template_id)
        except Exception:
            continue
        if executor_kind == "logic" or not instance.dispatched:
            continue
        checked += 1
        if not instance.selected_device_id:
            errors.append(f"{instance.instance_id}: 已派工但无选定设备")
        elif instance.selected_device_id not in \
                instance.candidate_device_ids:
            errors.append(
                f"{instance.instance_id}: 选定设备 "
                f"{instance.selected_device_id!r} 不在 recipe 候选 "
                f"{instance.candidate_device_ids}")
        elif instance.instance_id not in decided:
            errors.append(
                f"{instance.instance_id}: 缺少调度决策记录")
    return not errors, {
        "checked_instances": checked,
        "decisions": len(rows),
        "waits": int(waits),
        "policy_version": SCHEDULER_POLICY_VERSION,
        "errors": errors,
    }


def priority_acceptance(
        decisions: Iterable[Mapping[str, Any]]
        ) -> tuple[bool, list[dict]]:
    """核对每次运输派工都选择了不高于其它待派任务的优先级."""
    rows = []
    ok = True
    for decision in decisions:
        chosen = decision["chosen_priority"]
        others = [row["priority"] for row in decision["pending"]]
        row_ok = all(chosen <= value for value in others)
        ok = ok and row_ok
        rows.append({**decision, "ok": row_ok})
    return ok, rows


def no_preemption(events: Iterable[Mapping[str, Any]],
                  route_history: Sequence[Mapping[str, Any]]) -> bool:
    """运行中的运输任务不得被更高优先级任务打断."""
    if any(event.get("kind") in ("ROUTE_ABORTED", "ROUTE_PREEMPTED")
           for event in events):
        return False
    for row in route_history:
        if row.get("spec", {}).get("loaded") and \
                row.get("state") != RouteState.DONE.value:
            return False
    return True


def max_concurrent_tasks(tasks: Iterable[OperationTask],
                         now: float) -> int:
    """时间线上同时处于执行态的物料/AGV 任务数峰值."""
    intervals: list[tuple[float, float]] = []
    for task in tasks:
        if task.started_sim_time is None:
            continue
        end = (task.finished_sim_time
               if task.finished_sim_time is not None else now)
        intervals.append((float(task.started_sim_time), float(end)))
    points: list[tuple[float, int]] = []
    for start, end in intervals:
        points.append((start, 1))
        points.append((end, -1))
    points.sort(key=lambda item: (item[0], -item[1]))
    current = 0
    peak = 0
    for _time, delta in points:
        current += delta
        peak = max(peak, current)
    return peak


__all__ = [
    "max_concurrent_tasks",
    "no_preemption",
    "priority_acceptance",
    "scheduler_acceptance",
]