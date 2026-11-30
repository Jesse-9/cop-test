"""path_reuse.py — 窄路径复用策略 (PLAN_ONLY / CACHE_ONLY / CACHE_THEN_PLAN).

策略包装控制器最终执行的规划调用:

  - ``PLAN_ONLY``: 始终调用现有 ``LocalPlanner``, 接受后可导出成功路径;
  - ``CACHE_ONLY``: 只回放精确匹配路径, 未命中返回 ``PATH_REPLAY_MISS``;
  - ``CACHE_THEN_PLAN``: 先回放, 未命中时调用现有规划器一次; 计划与阶段
    接受成功后由控制器显式 ``commit()`` 写回.

在线规划成功只生成与 ``MotionPlan`` 关联的待提交记录, 不在 planner 返回时
立即落盘: 控制器必须先完成该动作现有的阶段复核 (例如转运水平高度/姿态
复核), 再调用 :meth:`PathReusePolicy.commit`。被丢弃的候选或复核失败的计划
不会写入路径库.

回放只跳过重复 IK/候选搜索, 不取消执行期联锁。命中后用**当前**动作请求
重建 ``MotionContext`` 并交给原 ``JointStreamExecutor``; 缓存不保存
CoppeliaSim 句柄、旧 context 或旧运行期状态。本模块不修改
``LocalPlanner.plan()`` 的搜索行为, 也不拥有 ``sim.step()``.
"""

from __future__ import annotations

import time
from typing import Callable, Optional, Sequence

from .. import config_motion as cfg
from .branch import wrist_branch
from .path_library import (PATH_REUSE_MODES, PR_DONE, PR_LOOKUP,
                           PR_PLAN_FALLBACK, PR_REPLAY,
                           SUPPORTED_PATH_RECORD_VERSIONS, PathKey,
                           PathLibrary, PathRecord, PathRecordError,
                           goals_digest, motion_config_version,
                           record_from_plan, start_digest)
from .plan_types import (Goal, MotionContext, MotionPlan, MotionSegment,
                         PlanStatus)
from .trajectory import joint_distance

PATH_REUSE_VERSION = "v1_path_reuse_20261128"

# 最终执行运动阶段; 影子规划/lookahead 不经过本策略, 不在此列.
DEFAULT_ENABLED_PHASES = ("APPROACHING", "LIFTING", "TRANSFERRING",
                          "PLACING", "RETREATING")


