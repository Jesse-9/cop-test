"""阶段 4: 纯调度策略的候选筛选、排序与确定性 (不需要 CoppeliaSim).

覆盖 06-22 §能力匹配模型与 `docs/implementation/plans/production-flow/v1-stage-04-capability-scheduling-implementation.md` WP1/WP2:
- recipe allowlist、静态能力/绑定、物料/区域前提与未验收几何组合的拒绝原因;
- 业务优先级 → 等待时间 → ready 时间 → 稳定实例 ID 的排序;
- 输入顺序变化不改变决策; 决策只含可 JSON 序列化数据;
- 默认 recipe 的每个工序都能解释当前固定设备为何可行.
"""

from __future__ import annotations

import json

from flexible_factory.domain.default_process import default_catalog
from flexible_factory.domain.scheduling import (DEVICE_STATE_AVAILABLE,
                                                DEVICE_STATE_FAULTED,
                                                DeviceState, DeviceStateError,
                                                DeviceStateRegistry,
                                                DeviceView, MaterialView,
                                                OperationView,
                                                SchedulingSnapshot,
                                                plan_ready)
from flexible_factory.simulation.device_binding import device_bindings

CATALOG = default_catalog()


def _available_states(devices, sim_time: float = 0.0) -> dict:
    return {
        device.device_id: DeviceState(
            device_id=device.device_id, state=DEVICE_STATE_AVAILABLE,
            source="static_catalog", observed_sim_time=sim_time)
        for device in devices}


# ═══════════════════════════════════════════════════════════════
# 快照构造
# ═══════════════════════════════════════════════════════════════

def _arm(device_id: str, *, capabilities=("pick",), resources=(),
         zones=(), bound: bool = True) -> DeviceView:
    return DeviceView(
        device_id=device_id, kind="arm", capabilities=tuple(capabilities),
        resources=tuple(resources), zones=tuple(zones), bound=bound)


def _op(instance_id: str, *, candidates=("arm_A",), capability="pick",
        uid: int = 1, item_type: str = "RAW_A", zone: str = "line_s1a",
        destination: str = "handoff_ac", priority: int = 1,
        ready: float = 0.0, executor_kind: str = "arm",
        resources=(), template_id: str = "op") -> OperationView:
    return OperationView(
        instance_id=instance_id, task_id=f"task_{instance_id}",
        template_id=template_id, kind=template_id, uid=uid,
        executor_kind=executor_kind, capability=capability,
        candidate_device_ids=tuple(candidates), priority=priority,
        ready_sim_time=ready, input_zones=(zone,),
        input_item_types=(item_type,), destination_zone=destination,
        required_resources=tuple(resources), source_kind="conveyor",
        sink_kind="station")


def _snapshot(operations, devices, *, materials=None, free=None,
              owners=None, busy=None, verified=(), agv_at="A",
              settled=True, sim_time=0.0, vehicle_at=None,
              vehicle_settled=None, states=None,
              trusted_sources=None) -> SchedulingSnapshot:
    devices = tuple(devices)
    if states is None:
        states = _available_states(devices, sim_time)
    kwargs = {}
    if trusted_sources is not None:
        kwargs["trusted_device_state_sources"] = frozenset(trusted_sources)
    return SchedulingSnapshot(
        sim_time=sim_time, operations=tuple(operations),
        devices=devices,
        materials=tuple(materials if materials is not None else [
            MaterialView(1, "RAW_A", "line_s1a")]),
        free_zones=dict(free if free is not None else
                        {"handoff_ac": True}),
        resource_owners=dict(owners or {}),
        busy_devices=dict(busy or {}),
        device_states=dict(states),
        verified_pairs=frozenset(verified),
        agv_at_dock=agv_at, agv_dock_settled=settled,
        vehicle_at_dock=dict(vehicle_at or {}),
        vehicle_dock_settled=dict(vehicle_settled or {}),
        **kwargs)


def _decision(result, instance_id: str):
    return next(row for row in result.decisions
                if row.operation_instance_id == instance_id)


# ═══════════════════════════════════════════════════════════════
# 候选筛选
# ═══════════════════════════════════════════════════════════════

