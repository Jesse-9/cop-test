"""运行记录端口与不可变运行快照 DTO (应用编排模块边界规划 WP1).

边界约定:

  - :class:`RunSnapshot` 及其成员是普通冻结数据类, 只含运行时已经发生的事实;
    不携带 SQLAlchemy session、CoppeliaSim handle 或协调器引用;
  - :class:`RunRecorderPort` 只声明 ``start``/``finish`` 两个写库边界,
    ``sim.step()`` 热路径不得调用;
  - 具体 SQLAlchemy 实现位于 :mod:`flexible_factory.persistence.runs`,
    通过结构化实现满足本 Protocol, 不在运行时反向导入本包.

``RUN_SNAPSHOT_VERSION`` 钉住快照字段契约; 修改字段、语义或事件排序时必须
递增该版本, 并在实施报告中记录与 ``RUN_RECORD_VERSION`` (数据库记录版本)
的关系. 快照版本不写入数据库, 数据库 schema 变更仍由 Alembic revision 管理.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import (Any, Mapping, Optional, Protocol, TypedDict,
                   runtime_checkable)

from ...domain.materials import FlowEvent
from ...modules import MODULE_NAMING_VERSION

RUN_SNAPSHOT_VERSION = "v1_run_snapshot_20261127c"

# 运行快照的规范归属: 由 H-application 组装, 读取 H-application 协调器状态.
SNAPSHOT_MODULE_ID = "h-application"
SNAPSHOT_MODULE_NAME = "application"
SNAPSHOT_LEGACY_PHASE = "stage4"


@dataclass(frozen=True)
class DeviceSnapshot:
    """运行快照中的设备目录投影; 只含领域事实, 不含句柄或绑定状态."""

    device_id: str
    device_type: str
    capabilities: tuple[str, ...] = ()
    resources: tuple[str, ...] = ()
    default_line_id: str = ""
    physical: bool = True

    def as_dict(self) -> dict:
        return {
            "device_id": self.device_id,
            "device_type": self.device_type,
            "capabilities": list(self.capabilities),
            "resources": list(self.resources),
            "default_line_id": self.default_line_id,
            "physical": bool(self.physical),
        }


@dataclass(frozen=True)
class MaterialSnapshot:
    """单件物料的只读快照; 谱系父 UID 与事件历史随记录一起冻结."""

    uid: int
    alias: str
    item_type: str
    state: str
    zone: str = ""
    parents: tuple[int, ...] = ()
    source: str = ""
    destination: str = ""
    process_stage: str = ""
    history: tuple[FlowEvent, ...] = ()

    @property
    def created_sim_time(self) -> Optional[float]:
        return float(self.history[0].sim_time) if self.history else None

    @property
    def last_event_sim_time(self) -> Optional[float]:
        return float(self.history[-1].sim_time) if self.history else None


@dataclass(frozen=True)
class OperationSnapshot:
    """单道工序实例的只读快照; 字段与原运行记录列一一对应."""

    instance_id: str
    template_id: str
    kind: str
    uid: int
    state: str
    task_id: str = ""
    run_id: str = ""
    recipe_id: str = ""
    recipe_version: str = ""
    entry_id: str = ""
    selected_route: str = ""
    device: str = ""
    selected_device_id: str = ""
    phase: str = ""
    priority: int = 1
    attempts: int = 0
    sequence: int = 0
    transport: bool = False
    upgraded: bool = False
    created_sim_time: float = 0.0
    started_sim_time: Optional[float] = None
    finished_sim_time: Optional[float] = None
    committed_sim_time: Optional[float] = None
    waiting_since: Optional[float] = None
    blocked_since: Optional[float] = None
    failure_reason: str = ""
    input_uids: tuple[int, ...] = ()
    output_uids: tuple[int, ...] = ()
    evidence: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GenealogyEdge:
    """谱系边; 工序归属在应用 mapper 中解析, 持久化只做映射."""

    child_uid: int
    parent_uids: tuple[int, ...]
    operation_instance_id: str = ""
    event_kind: str = "JOIN"
    pair_key: str = ""
    sim_time: float = 0.0


@dataclass(frozen=True)
class ResourceEventSnapshot:
    """资源申请/释放/等待事件; ``instance_id`` 已由 task_id 映射."""

    sim_time: float
    action: str
    resource: str
    owner: str
    task_id: str = ""
    holder: str = ""
    reason: str = ""
    instance_id: Optional[str] = None


@dataclass(frozen=True)
class RunEventSnapshot:
    """运行事件; 协调器事件与物料事件合并后保持各自原始顺序."""

    sim_time: float
    kind: str
    task_id: str = ""
    uid: Optional[int] = None
    item_type: str = ""
    zone: str = ""
    source: str = ""
    destination: str = ""
    device: str = ""
    evidence_id: str = ""
    instance_id: Optional[str] = None
    detail: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RunSnapshot:
    """一次运行的完整只读事实集, 跨越 application → persistence 边界.

    ``run_events`` 只含运行期事件; ``RUN_START``/``RUN_END`` 由记录适配器
    在写入时追加, 因为它们依赖 recorder 的启动时间与终态判定.
    """

    run_id: str
    catalog_version: str
    operations: tuple[OperationSnapshot, ...]
    materials: tuple[MaterialSnapshot, ...]
    genealogy: tuple[GenealogyEdge, ...]
    resource_events: tuple[ResourceEventSnapshot, ...]
    run_events: tuple[RunEventSnapshot, ...]
    devices: tuple[DeviceSnapshot, ...] = ()
    summary: Mapping[str, Any] = field(default_factory=dict)
    module_id: str = SNAPSHOT_MODULE_ID
    module_name: str = SNAPSHOT_MODULE_NAME
    legacy_phase: str = SNAPSHOT_LEGACY_PHASE
    module_naming_version: str = MODULE_NAMING_VERSION
    snapshot_version: str = RUN_SNAPSHOT_VERSION


class RecordStartResult(TypedDict, total=False):
    """``RunRecorderPort.start`` 的返回值; 字段与原实现保持一致."""

    ok: bool
    run_id: str
    status: str
    database: str
    changed: bool
    error: str


class RecordResult(TypedDict, total=False):
    """``RunRecorderPort.finish`` 的返回值; 失败不抛出."""

    ok: bool
    run_id: str
    status: str
    error: str
    counts: dict[str, int]
    database: str
    changed: bool


@runtime_checkable
class RunRecorderPort(Protocol):
    """运行记录写入口; 实现方拥有事务, 端口不暴露 session."""

    run_id: str

    def start(self, *, sim_time: Optional[float] = None
              ) -> RecordStartResult:
        ...

    def finish(self, snapshot: Optional[RunSnapshot] = None,
               summary: Optional[Mapping[str, Any]] = None, *,
               error: str = "", status: str = "") -> RecordResult:
        ...

    @property
    def result(self) -> Optional[RecordResult]:
        ...


__all__ = [
    "RUN_SNAPSHOT_VERSION",
    "SNAPSHOT_LEGACY_PHASE",
    "SNAPSHOT_MODULE_ID",
    "SNAPSHOT_MODULE_NAME",
    "DeviceSnapshot",
    "GenealogyEdge",
    "MaterialSnapshot",
    "OperationSnapshot",
    "RecordResult",
    "RecordStartResult",
    "ResourceEventSnapshot",
    "RunEventSnapshot",
    "RunRecorderPort",
    "RunSnapshot",
]