"""tasks.py — v1 UFLOW 多岛任务状态、优先级与去重 (06-16 §F4-4, 06-19 §1B).

任务只按物料 UID、工位和物流边追踪; 不使用对象 alias 或屏幕位置推断完成.
每个 :class:`OperationTask` 持有一个
:class:`~flexible_factory.domain.operation_runtime.OperationInstance`, 状态/
时间/证据/资源只存储在实例中; 任务上的同名字段是兼容代理, 不再维护第二份可
独立修改的状态. 阶段 4 起, recipe-backed 任务的生命周期 setter 与
``TaskQueue`` 状态方法都会拒绝写入, 必须经
:class:`~flexible_factory.domain.operation_runtime.OperationRuntime` 的窄接口
更新; 只有空载调机/兼容任务仍走旧字段.

阶段 3 起, 配方工序任务由 :class:`~flexible_factory.domain.operation_runtime.
OperationRuntime` 的实例图生成: ``make_task_from_operation(..., instance=...)``
把已有实例投影为执行任务, 不再新建第二个实例; 旧的无实例入口只用于空载调机
与兼容测试.

去重: 同一 ``(kind, uid)`` 的活动任务必须拒绝; 空载调机与 E 配对使用
独立序号, 不与物料任务冲突. FAILED/BLOCKED 不得改写成 DONE; v1 不
自动重试.
"""

from __future__ import annotations

from typing import Optional

from . import rules as cfg
from .operation_runtime import (OperationInstance, TaskStatus,
                                legacy_task_fields)
from .process_model import OperationTemplate

__all__ = ["OperationInstance", "OperationTask", "Stage4Task", "TaskError",
           "TaskQueue", "TaskStatus", "make_task", "make_task_from_operation"]


class TaskError(RuntimeError):
    code = "OPERATION_TASK"


