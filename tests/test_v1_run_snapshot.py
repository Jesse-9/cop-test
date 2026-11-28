"""应用层运行快照 mapper 与端口 DTO 的 focused 测试 (不需要 CoppeliaSim).

覆盖应用编排模块边界规划 WP1:

- ``MaterialSnapshot``/``OperationSnapshot`` 只冻结事实, 不保留可变记录引用;
- 谱系边的工序归属按旧记录语义解析 (join 模板优先, 否则首个输出实例);
- 事件合并顺序保持协调器事件在前、物料事件在后;
- 空运行、mapper 失败和跨 run_id 快照均有明确语义.
"""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace

import pytest

from flexible_factory.application.ports import (RUN_SNAPSHOT_VERSION,
                                                RunSnapshot)
from flexible_factory.application.run_snapshot import (
    build_genealogy_edges, build_material_snapshot, build_operation_snapshot,
    build_run_snapshot, build_run_snapshot_or_none, finish_run_record)
from flexible_factory.domain.materials import ItemType, MaterialRegistry
from flexible_factory.domain.operation_runtime import (OperationInstance,
                                                       TaskStatus)
from flexible_factory.domain.process_model import DeviceSpec
from flexible_factory.domain.resources import ResourceTable


def _instance(instance_id: str = "run_1:1:op_A", *, template_id: str = "op_A",
              kind: str = "arm_pick", uid: int = 1,
              task_id: str = "task_1", run_id: str = "run_1",
              output_uids: tuple[int, ...] = (1,),
              input_uids: tuple[int, ...] = (1,),
              selected_device_id: str = "arm_A",
              candidate_device_ids: tuple[str, ...] = ("arm_A",),
              dispatched: bool = True,
              evidence: dict | None = None) -> OperationInstance:
    return OperationInstance(
        instance_id=instance_id, template_id=template_id, kind=kind,
        uid=uid, source="line_s1a", destination="handoff_ac",
        task_id=task_id, run_id=run_id, recipe_id="recipe_v1",
        recipe_version="1", entry_id="s1a",
        selected_route="housing_direct", device="arm_A",
        capability="pick", selected_device_id=selected_device_id,
        candidate_device_ids=list(candidate_device_ids), sequence=2,
        dispatched=dispatched, state=TaskStatus.DONE, phase="DONE",
        priority=3, attempts=1, created_sim_time=0.1,
        started_sim_time=0.2, finished_sim_time=1.2,
        committed_sim_time=1.3, waiting_since=0.15, blocked_since=0.16,
        failure_reason="", input_uids=list(input_uids),
        output_uids=list(output_uids), transport=False, upgraded=True,
        evidence=dict(evidence or {"phase": "PICK"}))


def _coordinator(*, operations=(), materials=None, resources=None,
                 events=(), join_history=(), join_operation_id="kit_join",
                 version="v1_process_test"):
    registry = materials or MaterialRegistry()
    registry.join_history.extend(join_history)
    table = resources or ResourceTable()
    return SimpleNamespace(
        op_runtime=SimpleNamespace(instances=lambda: list(operations)),
        flow=registry,
        resources=table,
        events=list(events),
        catalog=SimpleNamespace(version=version),
        recipe=SimpleNamespace(join_operation_id=join_operation_id))


class _FakeRecorder:
    """RunRecorderPort 的最小 fake; 只记录调用参数."""

    def __init__(self, run_id: str = "run_fake", *, ok: bool = True):
        self.run_id = run_id
        self.ok = ok
        self.calls = []

    @property
    def result(self):
        return None

    def start(self, *, sim_time=None):
        return {"ok": True, "run_id": self.run_id}

    def finish(self, snapshot=None, summary=None, *, error="", status=""):
        self.calls.append((snapshot, summary, error, status))
        return {"ok": self.ok, "error": error, "status": "FAILED"}


# ═══════════════════════════════════════════════════════════════
# 物料 / 工序快照
# ═══════════════════════════════════════════════════════════════