class PathReusePolicy:
    """在规划器调用点外层执行的路径复用策略.

    ``enabled_phases``/``enabled_units`` 用于限定启用范围: 默认五个最终
    执行阶段全部启用; 传入 ``enabled_units=("A",)`` 可退回单臂试点,
    未启用的状态不会调用本策略。
    """

    def __init__(self, library: PathLibrary, mode: str = "PLAN_ONLY", *,
                 scene_artifact_id: str, robot: str = "UR5",
                 export: bool = False,
                 enabled_phases: Sequence[str] = DEFAULT_ENABLED_PHASES,
                 enabled_units: Optional[Sequence[str]] = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        if mode not in PATH_REUSE_MODES:
            raise ValueError(
                f"未知路径复用模式 {mode!r}; 可选 {PATH_REUSE_MODES}")
        self.library = library
        self.mode = str(mode)
        self.scene_artifact_id = str(scene_artifact_id or "").strip()
        if not self.scene_artifact_id:
            raise ValueError("scene_artifact_id 不能为空; 路径键必须含场景工件 ID")
        self.robot = str(robot)
        self.export = bool(export)
        self.enabled_phases = tuple(str(value) for value in enabled_phases)
        self.enabled_units = (None if enabled_units is None else
                              tuple(str(value) for value in enabled_units))
        self._clock = clock
        self.lookup_count = 0
        self.replay_count = 0
        self.fallback_count = 0
        self.planner_calls = 0
        self.export_saved = 0
        self.export_failed = 0
        self.plan_failed = 0
        self.review_rejected = 0
        self._stats_by_unit: dict[str, dict] = {}
        self._stats_by_phase: dict[str, dict] = {}

    # ── 适用范围 ────────────────────────────────────────────

    def applies(self, unit_id: str, state_name: str) -> bool:
        """当前工位/执行状态是否启用路径复用."""
        if self.enabled_units is not None and \
                str(unit_id) not in self.enabled_units:
            return False
        return str(state_name) in self.enabled_phases

    @staticmethod
    def _empty_unit_stats() -> dict:
        return {
            "lookup": 0,
            "replay": 0,
            "fallback": 0,
            "planner_calls": 0,
            "export_saved": 0,
            "export_failed": 0,
            "plan_failed": 0,
            "review_rejected": 0,
            "lookup_wall_s": 0.0,
            "planner_wall_s": 0.0,
            "last_miss_reason": "",
        }

    @staticmethod
    def _empty_phase_stats() -> dict:
        return {
            "lookup": 0,
            "replay": 0,
            "miss": 0,
            "planner_calls": 0,
            "write": 0,
            "write_failed": 0,
            "failed": 0,
            "rejected": 0,
        }

    def _unit_row(self, unit_id: str) -> dict:
        return self._stats_by_unit.setdefault(
            str(unit_id), self._empty_unit_stats())

    def _phase_row(self, phase: str) -> dict:
        return self._stats_by_phase.setdefault(
            str(phase), self._empty_phase_stats())

    @staticmethod
    def _unit_payload(row: dict) -> dict:
        return {
            "lookup": int(row["lookup"]),
            "replay": int(row["replay"]),
            "fallback": int(row["fallback"]),
            "planner_calls": int(row["planner_calls"]),
            "export_saved": int(row["export_saved"]),
            "export_failed": int(row["export_failed"]),
            "plan_failed": int(row["plan_failed"]),
            "review_rejected": int(row["review_rejected"]),
            "lookup_wall_s": round(float(row["lookup_wall_s"]), 6),
            "planner_wall_s": round(float(row["planner_wall_s"]), 6),
            "last_miss_reason": str(row["last_miss_reason"]),
        }

    @staticmethod
    def _phase_payload(row: dict) -> dict:
        return {key: int(row[key])
                for key in PathReusePolicy._empty_phase_stats()}

    def stats(self, unit_id: Optional[str] = None) -> dict:
        base = {
            "version": PATH_REUSE_VERSION,
            "mode": self.mode,
            "scene": self.scene_artifact_id,
            "export": self.export,
            "last_error": self.library.last_error,
        }
        if unit_id is not None:
            return {
                **base,
                "unit": str(unit_id),
                **self._unit_payload(
                    self._stats_by_unit.get(str(unit_id),
                                            self._empty_unit_stats())),
            }
        rows = {unit: self._unit_payload(row)
                for unit, row in sorted(self._stats_by_unit.items())}
        return {
            **base,
            "lookup": self.lookup_count,
            "replay": self.replay_count,
            "fallback": self.fallback_count,
            "planner_calls": self.planner_calls,
            "export_saved": self.export_saved,
            "export_failed": self.export_failed,
            "plan_failed": self.plan_failed,
            "review_rejected": self.review_rejected,
            "lookup_wall_s": round(sum(
                row["lookup_wall_s"] for row in rows.values()), 6),
            "planner_wall_s": round(sum(
                row["planner_wall_s"] for row in rows.values()), 6),
            "by_unit": rows,
            "by_phase": {phase: self._phase_payload(row)
                         for phase, row in sorted(
                             self._stats_by_phase.items())},
        }

    # ── 规划入口 ────────────────────────────────────────────

    def plan(self, planner, start_q: Sequence[float],
             goals: Sequence[Goal], context: MotionContext, *,
             phase: str, unit_id: str, tool: str, payload: str,
             start_pose: Optional[Sequence[float]] = None,
             **plan_kwargs) -> MotionPlan:
        """按模式回放或调用现有规划器; 支持多目标/多段计划.

        ``phase`` 是稳定阶段/变体标识 (如 ``LIFTING:cartesian``), 与目标
        摘要等一起进入精确键。在线规划成功时只挂起待提交记录, 由控制器
        完成阶段复核后调用 :meth:`commit`; 回放命中不重复生成记录。
        """
        started = self._clock()
        phase_name = str(phase)
        key = PathKey(
            scene=self.scene_artifact_id,
            phase=phase_name,
            unit=str(unit_id),
            robot=self.robot,
            tool=str(tool),
            payload=str(payload),
            start_digest=start_digest(start_q),
            targets_digest=goals_digest(goals),
            motion_version=motion_config_version(),
        )
        phases: list[str] = []
        unit = str(unit_id)
        row = self._unit_row(unit)
        prow = self._phase_row(phase_name)
        miss_reason = ""
        if self.mode != "PLAN_ONLY":
            phases.append(PR_LOOKUP)
            self.lookup_count += 1
            row["lookup"] += 1
            prow["lookup"] += 1
            lookup_started = self._clock()
            record = self.library.get_exact(key)
            lookup_elapsed = max(0.0, self._clock() - lookup_started)
            row["lookup_wall_s"] += lookup_elapsed
            if record is None:
                miss_reason = (self.library.last_error or
                               self.library.explain_miss(key) or
                               "未找到匹配路径记录")
                row["last_miss_reason"] = miss_reason
                prow["miss"] += 1
            else:
                ready, miss_reason = self._replay_ready(
                    record, start_q, context, goals)
                if not ready:
                    row["last_miss_reason"] = miss_reason
                    prow["miss"] += 1
                else:
                    contexts = self._contexts_for_record(
                        record, context, goals)
                    if contexts is None:
                        ready = False
                        miss_reason = "记录段与当前目标序列不一致"
                        row["last_miss_reason"] = miss_reason
                        prow["miss"] += 1
                    else:
                        plan = self._plan_from_record(
                            record, goals, contexts)
                        elapsed = max(0.0, self._clock() - started)
                        plan.wall_s = elapsed
                        plan.timings = _replay_timings()
                        plan.replay = {
                            "version": PATH_REUSE_VERSION,
                            "mode": self.mode,
                            "phase": phase_name,
                            "unit": unit,
                            "record_id": key.path_id(),
                            "record_path": str(self.library.path_for(key)),
                            "original_strategy": record.strategy,
                            "original_status": record.status,
                            "lookup_wall_s": round(lookup_elapsed, 6),
                            "phases": phases + [PR_REPLAY],
                        }
                        self.replay_count += 1
                        row["replay"] += 1
                        prow["replay"] += 1
                        return plan
            if self.mode == "CACHE_ONLY":
                elapsed = max(0.0, self._clock() - started)
                return MotionPlan(
                    PlanStatus.PATH_REPLAY_MISS,
                    message=f"路径缓存未命中: {miss_reason}",
                    wall_s=elapsed,
                    timings=_replay_timings(),
                    plan_source="cache",
                    replay={
                        "version": PATH_REUSE_VERSION,
                        "mode": self.mode,
                        "phase": phase_name,
                        "unit": unit,
                        "record_id": key.path_id(),
                        "miss_reason": miss_reason,
                        "phases": phases,
                    })
            phases.append(PR_PLAN_FALLBACK)
            self.fallback_count += 1
            row["fallback"] += 1

        # 在线规划: 仍只调用一次现有 LocalPlanner, 保持原搜索/检查行为.
        self.planner_calls += 1
        row["planner_calls"] += 1
        prow["planner_calls"] += 1
        planner_started = self._clock()
        try:
            plan = planner.plan(start_q, goals, context,
                                start_pose=start_pose, **plan_kwargs)
        finally:
            row["planner_wall_s"] += max(
                0.0, self._clock() - planner_started)
        plan.plan_source = "online"
        write_enabled = self.write_enabled()
        export_info = {"enabled": write_enabled, "saved": False,
                       "pending": False}
        if write_enabled and plan.ok:
            record = record_from_plan(plan, key, goals=goals)
            if record is not None:
                # 只挂起; 阶段复核通过后由控制器调用 commit().
                plan.pending_path_record = record
                export_info.update(pending=True, record_id=key.path_id())
            else:
                export_info["skipped"] = "record_inconsistent"
        elif write_enabled:
            export_info["skipped"] = "plan_not_ok"
        if not plan.ok:
            self.plan_failed += 1
            row["plan_failed"] += 1
            prow["failed"] += 1
        plan.replay = {
            "version": PATH_REUSE_VERSION,
            "mode": self.mode,
            "phase": phase_name,
            "unit": unit,
            "record_id": key.path_id(),
            "fallback_reason": miss_reason if PR_PLAN_FALLBACK in phases
            else "",
            "phases": phases,
            "export": export_info,
        }
        return plan

    def commit(self, plan: MotionPlan) -> dict:
        """阶段复核通过后写入挂起记录; 幂等, 无挂起记录时原样返回信息.

        控制器只对最终接受并即将执行的计划调用本方法; 被丢弃的转运候选、
        复核失败或规划失败的计划不应调用.
        """
        replay = plan.replay if isinstance(plan.replay, dict) else {}
        info = dict(replay.get("export") or
                    {"enabled": False, "saved": False, "pending": False})
        record = getattr(plan, "pending_path_record", None)
        if record is None:
            return info
        plan.pending_path_record = None
        unit = str(record.key.unit)
        phase = str(record.key.phase)
        row = self._unit_row(unit)
        prow = self._phase_row(phase)
        try:
            path = self.library.put(record)
        except (OSError, PathRecordError) as exc:
            error = f"{type(exc).__name__}: {exc}"
            info.update(saved=False, pending=False, error=error)
            self.export_failed += 1
            row["export_failed"] += 1
            prow["write_failed"] += 1
        else:
            info.update(saved=True, pending=False, path=str(path))
            self.export_saved += 1
            row["export_saved"] += 1
            prow["write"] += 1
        replay["export"] = info
        plan.replay = replay
        return dict(info)

    def reject(self, plan: MotionPlan, reason: str = "") -> None:
        """记录阶段复核拒绝并丢弃挂起记录; 被拒计划不得再 ``commit``.

        用于规划成功但未通过现有阶段复核的候选 (如转运水平高度/姿态
        复核). 回放命中的记录被拒同样计数; 本方法不删除路径库旧记录.
        """
        if plan is None:
            return
        plan.pending_path_record = None
        replay = plan.replay if isinstance(plan.replay, dict) else {}
        phase = str(replay.get("phase") or "")
        if phase:
            self._phase_row(phase)["rejected"] += 1
        unit = str(replay.get("unit") or "")
        if unit:
            self._unit_row(unit)["review_rejected"] += 1
        self.review_rejected += 1
        reason_text = str(reason or "阶段复核失败")
        export = replay.get("export")
        if isinstance(export, dict):
            export["pending"] = False
            export["rejected"] = reason_text
        replay["review_rejected"] = reason_text
        plan.replay = replay

    def write_enabled(self) -> bool:
        """``CACHE_THEN_PLAN`` 未命中后总是写回; ``PLAN_ONLY`` 由 export 控制."""
        if self.mode == "CACHE_THEN_PLAN":
            return True
        return self.mode == "PLAN_ONLY" and self.export

    # ── 回放条件 ────────────────────────────────────────────

    def _replay_ready(self, record: PathRecord,
                      start_q: Sequence[float],
                      context: MotionContext,
                      goals: Sequence[Goal]) -> tuple[bool, str]:
        if record.format_version not in SUPPORTED_PATH_RECORD_VERSIONS:
            return False, "记录版本不匹配"
        if record.targets and len(record.targets) != len(goals):
            return False, (f"记录目标数 {len(record.targets)} != 当前 "
                           f"{len(goals)}")
        if len(start_q) != len(record.start_q):
            return False, "起始关节维度与记录不一致"
        deviation = joint_distance(start_q, record.start_q)
        if deviation > cfg.EXEC_JOINT_TOL:
            return False, (f"起始关节偏差 {deviation:.4f} rad > "
                           f"{cfg.EXEC_JOINT_TOL:.4f} rad")
        anchor, margin = wrist_branch(start_q)
        if margin < cfg.WRIST_BRANCH_MARGIN:
            return False, (f"起始构型腕部裕量 {margin:.3f} rad < "
                           f"{cfg.WRIST_BRANCH_MARGIN:.3f} rad")
        if record.branch_anchor is not None and anchor != record.branch_anchor:
            return False, (f"起始腕部分支 {anchor} != 记录 "
                           f"{record.branch_anchor}")
        if context.branch is not None and \
                record.branch_anchor is not None and \
                context.branch != record.branch_anchor:
            return False, (f"上下文腕部分支 {context.branch} != 记录 "
                           f"{record.branch_anchor}")
        if self._contexts_for_record(record, context, goals) is None:
            return False, "记录段与当前目标序列不一致"
        return True, ""

    def _contexts_for_record(self, record: PathRecord,
                             context: MotionContext,
                             goals: Sequence[Goal]
                             ) -> Optional[list[MotionContext]]:
        """按记录段顺序重建逐 waypoint 上下文; 段/目标不匹配返回 ``None``.

        目标段的上下文使用当前 goal 的接触/姿态标志, 与
        ``LocalPlanner._attempt()`` 构造一致; 中转段沿用基础上下文.
        这样多目标回放不会把最后一个目标的接触许可套到所有 waypoint.
        """
        contexts = [context]
        goal_index = 0
        for row in record.segments:
            count = int(row["waypoint_count"])
            name = str(row["name"])
            if name.startswith("transit_"):
                segment_context = context
            else:
                if goal_index >= len(goals):
                    return None
                goal = goals[goal_index]
                if str(goal.name) != name:
                    return None
                segment_context = context.with_flags(
                    goal_pose=list(goal.pose),
                    allow_target_contact=bool(goal.allow_target_contact),
                    allow_final_load_contact=bool(
                        goal.allow_final_load_contact))
                goal_index += 1
            contexts.extend([segment_context] * count)
        if goal_index != len(goals):
            return None
        if len(contexts) != len(record.waypoints):
            return None
        return contexts

    def _plan_from_record(self, record: PathRecord,
                          goals: Sequence[Goal],
                          contexts: Sequence[MotionContext]) -> MotionPlan:
        """用当前实时 context 和目标重建可执行计划."""
        waypoints = [[float(v) for v in q] for q in record.waypoints]
        segments: list[MotionSegment] = []
        index = 0
        for row in record.segments:
            count = int(row["waypoint_count"])
            q_start = list(waypoints[index])
            index += count
            segments.append(MotionSegment(
                name=str(row["name"]),
                q_start=q_start,
                q_end=list(waypoints[index]),
                cartesian=bool(row.get("cartesian", False)),
                samples=0,
                waypoint_count=count,
                target_pose=(None if row.get("target_pose") is None else
                             [float(v) for v in row["target_pose"]]),
                lock_joint=row.get("lock_joint"),
                lock_value=row.get("lock_value"),
                lock_tol=row.get("lock_tol"),
            ))
        goal = goals[-1]
        return MotionPlan(
            PlanStatus.OK,
            waypoints=waypoints,
            segments=segments,
            contexts=list(contexts),
            message=(f"路径回放: 记录 {record.key.path_id()} "
                     f"(原策略 {record.strategy})"),
            goal_pose=list(goal.pose),
            final_contact=bool(goal.final_contact),
            allow_final_load_contact=bool(goal.allow_final_load_contact),
            strict_orientation=bool(goal.strict_orientation),
            strategy="replay",
            branch_anchor=record.branch_anchor,
            lock_policy=record.lock_policy,
            locked_segments=list(record.locked_segments),
            metrics={
                "replay": {
                    "record_id": record.key.path_id(),
                    "original_strategy": record.strategy,
                    "points": len(waypoints),
                },
                "totals": {"points": len(waypoints)},
            },
            plan_source="cache",
        )


def mark_replay_done(plan: MotionPlan) -> None:
    """执行完成时补 ``PR_DONE``; 不改变计划路径或执行指标."""
    if not plan.replay:
        return
    phases = list(plan.replay.get("phases") or [])
    if PR_DONE not in phases:
        phases.append(PR_DONE)
    plan.replay["phases"] = phases


def _replay_timings() -> dict:
    """回放不执行搜索/复核/后处理/诊断; 查找耗时在 replay 中."""
    return {
        "search_wall_s": 0.0,
        "verify_wall_s": 0.0,
        "postprocess_wall_s": 0.0,
        "diagnostics_wall_s": 0.0,
    }


__all__ = ["DEFAULT_ENABLED_PHASES", "PATH_REUSE_VERSION",
           "PathReusePolicy", "mark_replay_done"]