class OperationTask:
    """旧任务字段的只读/受控视图; 运行时真相在 ``self.operation``."""

    def __init__(self, task_id: str, kind: str, uid: int, source: str,
                 destination: str, dock: str = "", device: str = "",
                 status: TaskStatus = TaskStatus.PENDING, phase: str = "",
                 priority: int = 1, attempts: int = 0,
                 created_sim_time: float = 0.0,
                 started_sim_time: Optional[float] = None,
                 finished_sim_time: Optional[float] = None,
                 waiting_since: Optional[float] = None,
                 blocked_since: Optional[float] = None,
                 failure_reason: str = "", evidence: Optional[dict] = None,
                 resources: Optional[list[str]] = None,
                 upgraded: bool = False,
                 operation_template_id: str = "",
                 transport: bool = False) -> None:
        self.task_id = str(task_id)
        self.operation = OperationInstance(
            instance_id=self.task_id,
            template_id=str(operation_template_id),
            kind=str(kind), uid=int(uid), source=str(source),
            destination=str(destination), dock=str(dock),
            device=str(device), transport=bool(transport),
            state=TaskStatus(status), phase=str(phase),
            priority=int(priority), attempts=int(attempts),
            created_sim_time=float(created_sim_time),
            started_sim_time=started_sim_time,
            finished_sim_time=finished_sim_time,
            waiting_since=waiting_since, blocked_since=blocked_since,
            failure_reason=str(failure_reason),
            evidence=dict(evidence or {}),
            resources=list(resources or []), upgraded=bool(upgraded))

    @classmethod
    def from_operation(cls, instance: OperationInstance) -> "OperationTask":
        """代理已有运行时实例; 不复制字段, 也不新建第二个实例."""
        task = cls.__new__(cls)
        task.task_id = instance.task_id or instance.instance_id
        task.operation = instance
        return task

    # ── 稳定字段 (创建后只读) ──────────────────────────────

    @property
    def kind(self) -> str:
        return self.operation.kind

    @property
    def uid(self) -> int:
        return self.operation.uid

    @property
    def source(self) -> str:
        return self.operation.source

    @property
    def destination(self) -> str:
        return self.operation.destination

    @property
    def dock(self) -> str:
        return self.operation.dock

    @property
    def device(self) -> str:
        return self.operation.device

    @property
    def operation_template_id(self) -> str:
        return self.operation.template_id

    @property
    def selected_device_id(self) -> str:
        return self.operation.selected_device_id

    # ── 生命周期字段 (队列/协调器受控写入) ─────────────────

    def _guard_runtime_write(self, field: str) -> None:
        """recipe-backed 任务不得绕过 OperationRuntime 改写生命周期字段.

        旧属性仍保留给空载调机/兼容任务; 一旦实例属于配方运行图
        (``run_id`` 非空), 所有迁移必须走 ``OperationRuntime`` 的窄接口.
        """
        if self.runtime_backed:
            raise TaskError(
                f"{self.task_id}: runtime-backed 任务的 {field} 不能直接"
                f"赋值; 必须经 OperationRuntime 更新")

    @property
    def status(self) -> TaskStatus:
        return self.operation.state

    @status.setter
    def status(self, value: TaskStatus) -> None:
        self._guard_runtime_write("status")
        self.operation.state = TaskStatus(value)

    @property
    def phase(self) -> str:
        return self.operation.phase

    @phase.setter
    def phase(self, value: str) -> None:
        self._guard_runtime_write("phase")
        self.operation.phase = str(value)

    @property
    def priority(self) -> int:
        return self.operation.priority

    @priority.setter
    def priority(self, value: int) -> None:
        self._guard_runtime_write("priority")
        self.operation.priority = int(value)

    @property
    def attempts(self) -> int:
        return self.operation.attempts

    @attempts.setter
    def attempts(self, value: int) -> None:
        self._guard_runtime_write("attempts")
        self.operation.attempts = int(value)

    @property
    def created_sim_time(self) -> float:
        return self.operation.created_sim_time

    @created_sim_time.setter
    def created_sim_time(self, value: float) -> None:
        self._guard_runtime_write("created_sim_time")
        self.operation.created_sim_time = float(value)

    @property
    def started_sim_time(self) -> Optional[float]:
        return self.operation.started_sim_time

    @started_sim_time.setter
    def started_sim_time(self, value: Optional[float]) -> None:
        self._guard_runtime_write("started_sim_time")
        self.operation.started_sim_time = value

    @property
    def finished_sim_time(self) -> Optional[float]:
        return self.operation.finished_sim_time

    @finished_sim_time.setter
    def finished_sim_time(self, value: Optional[float]) -> None:
        self._guard_runtime_write("finished_sim_time")
        self.operation.finished_sim_time = value

    @property
    def waiting_since(self) -> Optional[float]:
        return self.operation.waiting_since

    @waiting_since.setter
    def waiting_since(self, value: Optional[float]) -> None:
        self._guard_runtime_write("waiting_since")
        self.operation.waiting_since = value

    @property
    def blocked_since(self) -> Optional[float]:
        return self.operation.blocked_since

    @blocked_since.setter
    def blocked_since(self, value: Optional[float]) -> None:
        self._guard_runtime_write("blocked_since")
        self.operation.blocked_since = value

    @property
    def failure_reason(self) -> str:
        return self.operation.failure_reason

    @failure_reason.setter
    def failure_reason(self, value: str) -> None:
        self._guard_runtime_write("failure_reason")
        self.operation.failure_reason = str(value)

    @property
    def evidence(self) -> dict:
        return self.operation.evidence

    @evidence.setter
    def evidence(self, value: dict) -> None:
        self._guard_runtime_write("evidence")
        self.operation.evidence = dict(value or {})

    @property
    def resources(self) -> list[str]:
        return self.operation.resources

    @resources.setter
    def resources(self, value: list[str]) -> None:
        self._guard_runtime_write("resources")
        self.operation.resources = list(value)

    @property
    def upgraded(self) -> bool:
        return self.operation.upgraded

    @upgraded.setter
    def upgraded(self, value: bool) -> None:
        self._guard_runtime_write("upgraded")
        self.operation.upgraded = bool(value)

    # ── 派生 ────────────────────────────────────────────────

    @property
    def instance_id(self) -> str:
        return self.operation.instance_id

    @property
    def runtime_backed(self) -> bool:
        """是否由配方运行图实例化 (阶段 3 起的工艺任务)."""
        return bool(self.operation.run_id)

    def is_transport(self) -> bool:
        return bool(self.operation.transport)

    def effective_priority(self, sim_time: float) -> int:
        """D→E 等待升级: 只影响下一次派车, 不抢占运行中任务."""
        base = int(self.priority)
        if self.kind != cfg.TASK_KIND_TRANSPORT_DE:
            return base
        if self.status not in (TaskStatus.PENDING, TaskStatus.WAITING,
                               TaskStatus.BLOCKED):
            return base
        waited = max(0.0, float(sim_time) - float(self.created_sim_time))
        if waited >= cfg.D_E_STARVATION_UPGRADE_S:
            return max(0, base - 1)
        return base

    def wait_duration(self, sim_time: float) -> float:
        if self.waiting_since is None:
            return 0.0
        return max(0.0, float(sim_time) - float(self.waiting_since))

    def as_dict(self) -> dict:
        """序列化: 稳定字段是运行时实例的只读兼容映射."""
        return {
            "task_id": self.task_id,
            "operation_instance_id": self.operation.instance_id,
            "operation_template_id": self.operation.template_id,
            "selected_device_id": self.operation.selected_device_id,
            "kind": self.kind,
            "uid": int(self.uid),
            "source": self.source,
            "destination": self.destination,
            "dock": self.dock,
            "device": self.device,
            "status": self.status.value,
            "phase": self.phase,
            "priority": int(self.priority),
            "upgraded": bool(self.upgraded),
            "attempts": int(self.attempts),
            "created_sim_time": round(float(self.created_sim_time), 4),
            "started_sim_time": (None if self.started_sim_time is None
                                 else round(float(self.started_sim_time), 4)),
            "finished_sim_time": (None if self.finished_sim_time is None
                                  else round(float(self.finished_sim_time), 4)),
            "failure_reason": self.failure_reason,
            "resources": list(self.resources),
            "evidence": self.evidence,
        }