def test_material_snapshot_freezes_history_and_times():
    registry = MaterialRegistry()
    registry.register(1, ItemType.RAW_A, "mat_1", source="s1a",
                      destination="handoff_ac", sim_time=0.0)
    registry.process(1, "A", 0.5)
    record = registry.by_uid(1)
    snapshot = build_material_snapshot(record)

    assert snapshot.uid == 1
    assert snapshot.alias == "mat_1"
    assert snapshot.item_type == record.item_type.value
    assert snapshot.state == record.state.value
    assert snapshot.source == "s1a"
    assert snapshot.destination == "handoff_ac"
    assert snapshot.process_stage == "A"
    assert snapshot.parents == ()
    assert snapshot.created_sim_time == pytest.approx(0.0)
    assert snapshot.last_event_sim_time == pytest.approx(0.5)

    # 快照是冻结数据: 原记录后续变化不回流, 也不能原地修改.
    registry.occupy(1, "handoff_ac", 0.9)
    assert registry.by_uid(1).zone == "handoff_ac"
    assert snapshot.last_event_sim_time == pytest.approx(0.5)
    with pytest.raises(dataclasses.FrozenInstanceError):
        snapshot.uid = 2


def test_operation_snapshot_copies_evidence_and_matches_columns():
    instance = _instance()
    snapshot = build_operation_snapshot(instance)

    assert snapshot.instance_id == "run_1:1:op_A"
    assert snapshot.template_id == "op_A"
    assert snapshot.kind == "arm_pick"
    assert snapshot.uid == 1
    assert snapshot.state == "DONE"
    assert snapshot.task_id == "task_1"
    assert snapshot.run_id == "run_1"
    assert snapshot.recipe_id == "recipe_v1"
    assert snapshot.selected_route == "housing_direct"
    assert snapshot.selected_device_id == "arm_A"
    assert snapshot.device == "arm_A"
    assert snapshot.priority == 3
    assert snapshot.sequence == 2
    assert snapshot.attempts == 1
    assert snapshot.upgraded is True
    assert snapshot.created_sim_time == pytest.approx(0.1)
    assert snapshot.started_sim_time == pytest.approx(0.2)
    assert snapshot.finished_sim_time == pytest.approx(1.2)
    assert snapshot.committed_sim_time == pytest.approx(1.3)
    assert snapshot.waiting_since == pytest.approx(0.15)
    assert snapshot.blocked_since == pytest.approx(0.16)
    assert snapshot.input_uids == (1,)
    assert snapshot.output_uids == (1,)
    assert snapshot.evidence == {"phase": "PICK"}

    instance.evidence["phase"] = "PLACE"
    assert snapshot.evidence == {"phase": "PICK"}


def test_genealogy_edge_prefers_join_template_then_fallback():
    pick = _instance(instance_id="pick_1", template_id="op_A",
                     task_id="task_pick", output_uids=(1,))
    join = _instance(instance_id="join_1", template_id="kit_join",
                     task_id="task_join", uid=3, output_uids=(3,))
    history = [{"sim_time": 4.0, "pair_key": "1+2", "semi_uid": 1,
                "part_uid": 2, "final_uid": 3}]

    edges = build_genealogy_edges(history, [pick, join],
                                  join_operation_id="kit_join")
    assert len(edges) == 1
    assert edges[0].child_uid == 3
    assert edges[0].parent_uids == (1, 2)
    assert edges[0].pair_key == "1+2"
    assert edges[0].sim_time == pytest.approx(4.0)
    assert edges[0].event_kind == "JOIN"
    assert edges[0].operation_instance_id == "join_1"

    fallback = build_genealogy_edges(
        history, [pick, join], join_operation_id="missing_join")
    assert fallback[0].operation_instance_id == "join_1"


def test_run_snapshot_includes_device_catalog():
    coordinator = _coordinator()
    coordinator.catalog = SimpleNamespace(
        version="v1_process_test",
        devices=(DeviceSpec(id="arm_A", kind="arm",
                            capabilities=("robotic_pick_place",),
                            resources=("arm_A",),
                            default_line_id="line_s1a"),
                 DeviceSpec(id="agv_1", kind="agv",
                            capabilities=("agv_transport",))))
    snapshot = build_run_snapshot(coordinator, {"sim_time": 0.0},
                                  run_id="run_devices")
    assert [row.device_id for row in snapshot.devices] == [
        "arm_A", "agv_1"]
    arm, agv = snapshot.devices
    assert arm.device_type == "arm"
    assert arm.capabilities == ("robotic_pick_place",)
    assert arm.resources == ("arm_A",)
    assert arm.default_line_id == "line_s1a"
    assert agv.device_type == "agv"
    assert agv.physical is True