def test_capability_mismatch_rejects_candidate_and_selects_verified_alt():
    operations = [_op("run:1:op", candidates=("arm_A", "arm_B"))]
    devices = [
        _arm("arm_A", capabilities=("other",)),
        _arm("arm_B", capabilities=("pick",), resources=("arm_B",),
             zones=("line_s1a", "handoff_ac")),
    ]
    # 非基线设备未登记动态几何验收时不得顶替.
    result = plan_ready(_snapshot(operations, devices))
    decision = _decision(result, "run:1:op")
    assert decision.selected_device_id == ""
    assert decision.defer_reason == "NO_FEASIBLE_CANDIDATE"
    reasons = {row.device_id: row.reasons for row in decision.candidates}
    assert any("CAPABILITY_MISMATCH" in reason
               for reason in reasons["arm_A"])
    assert "DYNAMIC_GEOMETRY_NOT_VERIFIED" in reasons["arm_B"]

    result = plan_ready(_snapshot(
        operations, devices, verified={("arm_B", "op")}))
    decision = _decision(result, "run:1:op")
    assert decision.selected_device_id == "arm_B"
    assert not decision.defer_reason


def test_allowlist_and_unbound_device_are_rejected():
    operations = [_op("run:1:op", candidates=("arm_B",))]
    devices = [_arm("arm_B", resources=("arm_B",), bound=False,
                    zones=("line_s1a", "handoff_ac"))]
    decision = _decision(plan_ready(_snapshot(operations, devices)),
                         "run:1:op")
    assert decision.candidates[0].reasons == ("DEVICE_NOT_BOUND",)


def test_unknown_device_and_empty_candidates_defer():
    operation = _op("run:1:op", candidates=("arm_missing",))
    decision = _decision(plan_ready(_snapshot([operation], [])), "run:1:op")
    assert decision.candidates[0].reasons == ("UNKNOWN_DEVICE",)
    assert decision.selected_device_id == ""

    empty = _op("run:2:op", candidates=())
    decision = _decision(plan_ready(_snapshot([empty], [])), "run:2:op")
    assert decision.defer_reason == "NO_FEASIBLE_CANDIDATE"
    assert decision.candidates[0].reasons == ("NO_CANDIDATE_DEVICE",)


def test_material_and_destination_preconditions_reject():
    devices = [_arm("arm_A", resources=("arm_A",),
                    zones=("line_s1a", "handoff_ac"))]
    operation = _op("run:1:op", resources=("arm_A",))

    missing = _decision(plan_ready(_snapshot(
        [operation], devices, materials=[])), "run:1:op")
    assert "MATERIAL_MISSING" in missing.candidates[0].reasons

    wrong_zone = _decision(plan_ready(_snapshot(
        [operation], devices,
        materials=[MaterialView(1, "RAW_A", "line_s1b")])), "run:1:op")
    assert any("ZONE_MISMATCH" in reason
               for reason in wrong_zone.candidates[0].reasons)

    occupied = _decision(plan_ready(_snapshot(
        [operation], devices, free={"handoff_ac": False})), "run:1:op")
    assert "DEST_ZONE_OCCUPIED: handoff_ac" in \
        occupied.candidates[0].reasons


def test_agv_transport_ignores_same_zone_destination_capacity():
    operation = OperationView(
        instance_id="run:1:move", template_id="transport_BA",
        kind="transport", uid=2, executor_kind="agv", capability="agv",
        candidate_device_ids=("agv_1",), input_zones=("agv",),
        input_item_types=("SEMI_AB",), destination_zone="agv",
        source_kind="agv", sink_kind="agv", route_origin_dock="B",
        route_destination_dock="A")
    device = DeviceView(
        device_id="agv_1", kind="agv", capabilities=("agv",),
        resources=("agv_lane_west", "dock_A", "dock_B"), zones=("agv",))
    result = plan_ready(_snapshot(
        [operation], [device], agv_at="B",
        materials=[MaterialView(2, "SEMI_AB", "agv")],
        free={"agv": False}))
    decision = _decision(result, "run:1:move")
    assert decision.selected_device_id == "agv_1"
    assert decision.candidates[0].reasons == ()


def test_device_state_fault_blocks_dispatch_until_available():
    operation = _op("run:1:op", resources=("arm_A",))
    device = _arm("arm_A", resources=("arm_A",),
                  zones=("line_s1a", "handoff_ac"))
    faulted = {"arm_A": DeviceState(
        device_id="arm_A", state=DEVICE_STATE_FAULTED,
        source="fault_injection", observed_sim_time=0.0,
        reason="focused fault", evidence={"case": "unit"})}

    decision = _decision(plan_ready(_snapshot(
        [operation], [device], states=faulted)), "run:1:op")
    assert decision.selected_device_id == ""
    assert any(reason.startswith("DEVICE_STATE_FAULTED")
               for reason in decision.candidates[0].reasons)
    assert decision.candidates[0].conditions == ()

    # 可接单 -> 故障/停用 -> 可接单: 恢复 AVAILABLE 后重新派工.
    recovered = {"arm_A": DeviceState(
        device_id="arm_A", state=DEVICE_STATE_AVAILABLE,
        source="operator", observed_sim_time=5.0)}
    decision = _decision(plan_ready(_snapshot(
        [operation], [device], states=recovered, sim_time=5.0)),
        "run:1:op")
    assert decision.selected_device_id == "arm_A"
    assert decision.candidates[0].reasons == ()


