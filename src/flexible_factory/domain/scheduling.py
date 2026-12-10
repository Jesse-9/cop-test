"""scheduling.py — 阶段 4 纯调度策略: 候选筛选、排序与设备选择 (06-22).

本模块只做**纯函数决策**: 消费协调器整理的只读快照, 输出可 JSON 序列化的
派工决策. 不导入 CoppeliaSim、场景句柄、执行适配器或
:mod:`flexible_factory.application.coordinator`; 不申请资源、不改工序状态、
不推进仿真.

筛选顺序 (06-22 §能力匹配模型, 由测试固定):

  1. recipe allowlist — 设备必须在该工序的 ``candidate_device_ids`` 中;
  2. 设备状态 — 只有来源可信、未过期的 ``AVAILABLE`` 状态可接单; 未知/
     过期/来源不明/故障/停用都显式拒绝并记录原因. ``BUSY`` 不是可变状态,
     继续由协调器从活动 execution 与资源 owner 派生;
  3. 静态能力 — 执行器类型一致且设备能力包含工序要求;
  4. 场景绑定 — 设备有绑定, 工序资源与物料区域都在绑定覆盖内;
  5. 设备占用 — 活动执行/资源 owner 只读视图; 有替代空闲设备时优先选它,
     全部忙时仍选择排序第一的可用候选, 由协调器排队等待;
  6. 工序/物料前提 — 输入 UID 在期望区域、类型匹配、目标区域容量允许;
  7. 物理可行性 — 非基线设备只有在 ``verified_pairs`` 中登记的
     (device, operation) 组合才可被选择; 未验收组合显式拒绝. 车队固定分工
     的已验收组合由协调器从 ``FleetConfig.verified_pairs()`` 注入.

资源 owner 冲突、AGV 停靠状态属于执行前条件, 记录在 ``conditions`` 中但不
阻断选择: 任务必须进入队列, 现有 ``_poll_agv`` 才会据此调度车辆, 否则
"B/D 装载任务需要 AGV 先到位" 会死锁. 真正拿锁仍由协调器
``ResourceTable.acquire_all()`` 全有或全无地完成.

排序: 业务/配套优先级 (当前为 operation priority) → 等待时间降序 →
ready 时间 → 稳定 operation instance ID. 候选设备按 recipe 声明顺序遍历,
不依赖 dict/set 遍历顺序.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Optional

from ..spec import DEVICE_STATE_POLICY_VERSION, SCHEDULER_POLICY_VERSION


class SchedulingError(RuntimeError):
    code = "V1_SCHEDULING"


class DeviceStateError(RuntimeError):
    code = "V1_DEVICE_STATE"


#: 设备可接单状态. ``BUSY`` 有意不在此列: 它由活动 execution/资源 owner
#: 派生, 不复制成可漂移的可变镜像.
DEVICE_STATE_AVAILABLE = "AVAILABLE"
DEVICE_STATE_FAULTED = "FAULTED"
DEVICE_STATE_OFFLINE = "OFFLINE"
DEVICE_STATES = (
    DEVICE_STATE_AVAILABLE, DEVICE_STATE_FAULTED, DEVICE_STATE_OFFLINE)

#: 当前可接受的设备状态来源. 不在集合内的来源被视为来源不明, 不得接单.
DEVICE_STATE_SOURCES = frozenset({
    "static_catalog",     # 启动基线: 只表示“未登记故障”, 不是健康遥测
    "fault_injection",    # 固定试验输入/故障注入
    "operator",           # 操作员显式确认
})

# 本阶段没有权威数据源、因而**不参与筛选**的维度. 每条 decision 显式列出,
# 防止把“未建模”静默当作“已通过”. 设备可接单状态已由 DeviceState 建模;
# 更细的健康度、工具载荷和姿态包络仍需未来接入权威目录后才可进入候选判断.
NOT_MODELED_DIMENSIONS = (
    "device_health_detail", "tool_payload", "pose_envelope",
)


# ═══════════════════════════════════════════════════════════════
# 设备可接单状态
# ═══════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class DeviceState:
    """一条带来源、仿真时间和证据的设备可接单状态.

    ``state`` 只允许 :data:`DEVICE_STATES`; 忙状态由调度快照的
    ``busy_devices`` 派生, 不能经本对象写入. ``valid_until`` 为空表示证据
    没有显式过期时刻 (例如启动基线), 非空时按仿真时间判断过期.
    """

    device_id: str
    state: str
    source: str
    observed_sim_time: float = 0.0
    valid_until: Optional[float] = None
    reason: str = ""
    evidence: Mapping[str, object] = field(default_factory=dict)

    @property
    def available(self) -> bool:
        return self.state == DEVICE_STATE_AVAILABLE

    def check(self, sim_time: float,
              trusted_sources: frozenset[str]) -> str:
        """返回阻断原因; 空字符串表示该状态可作为可接单证据."""
        if not self.source:
            return "DEVICE_STATE_SOURCE_MISSING"
        if self.source not in trusted_sources:
            return f"DEVICE_STATE_SOURCE_UNTRUSTED: {self.source}"
        if self.valid_until is not None \
                and float(sim_time) > float(self.valid_until):
            return (f"DEVICE_STATE_EXPIRED: valid_until="
                    f"{float(self.valid_until):.4f}")
        if self.state not in DEVICE_STATES:
            return f"DEVICE_STATE_INVALID: {self.state}"
        if not self.available:
            suffix = f": {self.reason}" if self.reason else ""
            return f"DEVICE_STATE_{self.state}{suffix}"
        return ""

    def as_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "state": self.state,
            "source": self.source,
            "available": bool(self.available),
            "observed_sim_time": round(float(self.observed_sim_time), 4),
            "valid_until": (None if self.valid_until is None
                            else round(float(self.valid_until), 4)),
            "reason": self.reason,
            "evidence": dict(self.evidence),
            "policy_version": DEVICE_STATE_POLICY_VERSION,
        }


class DeviceStateRegistry:
    """设备可接单状态的唯一可变持有者; 不保存 busy, 不访问仿真.

    状态变更按仿真时间单调推进: 比当前记录更旧的证据被拒绝, 防止迟到
    消息覆盖新状态. 相同状态重复写入会保留历史, 由调用方决定是否去重.
    """

    def __init__(self, *, trusted_sources=DEVICE_STATE_SOURCES) -> None:
        self._trusted_sources = frozenset(
            str(value) for value in trusted_sources)
        self._states: dict[str, DeviceState] = {}
        self._history: list[dict] = []

    @property
    def trusted_sources(self) -> frozenset[str]:
        return self._trusted_sources

    def seed_available(self, device_ids, *, sim_time: float = 0.0,
                       source: str = "static_catalog", reason: str = "",
                       evidence: Optional[Mapping[str, object]] = None
                       ) -> list[DeviceState]:
        """为尚未登记状态的设备写入启动基线 ``AVAILABLE``."""
        rows: list[DeviceState] = []
        for device_id in device_ids:
            key = str(device_id)
            if key in self._states:
                continue
            rows.append(self.set_state(
                key, DEVICE_STATE_AVAILABLE, source=source,
                sim_time=sim_time, reason=reason, evidence=evidence))
        return rows

    def set_state(self, device_id: str, state: str, *, source: str,
                  sim_time: float, reason: str = "",
                  valid_until: Optional[float] = None,
                  evidence: Optional[Mapping[str, object]] = None
                  ) -> DeviceState:
        key = str(device_id)
        value = str(state or "").strip().upper()
        if value == "BUSY":
            raise DeviceStateError(
                "BUSY 由活动 execution/资源 owner 派生, 不能写成设备状态")
        if value not in DEVICE_STATES:
            raise DeviceStateError(
                f"未知设备状态 {state!r}; 允许值: {list(DEVICE_STATES)}")
        if not str(source or "").strip():
            raise DeviceStateError(f"设备 {key!r} 的状态缺少来源")
        observed = float(sim_time)
        previous = self._states.get(key)
        if previous is not None \
                and observed < float(previous.observed_sim_time):
            raise DeviceStateError(
                f"设备 {key!r} 的状态证据时间 {observed:.4f} 早于当前记录 "
                f"{float(previous.observed_sim_time):.4f}")
        if valid_until is not None and float(valid_until) < observed:
            raise DeviceStateError(
                f"设备 {key!r} 的 valid_until={valid_until} 早于观测时间 "
                f"{observed}")
        row = DeviceState(
            device_id=key, state=value, source=str(source),
            observed_sim_time=observed,
            valid_until=(None if valid_until is None
                         else float(valid_until)),
            reason=str(reason or ""),
            evidence=dict(evidence or {}))
        self._states[key] = row
        self._history.append(row.as_dict())
        return row

    def state(self, device_id: str) -> Optional[DeviceState]:
        return self._states.get(str(device_id))

    def clear(self, device_id: str) -> Optional[DeviceState]:
        """移除一条状态; 只用于模拟“状态未知”的输入, 不表示设备可用."""
        return self._states.pop(str(device_id), None)

    def snapshot(self) -> dict[str, DeviceState]:
        return dict(self._states)

    def as_dict(self) -> dict:
        return {
            "policy_version": DEVICE_STATE_POLICY_VERSION,
            "trusted_sources": sorted(self._trusted_sources),
            "states": [self._states[key].as_dict()
                       for key in sorted(self._states)],
            "history": [dict(row) for row in self._history],
        }


# ═══════════════════════════════════════════════════════════════
# 输入快照 (纯数据, 不含句柄)
# ═══════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class DeviceView:
    """目录 + 静态绑定投影; ``bound=False`` 表示没有有效场景绑定."""

    device_id: str
    kind: str
    capabilities: tuple[str, ...] = ()
    resources: tuple[str, ...] = ()
    zones: tuple[str, ...] = ()
    default_line_id: str = ""
    bound: bool = True

    def as_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "kind": self.kind,
            "capabilities": list(self.capabilities),
            "resources": list(self.resources),
            "zones": list(self.zones),
            "default_line_id": self.default_line_id,
            "bound": bool(self.bound),
        }


@dataclass(frozen=True)
class MaterialView:
    """工序输入 UID 的只读物料状态; 只保留筛选需要的字段."""

    uid: int
    item_type: str
    zone: str

    def as_dict(self) -> dict:
        return {"uid": int(self.uid), "item_type": self.item_type,
                "zone": self.zone}


@dataclass(frozen=True)
class OperationView:
    """一个 ready 工序的调度输入."""

    instance_id: str
    template_id: str
    kind: str
    uid: int
    executor_kind: str
    capability: str
    candidate_device_ids: tuple[str, ...]
    task_id: str = ""
    run_id: str = ""
    entry_id: str = ""
    priority: int = 1
    ready_sim_time: float = 0.0
    input_zones: tuple[str, ...] = ()
    input_item_types: tuple[str, ...] = ()
    destination_zone: str = ""
    source_kind: str = ""
    sink_kind: str = ""
    dock: str = ""
    route_origin_dock: str = ""
    route_destination_dock: str = ""
    required_resources: tuple[str, ...] = ()
    selected_route: str = ""
    #: 该工序实际服务的运输车辆 (fleet 固定分工); 空表示不涉及车辆.
    vehicle_id: str = ""

    @property
    def baseline_device_id(self) -> str:
        """recipe 声明的首个候选: 阶段 2/3 已验收的固定设备分配."""
        return self.candidate_device_ids[0] if self.candidate_device_ids else ""

    @property
    def binding_zones(self) -> tuple[str, ...]:
        zones = list(self.input_zones)
        if self.destination_zone:
            zones.append(self.destination_zone)
        return tuple(dict.fromkeys(zone for zone in zones if zone))

    def as_dict(self) -> dict:
        return {
            "instance_id": self.instance_id,
            "task_id": self.task_id,
            "template_id": self.template_id,
            "kind": self.kind,
            "uid": int(self.uid),
            "executor_kind": self.executor_kind,
            "capability": self.capability,
            "candidate_device_ids": list(self.candidate_device_ids),
            "baseline_device_id": self.baseline_device_id,
            "run_id": self.run_id,
            "entry_id": self.entry_id,
            "priority": int(self.priority),
            "ready_sim_time": round(float(self.ready_sim_time), 4),
            "input_zones": list(self.input_zones),
            "input_item_types": list(self.input_item_types),
            "destination_zone": self.destination_zone,
            "source_kind": self.source_kind,
            "sink_kind": self.sink_kind,
            "dock": self.dock,
            "route_origin_dock": self.route_origin_dock,
            "route_destination_dock": self.route_destination_dock,
            "required_resources": list(self.required_resources),
            "selected_route": self.selected_route,
            "vehicle_id": self.vehicle_id,
        }


@dataclass(frozen=True)
class SchedulingSnapshot:
    """一次调度请求的只读输入.

    ``resource_owners``/``busy_devices`` 是当前活动执行与资源表的只读投影;
    策略不写回. ``free_zones`` 只包含本次 ready 工序关心的目标区域.
    """

    sim_time: float
    operations: tuple[OperationView, ...]
    devices: tuple[DeviceView, ...]
    materials: tuple[MaterialView, ...] = ()
    free_zones: Mapping[str, bool] = field(default_factory=dict)
    resource_owners: Mapping[str, str] = field(default_factory=dict)
    busy_devices: Mapping[str, str] = field(default_factory=dict)
    #: 设备可接单状态的只读投影; 缺失条目视为未知, 不得派工.
    device_states: Mapping[str, DeviceState] = field(default_factory=dict)
    trusted_device_state_sources: frozenset[str] = DEVICE_STATE_SOURCES
    verified_pairs: frozenset[tuple[str, str]] = frozenset()
    agv_at_dock: str = ""
    agv_dock_settled: bool = True
    #: 按车辆 ID 的停靠状态 (dual 下同时包含 agv_1 与 cart_2). 未登记的
    #: 车辆回退到 ``agv_at_dock`` / ``agv_dock_settled`` 兼容单车辆调用方.
    vehicle_at_dock: Mapping[str, str] = field(default_factory=dict)
    vehicle_dock_settled: Mapping[str, bool] = field(default_factory=dict)

    def material(self, uid: int) -> Optional[MaterialView]:
        for row in self.materials:
            if int(row.uid) == int(uid):
                return row
        return None

    def device_state_error(self, device_id: str) -> str:
        """候选设备的可接单阻断原因; 无状态记录返回未知."""
        state = self.device_states.get(str(device_id))
        if state is None:
            return "DEVICE_STATE_UNKNOWN"
        return state.check(self.sim_time, self.trusted_device_state_sources)

    def dock_state(self, vehicle_id: str) -> tuple[str, bool]:
        """车辆当前 dock 与停稳状态; 空 ID 或未登记时回退单车辆字段."""
        if vehicle_id:
            return (self.vehicle_at_dock.get(vehicle_id, self.agv_at_dock),
                    bool(self.vehicle_dock_settled.get(
                        vehicle_id, self.agv_dock_settled)))
        return self.agv_at_dock, bool(self.agv_dock_settled)

    def as_dict(self) -> dict:
        return {
            "sim_time": round(float(self.sim_time), 4),
            "operations": [row.as_dict() for row in self.operations],
            "devices": [row.as_dict() for row in self.devices],
            "materials": [row.as_dict() for row in self.materials],
            "free_zones": {zone: bool(value) for zone, value
                           in sorted(self.free_zones.items())},
            "resource_owners": {name: owner for name, owner
                                in sorted(self.resource_owners.items())},
            "busy_devices": {name: owner for name, owner
                             in sorted(self.busy_devices.items())},
            "device_states": {
                name: self.device_states[name].as_dict()
                for name in sorted(self.device_states)},
            "trusted_device_state_sources": sorted(
                self.trusted_device_state_sources),
            "verified_pairs": [list(pair) for pair in
                               sorted(self.verified_pairs)],
            "agv_at_dock": self.agv_at_dock,
            "agv_dock_settled": bool(self.agv_dock_settled),
            "vehicle_at_dock": {name: dock for name, dock
                                in sorted(self.vehicle_at_dock.items())},
            "vehicle_dock_settled": {
                name: bool(value)
                for name, value in sorted(self.vehicle_dock_settled.items())},
        }


# ═══════════════════════════════════════════════════════════════
# 输出决策
# ═══════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class CandidateDecision:
    """一个候选设备的判断结果.

    ``reasons`` 是阻断性拒绝原因 (该设备当前不可用); ``conditions`` 是已
    记录但不阻断选择的执行前条件 (设备忙、资源 owner、AGV 停靠等).
    """

    device_id: str
    accepted: bool
    reasons: tuple[str, ...] = ()
    conditions: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "accepted": bool(self.accepted),
            "reasons": list(self.reasons),
            "conditions": list(self.conditions),
        }


@dataclass(frozen=True)
class DispatchDecision:
    """一个 ready 工序的完整派工决策 (可 JSON 序列化)."""

    operation_instance_id: str
    task_id: str
    template_id: str
    kind: str
    uid: int
    candidates: tuple[CandidateDecision, ...]
    selected_device_id: str = ""
    defer_reason: str = ""
    run_id: str = ""
    entry_id: str = ""
    priority: int = 1
    ready_sim_time: float = 0.0
    sim_time: float = 0.0
    policy_version: str = SCHEDULER_POLICY_VERSION

    @property
    def dispatched(self) -> bool:
        return bool(self.selected_device_id)

    def as_dict(self) -> dict:
        return {
            "operation_instance_id": self.operation_instance_id,
            "task_id": self.task_id,
            "template_id": self.template_id,
            "kind": self.kind,
            "uid": int(self.uid),
            "run_id": self.run_id,
            "entry_id": self.entry_id,
            "priority": int(self.priority),
            "ready_sim_time": round(float(self.ready_sim_time), 4),
            "sim_time": round(float(self.sim_time), 4),
            "candidates": [row.as_dict() for row in self.candidates],
            "selected_device_id": self.selected_device_id,
            "defer_reason": self.defer_reason,
            "policy_version": self.policy_version,
            "not_modeled": list(NOT_MODELED_DIMENSIONS),
        }


@dataclass(frozen=True)
class SchedulingResult:
    """一次 ready 集合的调度结果; decisions 保持策略排序."""

    sim_time: float
    decisions: tuple[DispatchDecision, ...]
    policy_version: str = SCHEDULER_POLICY_VERSION

    def as_dict(self) -> dict:
        return {
            "sim_time": round(float(self.sim_time), 4),
            "policy_version": self.policy_version,
            "decisions": [row.as_dict() for row in self.decisions],
        }


# ═══════════════════════════════════════════════════════════════
# 纯策略
# ═══════════════════════════════════════════════════════════════

def _dedupe_reasons(values: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def _evaluate_candidate(
        operation: OperationView, device: Optional[DeviceView],
        snapshot: SchedulingSnapshot,
        booked_devices: Mapping[str, str],
        booked_resources: Mapping[str, str]) -> CandidateDecision:
    """按固定顺序检查一个候选设备; 不修改任何输入."""
    if device is None:
        return CandidateDecision(
            device_id="", accepted=False,
            reasons=("UNKNOWN_DEVICE",))

    reasons: list[str] = []
    conditions: list[str] = []

    # 1. recipe allowlist (候选列表由调用方按 recipe 声明构造; 仍显式核对).
    if device.device_id not in operation.candidate_device_ids:
        reasons.append("NOT_IN_RECIPE_ALLOWLIST")

    # 2. 设备可接单状态: 未知/过期/来源不明/故障/停用都不得接单.
    state_error = snapshot.device_state_error(device.device_id)
    if state_error:
        reasons.append(state_error)

    # 3. 静态执行器类型与能力.
    if device.kind != operation.executor_kind:
        reasons.append(
            f"EXECUTOR_KIND_MISMATCH: {device.kind} != "
            f"{operation.executor_kind}")
    if operation.capability not in device.capabilities:
        reasons.append(f"CAPABILITY_MISMATCH: {operation.capability}")

    # 4. 场景绑定: 设备必须已绑定, 工序资源/区域在覆盖范围内.
    if not device.bound:
        reasons.append("DEVICE_NOT_BOUND")
    for resource in operation.required_resources:
        if resource not in device.resources:
            reasons.append(f"RESOURCE_NOT_BOUND: {resource}")
    for zone in operation.binding_zones:
        if zone not in device.zones:
            reasons.append(f"ZONE_NOT_BOUND: {zone}")

    # 5. 设备占用与资源 owner: 只读记录; 有替代空闲设备时由选择阶段优先.
    device_owner = (booked_devices.get(device.device_id)
                    or snapshot.busy_devices.get(device.device_id))
    if device_owner:
        conditions.append(f"DEVICE_BUSY: {device_owner}")
    for resource in operation.required_resources:
        holder = (booked_resources.get(resource)
                  or snapshot.resource_owners.get(resource))
        if holder:
            conditions.append(f"RESOURCE_BUSY: {resource} held by {holder}")

    # 6. 工序/物料前提.
    material = snapshot.material(operation.uid)
    if material is None:
        reasons.append("MATERIAL_MISSING")
    else:
        if (operation.input_item_types
                and material.item_type not in operation.input_item_types):
            reasons.append(
                f"ITEM_TYPE_MISMATCH: {material.item_type} not in "
                f"{list(operation.input_item_types)}")
        if (operation.input_zones
                and material.zone != operation.input_zones[0]):
            reasons.append(
                f"ZONE_MISMATCH: uid={operation.uid} at {material.zone} "
                f"expected {operation.input_zones[0]}")
        destination = operation.destination_zone
        # 原地/同一区域输入输出 (AGV 运输) 不重复占位, 不做容量判断.
        if (destination and destination != material.zone
                and not snapshot.free_zones.get(destination, True)):
            reasons.append(f"DEST_ZONE_OCCUPIED: {destination}")

    # 7. 物理可行性: 只有基线设备或已验收的 (设备, 工序) 组合可选.
    pair = (device.device_id, operation.template_id)
    if (device.device_id != operation.baseline_device_id
            and pair not in snapshot.verified_pairs):
        reasons.append("DYNAMIC_GEOMETRY_NOT_VERIFIED")

    # 车辆停靠属于执行前条件: 入队后由协调器等待并驱动空载调机.
    # 运输工序按**当前候选设备**查询 dock 状态, 使多候选改派不会沿用
    # 另一辆车的停靠事实; 臂-车交互工序按工序绑定的车辆查询. 未提供
    # vehicle_id 的调用方回退到单车辆兼容字段.
    if operation.executor_kind == "agv":
        expected = operation.route_origin_dock
        actual, settled = snapshot.dock_state(device.device_id)
        if not expected:
            conditions.append("AGV_ROUTE_MISSING_ORIGIN")
        elif actual != expected:
            conditions.append(
                f"AGV_NOT_AT_DOCK: expected {expected} "
                f"actual {actual}")
        elif not settled:
            conditions.append("AGV_DOCK_NOT_SETTLED")
    elif operation.source_kind == "agv" or operation.sink_kind == "agv":
        expected = operation.dock
        actual, settled = snapshot.dock_state(operation.vehicle_id)
        if expected and actual != expected:
            conditions.append(
                f"AGV_NOT_AT_DOCK: expected {expected} "
                f"actual {actual}")
        elif expected and not settled:
            conditions.append("AGV_DOCK_NOT_SETTLED")

    return CandidateDecision(
        device_id=device.device_id, accepted=not reasons,
        reasons=_dedupe_reasons(reasons),
        conditions=_dedupe_reasons(conditions))


def _order_key(operation: OperationView, sim_time: float) -> tuple:
    """业务优先级 → 等待时间降序 → ready 时间 → 稳定实例 ID."""
    waited = max(0.0, float(sim_time) - float(operation.ready_sim_time))
    return (int(operation.priority), -round(waited, 6),
            round(float(operation.ready_sim_time), 6),
            operation.instance_id)


def _select_candidate(
        candidates: tuple[CandidateDecision, ...]
) -> Optional[CandidateDecision]:
    feasible = [row for row in candidates if row.accepted]
    if not feasible:
        return None
    idle = [
        row for row in feasible
        if not any(reason.startswith("DEVICE_BUSY")
                   for reason in row.conditions)]
    return (idle or feasible)[0]


def plan_ready(snapshot: SchedulingSnapshot) -> SchedulingResult:
    """对快照中的 ready 工序给出确定性派工决策.

    同一批次内先选中的设备/资源会作为预留写入本次计算的本地视图, 使后续
    工序优先选择仍空闲的替代设备; 但 ``DEVICE_BUSY`` 不阻断最终选择, 工序
    仍会带着等待条件交给协调器排队.
    """
    if len({row.device_id for row in snapshot.devices}) != len(snapshot.devices):
        raise SchedulingError("调度快照包含重复设备 ID")
    if len({row.instance_id for row in snapshot.operations}) != \
            len(snapshot.operations):
        raise SchedulingError("调度快照包含重复工序实例 ID")

    devices = {row.device_id: row for row in snapshot.devices}
    booked_devices = dict(snapshot.busy_devices)
    booked_resources = dict(snapshot.resource_owners)
    decisions: list[DispatchDecision] = []

    for operation in sorted(
            snapshot.operations,
            key=lambda row: _order_key(row, snapshot.sim_time)):
        candidates: list[CandidateDecision] = []
        if not operation.candidate_device_ids:
            candidates.append(CandidateDecision(
                device_id="", accepted=False,
                reasons=("NO_CANDIDATE_DEVICE",)))
        else:
            for device_id in operation.candidate_device_ids:
                candidates.append(_evaluate_candidate(
                    operation, devices.get(device_id), snapshot,
                    booked_devices, booked_resources))
        selected = _select_candidate(tuple(candidates))
        if selected is not None:
            booked_devices.setdefault(
                selected.device_id,
                f"scheduler/{operation.instance_id}")
            for resource in operation.required_resources:
                booked_resources.setdefault(
                    resource, f"scheduler/{operation.instance_id}")
        decisions.append(DispatchDecision(
            operation_instance_id=operation.instance_id,
            task_id=operation.task_id,
            template_id=operation.template_id,
            kind=operation.kind,
            uid=int(operation.uid),
            candidates=tuple(candidates),
            selected_device_id=("" if selected is None
                                else selected.device_id),
            defer_reason=("" if selected is not None
                          else "NO_FEASIBLE_CANDIDATE"),
            run_id=operation.run_id,
            entry_id=operation.entry_id,
            priority=int(operation.priority),
            ready_sim_time=float(operation.ready_sim_time),
            sim_time=float(snapshot.sim_time)))

    return SchedulingResult(
        sim_time=float(snapshot.sim_time), decisions=tuple(decisions))


__all__ = [
    "CandidateDecision",
    "DEVICE_STATES",
    "DEVICE_STATE_AVAILABLE",
    "DEVICE_STATE_FAULTED",
    "DEVICE_STATE_OFFLINE",
    "DEVICE_STATE_POLICY_VERSION",
    "DEVICE_STATE_SOURCES",
    "DeviceState",
    "DeviceStateError",
    "DeviceStateRegistry",
    "DeviceView",
    "DispatchDecision",
    "MaterialView",
    "NOT_MODELED_DIMENSIONS",
    "OperationView",
    "SCHEDULER_POLICY_VERSION",
    "SchedulingError",
    "SchedulingResult",
    "SchedulingSnapshot",
    "plan_ready",
]