# ═══════════════════════════════════════════════════════════════
# 运行快照
# ═══════════════════════════════════════════════════════════════

def test_empty_run_snapshot_is_valid_and_versioned():
    coordinator = _coordinator()
    summary = {"sim_time": 0.0, "acceptance": {"ok": False}}

    snapshot = build_run_snapshot(coordinator, summary, run_id="run_empty")

    assert isinstance(snapshot, RunSnapshot)
    assert snapshot.run_id == "run_empty"
    assert snapshot.catalog_version == "v1_process_test"
    assert snapshot.operations == ()
    assert snapshot.materials == ()
    assert snapshot.genealogy == ()
    assert snapshot.resource_events == ()
    assert snapshot.run_events == ()
    assert snapshot.summary == summary
    assert snapshot.module_id == "h-application"
    assert snapshot.module_name == "application"
    assert snapshot.legacy_phase == "stage4"
    assert snapshot.module_naming_version == "v1_module_naming_20261127"
    assert snapshot.snapshot_version == RUN_SNAPSHOT_VERSION
    assert not hasattr(snapshot, "op_runtime")
    assert build_run_snapshot_or_none(None) is None


def test_run_snapshot_merges_events_and_maps_instances():
    registry = MaterialRegistry()
    registry.register(1, ItemType.RAW_A, "mat_1", sim_time=0.0)
    resources = ResourceTable()
    resources.acquire("arm_A", "unit_A/task_1", "task_1", 0.0)
    resources.release("arm_A", "unit_A/task_1", 1.0)
    coordinator = _coordinator(
        operations=[_instance()], materials=registry, resources=resources,
        events=[{"sim_time": 0.5, "kind": "TASK_START", "task_id": "task_1",
                 "uid": 1, "item_type": "RAW_A", "zone": "line_s1a",
                 "source": "", "destination": "", "device": "arm_A",
                 "evidence_id": "ev1", "detail": {"phase": "PICK"}},
                {"sim_time": 2.0, "kind": "TASK_DONE", "task_id": "task_1",
                 "uid": 1, "item_type": "SEMI_AB", "zone": "handoff_ac",
                 "source": "", "destination": "", "device": "arm_A",
                 "evidence_id": "ev2", "detail": {}}])

    snapshot = build_run_snapshot(coordinator, {"sim_time": 2.0},
                                  run_id="run_events")

    assert [event.kind for event in snapshot.run_events] == [
        "TASK_START", "TASK_DONE", "MATERIAL_CREATED"]
    assert snapshot.run_events[0].instance_id == "run_1:1:op_A"
    assert snapshot.run_events[1].instance_id == "run_1:1:op_A"
    assert snapshot.run_events[2].instance_id is None
    assert snapshot.run_events[0].detail == {"phase": "PICK"}
    assert [event.instance_id for event in snapshot.resource_events] == [
        "run_1:1:op_A", "run_1:1:op_A"]
    assert snapshot.resource_events[0].action == "ACQUIRE"
    assert snapshot.resource_events[0].resource == "arm_A"


def test_finish_run_record_passes_snapshot_to_port():
    recorder = _FakeRecorder(run_id="run_ok")
    summary = {"sim_time": 1.0}
    result = finish_run_record(recorder, _coordinator(), summary)

    assert result["ok"] is True
    snapshot, passed_summary, error, status = recorder.calls[0]
    assert isinstance(snapshot, RunSnapshot)
    assert snapshot.run_id == "run_ok"
    assert snapshot.summary == summary
    assert passed_summary is summary
    assert error == "" and status == ""


def test_finish_run_record_marks_failed_when_mapping_raises():
    class _Broken:
        @property
        def op_runtime(self):
            raise RuntimeError("broken runtime")

    recorder = _FakeRecorder(ok=False)
    summary = {"sim_time": 1.0}
    result = finish_run_record(recorder, _Broken(), summary)

    assert result["ok"] is False
    snapshot, passed_summary, error, _status = recorder.calls[0]
    assert snapshot is None
    assert passed_summary is summary
    assert "RuntimeError: broken runtime" in error