def test_unknown_expired_or_untrusted_state_blocks_dispatch():
    operation = _op("run:1:op", resources=("arm_A",))
    device = _arm("arm_A", resources=("arm_A",),
                  zones=("line_s1a", "handoff_ac"))

    unknown = _decision(plan_ready(_snapshot(
        [operation], [device], states={})), "run:1:op")
    assert unknown.candidates[0].reasons == ("DEVICE_STATE_UNKNOWN",)

    expired_state = {"arm_A": DeviceState(
        device_id="arm_A", state=DEVICE_STATE_AVAILABLE,
        source="fault_injection", observed_sim_time=0.0,
        valid_until=5.0)}
    expired = _decision(plan_ready(_snapshot(
        [operation], [device], states=expired_state, sim_time=10.0)),
        "run:1:op")
    assert any(reason.startswith("DEVICE_STATE_EXPIRED")
               for reason in expired.candidates[0].reasons)

    untrusted_state = {"arm_A": DeviceState(
        device_id="arm_A", state=DEVICE_STATE_AVAILABLE,
        source="unregistered_feed", observed_sim_time=0.0)}
    untrusted = _decision(plan_ready(_snapshot(
        [operation], [device], states=untrusted_state)), "run:1:op")
    assert any(reason.startswith("DEVICE_STATE_SOURCE_UNTRUSTED")
               for reason in untrusted.candidates[0].reasons)


def test_device_state_registry_records_evidence_and_rejects_older_updates():
    registry = DeviceStateRegistry()
    first = registry.set_state(
        "cart_2", DEVICE_STATE_AVAILABLE, source="operator",
        sim_time=1.0, reason="checked", evidence={"check": "visual"})
    second = registry.set_state(
        "cart_2", DEVICE_STATE_FAULTED, source="fault_injection",
        sim_time=2.0, reason="drive fault")
    assert first.available and not second.available
    assert registry.state("cart_2") == second
    assert len(registry.as_dict()["history"]) == 2
    assert registry.as_dict()["history"][0]["evidence"] == {"check": "visual"}
    try:
        registry.set_state(
            "cart_2", DEVICE_STATE_AVAILABLE, source="operator",
            sim_time=1.5)
    except DeviceStateError as exc:
        assert "早于当前记录" in str(exc)
    else:  # pragma: no cover - 失败路径必须显式拒绝
        raise AssertionError("过期状态更新未被拒绝")

    try:
        registry.set_state(
            "cart_2", "BUSY", source="operator", sim_time=3.0)
    except DeviceStateError as exc:
        assert "BUSY" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("BUSY 不应写成设备状态")


def test_faulted_fixed_vehicle_falls_back_to_recipe_alternative():
    operation = OperationView(
        instance_id="run:1:move", template_id="transport_DE",
        kind="transport_de", uid=2, executor_kind="agv",
        capability="agv_transport",
        candidate_device_ids=("agv_1", "cart_2"),
        input_zones=("agv",), input_item_types=("PART_DE",),
        destination_zone="agv", source_kind="agv", sink_kind="agv",
        route_origin_dock="D", route_destination_dock="E",
        vehicle_id="cart_2")
    devices = [
        DeviceView(device_id="agv_1", kind="agv",
                   capabilities=("agv_transport",),
                   resources=("agv_lane_west", "dock_D", "dock_E"),
                   zones=("agv",)),
        DeviceView(device_id="cart_2", kind="agv",
                   capabilities=("agv_transport",),
                   resources=("agv_lane_east", "dock_D", "dock_E"),
                   zones=("agv",)),
    ]
    states = {
        "agv_1": DeviceState("agv_1", DEVICE_STATE_AVAILABLE,
                             "static_catalog", 0.0),
        "cart_2": DeviceState("cart_2", DEVICE_STATE_FAULTED,
                              "fault_injection", 0.0,
                              reason="cart_2 unavailable"),
    }
    # cart_2 停在 E, agv_1 停在 D: 条件必须按当前候选设备查询, 不能沿用
    # vehicle_id=cart_2 的停靠事实.
    result = plan_ready(_snapshot(
        [operation], devices, states=states,
        materials=[MaterialView(2, "PART_DE", "agv")],
        free={"agv": False},
        vehicle_at={"agv_1": "D", "cart_2": "E"},
        vehicle_settled={"agv_1": True, "cart_2": True},
        verified={("cart_2", "transport_DE")}))
    decision = _decision(result, "run:1:move")
    assert decision.selected_device_id == "agv_1"
    assert decision.candidates[0].accepted
    assert not decision.candidates[0].conditions
    assert decision.candidates[1].device_id == "cart_2"
    assert any(reason.startswith("DEVICE_STATE_FAULTED")
               for reason in decision.candidates[1].reasons)