def make_task(kind: str, uid: int, *, source: str, destination: str,
              dock: str = "", device: str = "",
              sim_time: float = 0.0) -> OperationTask:
    """旧入口: 只用于空载调机/兼容测试; 工艺任务使用模板工厂."""
    if kind not in cfg.TASK_KINDS:
        raise TaskError(f"未知任务类型: {kind!r}")
    task_id = f"{kind}_uid{int(uid)}"
    return OperationTask(
        task_id=task_id, kind=kind, uid=int(uid), source=str(source),
        destination=str(destination), dock=str(dock), device=str(device),
        priority=int(cfg.TASK_PRIORITY.get(kind, 1)),
        created_sim_time=float(sim_time),
        transport=kind in (cfg.TASK_KIND_TRANSPORT_BA,
                           cfg.TASK_KIND_TRANSPORT_DE))


def make_task_from_operation(template: OperationTemplate, uid: int,
                             *, sim_time: float = 0.0,
                             source: Optional[str] = None,
                             destination: Optional[str] = None,
                             instance: Optional[OperationInstance] = None
                             ) -> OperationTask:
    """按工艺模板创建执行任务.

    给定 ``instance`` 时只做投影 (阶段 3 的配方工序), 不新建实例; 未给定时
    按模板派生稳定字段, 服务空载调机与兼容测试.
    """
    if template.executor_kind == "logic":
        raise TaskError(
            f"逻辑合流工序 {template.id!r} 不创建 OperationTask")
    if instance is not None:
        if instance.template_id != template.id:
            raise TaskError(
                f"实例 {instance.instance_id!r} 属于模板 "
                f"{instance.template_id!r}, 不是 {template.id!r}")
        return OperationTask.from_operation(instance)
    fields = legacy_task_fields(template)
    src = source if source is not None else fields["source"]
    dst = destination if destination is not None else fields["destination"]
    return OperationTask(
        task_id=f"{template.kind}_uid{int(uid)}",
        kind=template.kind, uid=int(uid), source=src, destination=dst,
        dock=fields["dock"], device=fields["device"],
        priority=int(template.priority), created_sim_time=float(sim_time),
        operation_template_id=template.id, transport=fields["transport"])


