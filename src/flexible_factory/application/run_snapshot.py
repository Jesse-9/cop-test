"""run_snapshot.py — 运行期状态 → 不可变 ``RunSnapshot`` 的应用层 mapper.

边界 (应用编排模块边界规划 WP1/WP2):

  - 本模块是运行记录读取协调器运行期状态的唯一入口; persistence 适配器只
    消费快照 DTO, 不再理解 ``coordinator.op_runtime``/``coordinator.flow``
    等私有字段;
  - 只做只读投影, 不改变工序、任务、资源或物料状态, 不调用 ``sim.step()``;
  - 快照只含普通数据, 不含 session、CoppeliaSim handle 或协调器引用;
  - 事件顺序、谱系边归属和物料历史直接沿用运行期对象顺序, 由记录适配器
    保持原有稳定排序与事务语义.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Iterable, Mapping, Optional

from ..domain.materials import MaterialRecord4
from ..domain.operation_runtime import OperationInstance
from .ports.run_recorder import (DeviceSnapshot, GenealogyEdge,
                                 MaterialSnapshot, OperationSnapshot,
                                 RecordResult, ResourceEventSnapshot,
                                 RunEventSnapshot, RunRecorderPort,
                                 RunSnapshot)

if TYPE_CHECKING:      # 仅类型标注; 运行期不反向依赖协调器
    from .coordinator import RunCoordinator


def build_device_snapshot(device) -> DeviceSnapshot:
    """设备目录条目 → 只读快照; 不含绑定、句柄或运行时占用状态."""
    return DeviceSnapshot(
        device_id=str(device.id),
        device_type=str(device.kind),
        capabilities=tuple(str(value) for value in device.capabilities),
        resources=tuple(str(value) for value in device.resources),
        default_line_id=str(device.default_line_id or ""),
        physical=bool(getattr(device, "physical", True)))


def build_material_snapshot(record: MaterialRecord4) -> MaterialSnapshot:
    """物料记录 → 只读快照; 历史事件元组在构造时冻结."""
    return MaterialSnapshot(
        uid=int(record.uid),
        alias=str(record.alias),
        item_type=record.item_type.value,
        state=record.state.value,
        zone=str(record.zone or ""),
        parents=tuple(int(uid) for uid in record.parents),
        source=str(record.source or ""),
        destination=str(record.destination or ""),
        process_stage=str(record.process_stage or ""),
        history=tuple(record.history))


def build_operation_snapshot(
        instance: OperationInstance) -> OperationSnapshot:
    """工序实例 → 只读快照; 证据字典复制, 避免运行期继续写入."""
    return OperationSnapshot(
        instance_id=instance.instance_id,
        template_id=instance.template_id,
        kind=instance.kind,
        uid=int(instance.uid),
        state=instance.state.value,
        task_id=str(instance.task_id or ""),
        run_id=str(instance.run_id or ""),
        recipe_id=str(instance.recipe_id or ""),
        recipe_version=str(instance.recipe_version or ""),
        entry_id=str(instance.entry_id or ""),
        selected_route=str(instance.selected_route or ""),
        device=str(instance.device or ""),
        selected_device_id=str(instance.selected_device_id or ""),
        phase=str(instance.phase or ""),
        priority=int(instance.priority),
        attempts=int(instance.attempts),
        sequence=int(instance.sequence),
        transport=bool(instance.transport),
        upgraded=bool(instance.upgraded),
        created_sim_time=float(instance.created_sim_time),
        started_sim_time=(None if instance.started_sim_time is None
                          else float(instance.started_sim_time)),
        finished_sim_time=(None if instance.finished_sim_time is None
                           else float(instance.finished_sim_time)),
        committed_sim_time=(None if instance.committed_sim_time is None
                            else float(instance.committed_sim_time)),
        waiting_since=(None if instance.waiting_since is None
                       else float(instance.waiting_since)),
        blocked_since=(None if instance.blocked_since is None
                       else float(instance.blocked_since)),
        failure_reason=str(instance.failure_reason or ""),
        input_uids=tuple(int(uid) for uid in instance.input_uids),
        output_uids=tuple(int(uid) for uid in instance.output_uids),
        evidence=dict(instance.evidence or {}))


def build_genealogy_edges(
        join_history: Iterable[Mapping[str, Any]],
        operations: Iterable[OperationSnapshot], *,
        join_operation_id: str = "") -> tuple[GenealogyEdge, ...]:
    """合流历史 → 谱系边, 并解析产出该成品的工序实例.

    优先级与旧记录实现一致: 先找模板等于 ``join_operation_id`` 且输出
    包含子 UID 的实例, 找不到再回退到首个输出该 UID 的实例.
    """
    rows = tuple(operations)
    by_output_uid: dict[int, str] = {}
    for operation in rows:
        for uid in operation.output_uids:
            by_output_uid.setdefault(int(uid), operation.instance_id)
    edges: list[GenealogyEdge] = []
    for row in join_history:
        child = int(row["final_uid"])
        parents = (int(row["semi_uid"]), int(row["part_uid"]))
        operation_instance_id = ""
        for operation in rows:
            if child in [int(uid) for uid in operation.output_uids] and (
                    not join_operation_id
                    or operation.template_id == join_operation_id):
                operation_instance_id = operation.instance_id
                break
        if not operation_instance_id:
            operation_instance_id = by_output_uid.get(child, "")
        edges.append(GenealogyEdge(
            child_uid=child,
            parent_uids=parents,
            operation_instance_id=operation_instance_id,
            event_kind="JOIN",
            pair_key=str(row.get("pair_key") or ""),
            sim_time=float(row.get("sim_time") or 0.0)))
    return tuple(edges)


def build_run_snapshot(
        coordinator: "RunCoordinator",
        summary: Optional[Mapping[str, Any]] = None, *,
        run_id: str = "") -> RunSnapshot:
    """读取协调器最终状态并组装一次运行的只读快照.

    必须在 ``recorder.finish()`` 与 ``runtime.destroy()`` 之前调用; 本函数只读,
    不改变运行状态. ``summary`` 记录调用时点的最终摘要, 后续追加字段应重新构造.
    """
    operations = tuple(build_operation_snapshot(instance)
                       for instance in coordinator.op_runtime.instances())
    materials = tuple(build_material_snapshot(record)
                      for record in coordinator.flow.all())
    devices = tuple(
        build_device_snapshot(device)
        for device in getattr(coordinator.catalog, "devices", ()) or ())
    task_to_instance = {row.task_id: row.instance_id
                        for row in operations if row.task_id}
    try:
        join_operation_id = coordinator.recipe.join_operation_id or ""
    except Exception:
        join_operation_id = ""
    genealogy = build_genealogy_edges(
        coordinator.flow.join_history, operations,
        join_operation_id=join_operation_id)
    resource_events = tuple(
        ResourceEventSnapshot(
            sim_time=float(event.sim_time),
            action=event.action,
            resource=event.resource,
            owner=event.owner,
            task_id=str(event.task_id or ""),
            holder=str(event.holder or ""),
            reason=str(event.reason or ""),
            instance_id=task_to_instance.get(str(event.task_id or "")))
        for event in coordinator.resources.events)
    run_events = tuple(
        [_run_event_from_mapping(event, task_to_instance)
         for event in coordinator.events]
        + [_run_event_from_mapping(event.as_dict(), task_to_instance)
           for event in coordinator.flow.events])
    return RunSnapshot(
        run_id=str(run_id or ""),
        catalog_version=str(
            getattr(coordinator.catalog, "version", "") or ""),
        operations=operations,
        materials=materials,
        genealogy=genealogy,
        resource_events=resource_events,
        run_events=run_events,
        devices=devices,
        summary=dict(summary or {}))


def build_run_snapshot_or_none(
        coordinator: Optional["RunCoordinator"],
        summary: Optional[Mapping[str, Any]] = None, *,
        run_id: str = "") -> Optional[RunSnapshot]:
    """runner 便捷入口; 协调器尚未创建时返回 None, 保留失败写库语义."""
    if coordinator is None:
        return None
    return build_run_snapshot(coordinator, summary, run_id=run_id)


def finish_run_record(
        recorder: RunRecorderPort,
        coordinator: Optional["RunCoordinator"],
        summary: Optional[Mapping[str, Any]] = None, *,
        error: str = "", status: str = "") -> RecordResult:
    """组装快照后调用 ``recorder.finish``; 保持“写库失败不抛出”语义.

    快照 mapper 本身失败时仍写一条 FAILED 终态, 避免运行记录停留在
    RUNNING; 原始错误与 mapper 错误一起保留在 ``failure_reason``.
    """
    try:
        snapshot = build_run_snapshot_or_none(
            coordinator, summary, run_id=str(getattr(recorder, "run_id", "")))
    except Exception as exc:
        mapper_error = f"{type(exc).__name__}: {exc}"
        combined = (f"{error}; {mapper_error}" if error else mapper_error)
        return recorder.finish(None, summary, error=combined, status=status)
    return recorder.finish(snapshot, summary, error=error, status=status)


def _run_event_from_mapping(
        event: Mapping[str, Any],
        task_to_instance: Mapping[str, str]) -> RunEventSnapshot:
    task_id = str(event.get("task_id") or "")
    uid = event.get("uid")
    return RunEventSnapshot(
        sim_time=float(event.get("sim_time") or 0.0),
        kind=str(event.get("kind") or ""),
        task_id=task_id,
        uid=(None if uid is None else int(uid)),
        item_type=str(event.get("item_type") or ""),
        zone=str(event.get("zone") or ""),
        source=str(event.get("source") or ""),
        destination=str(event.get("destination") or ""),
        device=str(event.get("device") or ""),
        evidence_id=str(event.get("evidence_id") or ""),
        instance_id=task_to_instance.get(task_id),
        detail=dict(event.get("detail") or {}))


__all__ = [
    "build_device_snapshot",
    "build_genealogy_edges",
    "build_material_snapshot",
    "build_operation_snapshot",
    "build_run_snapshot",
    "build_run_snapshot_or_none",
    "finish_run_record",
]