def test_busy_condition_is_derived_and_does_not_become_a_device_state():
    operation = _op("run:1:op", resources=("arm_A",))
    device = _arm("arm_A", resources=("arm_A",),
                  zones=("line_s1a", "handoff_ac"))
    result = plan_ready(_snapshot(
        [operation], [device],
        busy={"arm_A": "execution/arm_A#1"}))
    decision = _decision(result, "run:1:op")
    assert decision.selected_device_id == "arm_A"
    assert any(condition.startswith("DEVICE_BUSY")
               for condition in decision.candidates[0].conditions)


def test_vehicle_dock_conditions_use_assigned_vehicle_state():
    """双车下 transport_DE 的条件应读 cart_2 状态, 不沿用 agv_1."""
    operation = OperationView(
        instance_id="run:1:move", template_id="transport_DE",
        kind="transport_de", uid=2, executor_kind="agv",
        capability="agv_transport", candidate_device_ids=("cart_2",),
        input_zones=("agv",), input_item_types=("RAW_D",),
        destination_zone="agv", source_kind="conveyor", sink_kind="conveyor",
        route_origin_dock="D", route_destination_dock="E",
        vehicle_id="cart_2")
    device = DeviceView(
        device_id="cart_2", kind="agv", capabilities=("agv_transport",),
        resources=("agv_lane_east", "dock_D", "dock_E"), zones=("agv",))
    result = plan_ready(_snapshot(
        [operation], [device],
        materials=[MaterialView(2, "RAW_D", "agv")],
        agv_at="A", settled=True,
        vehicle_at={"agv_1": "A", "cart_2": "E"},
        vehicle_settled={"agv_1": True, "cart_2": True}))
    decision = _decision(result, "run:1:move")
    assert decision.selected_device_id == "cart_2"
    assert any(condition.startswith(
        "AGV_NOT_AT_DOCK: expected D actual E")
        for condition in decision.candidates[0].conditions)

    # 车辆回到 D 且停稳后条件消失.
    result = plan_ready(_snapshot(
        [operation], [device],
        materials=[MaterialView(2, "RAW_D", "agv")],
        vehicle_at={"cart_2": "D"},
        vehicle_settled={"cart_2": True}))
    decision = _decision(result, "run:1:move")
    assert not any("AGV_NOT_AT_DOCK" in condition
                   for condition in decision.candidates[0].conditions)
    assert not any("AGV_DOCK_NOT_SETTLED" in condition
                   for condition in decision.candidates[0].conditions)


# ═══════════════════════════════════════════════════════════════
# 占用偏好与排序确定性
# ═══════════════════════════════════════════════════════════════

def test_idle_alternative_is_preferred_but_busy_device_still_selected():
    operation = _op("run:1:op", candidates=("arm_A", "arm_B"))
    devices = [
        _arm("arm_A", resources=("arm_A",), zones=("line_s1a",
                                                  "handoff_ac")),
        _arm("arm_B", resources=("arm_B",), zones=("line_s1a",
                                                  "handoff_ac")),
    ]
    verified = {("arm_B", "op")}

    result = plan_ready(_snapshot(
        [operation], devices, busy={"arm_A": "execution/arm_A#1"},
        verified=verified))
    decision = _decision(result, "run:1:op")
    assert decision.selected_device_id == "arm_B"

    # 全部忙时不放弃派工: 选择排序第一的候选并记录等待条件.
    result = plan_ready(_snapshot(
        [operation], devices,
        busy={"arm_A": "execution/arm_A#1",
              "arm_B": "execution/arm_B#1"},
        verified=verified))
    decision = _decision(result, "run:1:op")
    assert decision.selected_device_id == "arm_A"
    assert any(reason.startswith("DEVICE_BUSY")
               for reason in decision.candidates[0].conditions)