class TaskQueue:
    """阶段四任务表; 只做去重/状态/优先级, 不调度设备."""

    def __init__(self, capacity: int = cfg.QUEUE_CAPACITY,
                 catalog=None) -> None:
        self.capacity = int(capacity)
        self.catalog = catalog
        self.tasks: dict[str, OperationTask] = {}
        self.order: list[str] = []
        self.rejections: list[dict] = []
        self.withdrawals: list[dict] = []
        self._serial = 0

    # ── 提交 ────────────────────────────────────────────────

    def submit(self, task: OperationTask, sim_time: float = 0.0
               ) -> tuple[bool, str]:
        if len(self.tasks) >= self.capacity:
            reason = f"队列已满 ({self.capacity})"
            self._reject(task, sim_time, reason)
            return False, reason
        if task.task_id in self.tasks:
            existing = self.tasks[task.task_id]
            if existing.status.active:
                reason = (f"重复请求: {task.kind} uid={task.uid} 已由 "
                          f"{existing.task_id} ({existing.status.value}) 持有")
                self._reject(task, sim_time, reason)
                return False, reason
            reason = f"task_id 重复: {task.task_id}"
            self._reject(task, sim_time, reason)
            return False, reason
        self.tasks[task.task_id] = task
        self.order.append(task.task_id)
        return True, ""

    def next_serial(self) -> int:
        self._serial += 1
        return self._serial

    def withdraw(self, task_id: str, sim_time: float = 0.0,
                 reason: str = "") -> OperationTask:
        """撤下尚未启动的队列投影; 运行时实例仍由 OperationRuntime 持有.

        只允许 PENDING/WAITING, 防止把已启动或已终结的任务从证据里移除.
        """
        task = self._require(task_id)
        if task.status not in (TaskStatus.PENDING, TaskStatus.WAITING):
            raise TaskError(
                f"{task_id} 状态 {task.status.value} 不能撤下队列")
        self.tasks.pop(task_id, None)
        if task_id in self.order:
            self.order.remove(task_id)
        self.withdrawals.append({
            "sim_time": round(float(sim_time), 4),
            "task_id": task_id,
            "kind": task.kind,
            "uid": int(task.uid),
            "reason": str(reason),
        })
        return task

    def _reject(self, task: OperationTask, sim_time: float,
                reason: str) -> None:
        self.rejections.append({
            "sim_time": round(float(sim_time), 4),
            "task_id": task.task_id,
            "kind": task.kind,
            "uid": int(task.uid),
            "reason": reason,
        })

    # ── 查询 ────────────────────────────────────────────────

    def get(self, task_id: str) -> Optional[OperationTask]:
        return self.tasks.get(task_id)

    def by_kind(self, kind: str) -> list[OperationTask]:
        return [self.tasks[tid] for tid in self.order
                if self.tasks[tid].kind == kind]

    def pending_transports(self, sim_time: float) -> list[OperationTask]:
        rows = [task for task in self.tasks.values()
                if task.is_transport()
                and task.status in (TaskStatus.PENDING, TaskStatus.WAITING)]
        rows.sort(key=lambda task: (
            task.effective_priority(sim_time), task.created_sim_time,
            task.task_id))
        return rows

    def all(self) -> list[OperationTask]:
        return [self.tasks[tid] for tid in self.order]

    def active(self) -> list[OperationTask]:
        return [task for task in self.tasks.values() if task.status.active]

    def finished(self) -> bool:
        return all(task.status.terminal for task in self.tasks.values())

    def all_done(self) -> bool:
        return bool(self.tasks) and all(
            task.status is TaskStatus.DONE for task in self.tasks.values())

    def any_failed(self) -> bool:
        return any(task.status is TaskStatus.FAILED
                   for task in self.tasks.values())

    def any_blocked(self) -> bool:
        return any(task.status is TaskStatus.BLOCKED
                   for task in self.tasks.values())

    # ── 状态转换 ────────────────────────────────────────────

    @staticmethod
    def _require_legacy(task: OperationTask) -> None:
        """队列迁移只服务非配方任务; runtime-backed 必须走 OperationRuntime."""
        if task.runtime_backed:
            raise TaskError(
                f"{task.task_id}: runtime-backed 任务不能经 TaskQueue 改写; "
                f"必须经 OperationRuntime 更新")

    def start(self, task_id: str, sim_time: float) -> OperationTask:
        task = self._require(task_id)
        self._require_legacy(task)
        if task.status not in (TaskStatus.PENDING, TaskStatus.WAITING):
            raise TaskError(f"{task_id} 状态 {task.status.value} 不能启动")
        task.status = TaskStatus.RUNNING
        task.phase = "RUNNING"
        task.attempts += 1
        task.started_sim_time = float(sim_time)
        task.waiting_since = None
        return task

    def wait(self, task_id: str, sim_time: float, reason: str) -> OperationTask:
        task = self._require(task_id)
        self._require_legacy(task)
        if task.status not in (TaskStatus.PENDING, TaskStatus.WAITING):
            raise TaskError(f"{task_id} 状态 {task.status.value} 不能等待")
        if task.status is TaskStatus.PENDING:
            task.waiting_since = float(sim_time)
        task.status = TaskStatus.WAITING
        task.phase = f"WAITING: {reason}"
        task.evidence.setdefault("waits", []).append({
            "sim_time": round(float(sim_time), 4), "reason": reason})
        return task

    def set_phase(self, task_id: str, phase: str) -> OperationTask:
        task = self._require(task_id)
        self._require_legacy(task)
        task.phase = str(phase)
        return task

    def block(self, task_id: str, sim_time: float,
              reason: str) -> OperationTask:
        task = self._require(task_id)
        self._require_legacy(task)
        if task.status.terminal:
            raise TaskError(f"{task_id} 已结束, 不能阻塞")
        task.status = TaskStatus.BLOCKED
        task.blocked_since = float(sim_time)
        task.phase = f"BLOCKED: {reason}"
        task.evidence.setdefault("blocks", []).append({
            "sim_time": round(float(sim_time), 4), "reason": reason})
        return task

    def unblock(self, task_id: str, sim_time: float,
                reason: str) -> OperationTask:
        task = self._require(task_id)
        self._require_legacy(task)
        if task.status is not TaskStatus.BLOCKED:
            raise TaskError(f"{task_id} 不在 BLOCKED")
        task.status = TaskStatus.RUNNING
        task.blocked_since = None
        task.phase = f"RESUMED: {reason}"
        task.evidence.setdefault("resumes", []).append({
            "sim_time": round(float(sim_time), 4), "reason": reason})
        return task

    def done(self, task_id: str, sim_time: float,
             evidence: Optional[dict] = None) -> OperationTask:
        task = self._require(task_id)
        self._require_legacy(task)
        if task.status is TaskStatus.FAILED:
            raise TaskError(f"{task_id} 已 FAILED, 不能改写成 DONE")
        task.status = TaskStatus.DONE
        task.phase = "DONE"
        task.finished_sim_time = float(sim_time)
        if evidence:
            task.evidence.update(evidence)
        return task

    def fail(self, task_id: str, sim_time: float, reason: str,
             evidence: Optional[dict] = None) -> OperationTask:
        task = self._require(task_id)
        self._require_legacy(task)
        if task.status is TaskStatus.DONE:
            raise TaskError(f"{task_id} 已 DONE, 不能改写成 FAILED")
        task.status = TaskStatus.FAILED
        task.phase = "FAILED"
        task.failure_reason = str(reason)
        task.finished_sim_time = float(sim_time)
        if evidence:
            task.evidence.update(evidence)
        return task

    def _require(self, task_id: str) -> OperationTask:
        task = self.tasks.get(task_id)
        if task is None:
            raise TaskError(f"未知任务: {task_id}")
        return task

    # ── 报告 ────────────────────────────────────────────────

    def as_dict(self) -> dict:
        return {
            "flow_version": cfg.TASK_FLOW_VERSION,
            # 旧报告字段保留, 便于既有证据读取; 运行时流程以 process_* 为准.
            "flow": list(cfg.TASK_FLOW),
            "process_model_version": (
                self.catalog.version if self.catalog is not None else ""),
            "process_routes": (
                self.catalog.route_lines()
                if self.catalog is not None else []),
            "duplicate_policy": cfg.DUPLICATE_REQUEST_POLICY,
            "capacity": self.capacity,
            "tasks": [task.as_dict() for task in self.all()],
            "rejections": list(self.rejections),
            "withdrawals": list(self.withdrawals),
            "all_done": self.all_done(),
            "any_failed": self.any_failed(),
            "any_blocked": self.any_blocked(),
        }


# Temporary compatibility alias; remove after all callers migrate to
# OperationTask (tracked in the H module naming migration report).
Stage4Task = OperationTask