def test_input_order_does_not_change_decisions():
    devices = [
        _arm("arm_A", resources=("arm_A",),
             zones=("line_s1a", "handoff_ac")),
        _arm("arm_B", resources=("arm_B",),
             zones=("line_s1b", "handoff_ac")),
    ]
    first = _op("run:1:a", candidates=("arm_A",), zone="line_s1a",
                priority=1, ready=0.0)
    second = _op("run:2:b", candidates=("arm_B",), zone="line_s1b",
                 priority=0, ready=5.0)
    third = _op("run:3:c", candidates=("arm_A",), zone="line_s1a",
                priority=1, ready=2.0)
    materials = [MaterialView(1, "RAW_A", "line_s1a"),
                 MaterialView(2, "RAW_A", "line_s1b"),
                 MaterialView(3, "RAW_A", "line_s1a")]

    forward = plan_ready(_snapshot(
        [first, second, third], devices, materials=materials,
        sim_time=10.0))
    backward = plan_ready(_snapshot(
        [third, first, second], devices, materials=materials,
        sim_time=10.0))
    assert forward.as_dict() == backward.as_dict()
    # 优先级 0 先; 同优先级下等待更久的 run:1 先于 run:3.
    assert [row.operation_instance_id for row in forward.decisions] == [
        "run:2:b", "run:1:a", "run:3:c"]


def test_decision_is_json_serializable():
    operation = _op("run:1:op", resources=("arm_A",))
    device = _arm("arm_A", resources=("arm_A",),
                  zones=("line_s1a", "handoff_ac"))
    payload = plan_ready(_snapshot([operation], [device])).as_dict()
    text = json.dumps(payload, sort_keys=True)
    assert "v1_scheduler_" in text
    assert payload["decisions"][0]["selected_device_id"] == "arm_A"
    # 未建模维度显式标注, 不静默当作通过.
    assert payload["decisions"][0]["not_modeled"] == [
        "device_health_detail", "tool_payload", "pose_envelope"]


# ═══════════════════════════════════════════════════════════════
# 默认 recipe: 每个工序的固定设备都可解释
# ═══════════════════════════════════════════════════════════════

def _catalog_operation_view(operation, uid: int) -> OperationView:
    return OperationView(
        instance_id=f"run0001:{uid}:{operation.id}",
        task_id=f"{operation.kind}_uid{uid}", template_id=operation.id,
        kind=operation.kind, uid=uid, executor_kind=operation.executor_kind,
        capability=operation.capability,
        candidate_device_ids=tuple(operation.candidate_devices),
        priority=int(operation.priority),
        input_zones=tuple(port.zone for port in operation.inputs),
        input_item_types=tuple(port.item_type.value
                               for port in operation.inputs),
        destination_zone=(operation.output.zone
                          if operation.output else ""),
        source_kind=operation.source_kind, sink_kind=operation.sink_kind,
        dock=operation.dock,
        route_origin_dock=operation.route_origin_dock,
        route_destination_dock=operation.route_destination_dock,
        required_resources=tuple(operation.resources))


def test_every_default_operation_explains_its_fixed_device():
    devices = []
    for binding in device_bindings():
        spec = CATALOG.device(binding.device_id)
        devices.append(DeviceView(
            device_id=binding.device_id, kind=binding.kind,
            capabilities=tuple(spec.capabilities),
            resources=tuple(binding.resources), zones=tuple(binding.zones),
            default_line_id=binding.default_line_id, bound=True))

    operations = []
    for index, operation in enumerate(CATALOG.recipe(
            "mixed_line_v1").operations, start=1):
        operations.append(_catalog_operation_view(operation, index))
    materials = []
    for index, operation in enumerate(
            CATALOG.recipe("mixed_line_v1").operations, start=1):
        port = operation.inputs[0]
        materials.append(MaterialView(index, port.item_type.value,
                                      port.zone))
    snapshot = SchedulingSnapshot(
        sim_time=0.0, operations=tuple(operations),
        devices=tuple(devices), materials=tuple(materials),
        device_states=_available_states(devices),
        free_zones={zone: True for zone in (
            "handoff_ac", "line_ce", "buffer_e_c", "buffer_e_d", "agv",
            "output_e")},
        agv_at_dock="B", agv_dock_settled=True)

    result = plan_ready(snapshot)
    assert len(result.decisions) == len(operations)
    for decision in result.decisions:
        assert decision.selected_device_id == \
            decision.candidates[0].device_id, decision.operation_instance_id
        assert decision.candidates[0].accepted, \
            (decision.operation_instance_id, decision.candidates[0].reasons)
        assert decision.policy_version.startswith("v1_scheduler_")
