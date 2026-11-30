"""compare_path_reuse_runs.py — 对比两次 v1 运行的路径复用/运动计时.

用法::

    python tools/compare_path_reuse_runs.py \
        --run1 docs/implementation/runs/v1_run_full_flow_run1.json \
        --run2 docs/implementation/runs/v1_run_full_flow_run2.json \
        --out docs/implementation/runs/all_phase_reuse_comparison.json

只读取 `flexible-factory run` 生成的 JSON 报告, 不连接 CoppeliaSim。
输出按阶段/状态/臂/变体/规划来源的回放、回退、规划计数、搜索/后处理/
复核/诊断墙钟、命令数、执行步数、IK/碰撞/净距工作计数和 TCP 终点误差
摘要, 并列出最昂贵的成功/失败候选 (`--top`); 完整报告仍留在 Git 忽略的
runs/ 目录.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Iterable

_OK_STATUSES = frozenset({"OK", "DIRECT_OK", "AVOIDED"})
# PlanBudget.work_dict() 字段; 旧报告缺少这些字段时按 0 处理.
_WORK_FIELDS = (
    "ik_calls", "ik_seeds", "ik_candidates", "ik_wall_s",
    "fk_queries", "fk_wall_s", "link_queries", "link_wall_s",
    "config_checks", "check_hits", "segment_checks", "collision_wall_s",
    "distance_queries", "distance_wall_s",
)
_ATTEMPT_FIELDS = (
    "strategy", "status", "message", "wall_s", "search_wall_s",
    "postprocess_wall_s", "verify_wall_s", "diagnostics_wall_s",
    "verify_runs", "recovered",
)


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _quat_angle(a: Iterable[float], b: Iterable[float]) -> float:
    a = [float(v) for v in a]
    b = [float(v) for v in b]
    dot = abs(sum(x * y for x, y in zip(a, b)))
    dot = min(1.0, max(-1.0, dot))
    return 2.0 * math.acos(dot)


def _motions(report: dict) -> list[dict]:
    result = (report.get("results") or [{}])[0]
    coordinator = result.get("coordinator") or {}
    rows = []
    for entry in coordinator.get("controller_history") or []:
        unit = str(entry.get("unit_id") or "")
        for motion in (entry.get("summary") or {}).get("motion") or []:
            rows.append({"unit": unit, **motion})
    return rows


def _target_error(motion: dict) -> tuple[float, float]:
    plan = motion.get("plan") or {}
    goal = plan.get("goal_pose")
    tcp = motion.get("tcp_pose")
    if goal is None or tcp is None:
        return float("nan"), float("nan")
    return (math.dist(tcp[:3], goal[:3]),
            _quat_angle(tcp[3:7], goal[3:7]))


def _work_values(work: dict) -> dict:
    work = work or {}
    return {key: work.get(key) or 0 for key in _WORK_FIELDS}


def _compact_attempt(attempt: dict) -> dict:
    row = {key: attempt.get(key) for key in _ATTEMPT_FIELDS}
    row["work"] = _work_values(attempt.get("work"))
    return row


def _compact_variant(variant: dict) -> dict:
    return {
        "variant": variant.get("variant"),
        "status": variant.get("status"),
        "plan_source": variant.get("plan_source"),
        "wall_s": variant.get("wall_s"),
        "plan_wall_s": variant.get("plan_wall_s"),
        "horizontal_wall_s": variant.get("horizontal_wall_s"),
        "horizontal_ok": variant.get("horizontal_ok"),
        "max_z": variant.get("max_z"),
        "max_ang": variant.get("max_ang"),
        "timings": variant.get("timings") or {},
        "work": _work_values(variant.get("work")),
    }


def _motion_row(motion: dict) -> dict:
    plan = motion.get("plan") or {}
    execution = motion.get("execution") or {}
    totals = execution.get("totals") or {}
    timings = plan.get("timings") or {}
    replay = motion.get("replay") or {}
    pos, ang = _target_error(motion)
    return {
        "unit": motion.get("unit"),
        "state": motion.get("state"),
        "phase": str(replay.get("phase") or motion.get("state") or ""),
        "variant": str(plan.get("transfer_path")
                       or plan.get("strategy") or ""),
        "status": motion.get("status"),
        "plan_source": motion.get("plan_source"),
        "transfer_path": plan.get("transfer_path", ""),
        "strategy": plan.get("strategy", ""),
        "replay_phases": list(replay.get("phases") or []),
        "record_id": replay.get("record_id", ""),
        "search_wall_s": float(timings.get("search_wall_s") or 0.0),
        "verify_wall_s": float(timings.get("verify_wall_s") or 0.0),
        "postprocess_wall_s": float(
            timings.get("postprocess_wall_s") or 0.0),
        "diagnostics_wall_s": float(
            timings.get("diagnostics_wall_s") or 0.0),
        "plan_wall_s": float(plan.get("wall_s") or 0.0),
        "commands": int(totals.get("commands") or 0),
        "steps": int(totals.get("steps") or 0),
        "sim_duration_s": float(totals.get("sim_duration") or 0.0),
        "tv_total": float(totals.get("tv_total") or 0.0),
        "max_step": float(totals.get("max_step") or 0.0),
        "tcp_error_pos": pos,
        "tcp_error_ang": ang,
        "work": _work_values(plan.get("work")),
        "attempts": [_compact_attempt(attempt)
                     for attempt in plan.get("attempts") or []],
        "transfer_variants": [_compact_variant(variant)
                              for variant in
                              plan.get("transfer_variants") or []],
    }


def _empty_bucket() -> dict:
    return {
        "motions": 0, "online": 0, "cache": 0,
        "search_wall_s": 0.0, "verify_wall_s": 0.0,
        "postprocess_wall_s": 0.0, "diagnostics_wall_s": 0.0,
        "plan_wall_s": 0.0,
        "commands": 0, "steps": 0, "sim_duration_s": 0.0,
        "tv_total": 0.0, "max_tcp_error_pos": 0.0,
        "max_tcp_error_ang": 0.0,
        "attempts": 0, "failed_attempts": 0,
        "work": {},
    }


def _aggregate(rows: list[dict], key: str) -> dict:
    """按 ``key`` 聚合运动耗时与工作量; 键为空也保留为独立桶."""
    buckets: dict[str, dict] = {}
    for row in rows:
        bucket = buckets.setdefault(str(row.get(key) or ""),
                                    _empty_bucket())
        bucket["motions"] += 1
        if row["plan_source"] == "online":
            bucket["online"] += 1
        elif row["plan_source"] == "cache":
            bucket["cache"] += 1
        for name in ("search_wall_s", "verify_wall_s",
                     "postprocess_wall_s", "diagnostics_wall_s",
                     "plan_wall_s", "sim_duration_s", "tv_total"):
            bucket[name] += float(row[name])
        for name in ("commands", "steps"):
            bucket[name] += int(row[name])
        pos = row["tcp_error_pos"]
        ang = row["tcp_error_ang"]
        if not math.isnan(pos):
            bucket["max_tcp_error_pos"] = max(
                bucket["max_tcp_error_pos"], pos)
        if not math.isnan(ang):
            bucket["max_tcp_error_ang"] = max(
                bucket["max_tcp_error_ang"], ang)
        work = row.get("work") or {}
        for name in _WORK_FIELDS:
            bucket["work"][name] = (bucket["work"].get(name, 0)
                                    + work.get(name, 0))
        attempts = row.get("attempts") or []
        bucket["attempts"] += len(attempts)
        bucket["failed_attempts"] += sum(
            1 for attempt in attempts
            if str(attempt.get("status") or "") not in _OK_STATUSES)
    for bucket in buckets.values():
        for name in list(bucket):
            if isinstance(bucket[name], float):
                bucket[name] = round(bucket[name], 6)
        bucket["work"] = {
            name: (round(float(value), 6) if isinstance(value, float)
                   else int(value))
            for name, value in bucket["work"].items()}
    return dict(sorted(buckets.items()))


def _candidates(motions: list[dict]) -> list[dict]:
    """汇总规划尝试和转运变体, 供成功/失败候选耗时排序."""
    rows = []
    for motion in motions:
        base = {name: motion.get(name)
                for name in ("unit", "state", "phase", "variant",
                             "plan_source")}
        for attempt in motion.get("attempts") or []:
            rows.append({
                **base,
                "kind": "attempt",
                **{name: attempt.get(name) for name in _ATTEMPT_FIELDS},
                "work": attempt.get("work") or {},
            })
        for variant in motion.get("transfer_variants") or []:
            timings = variant.get("timings") or {}
            rows.append({
                **base,
                "kind": "transfer_variant",
                "strategy": variant.get("variant"),
                "status": variant.get("status"),
                "message": None,
                "wall_s": float(variant.get("wall_s") or 0.0),
                "search_wall_s": timings.get("search_wall_s"),
                "postprocess_wall_s": timings.get("postprocess_wall_s"),
                "verify_wall_s": timings.get("verify_wall_s"),
                "verify_runs": None,
                "recovered": None,
                "work": variant.get("work") or {},
            })
    return rows


def _top_candidates(candidates: list[dict], ok: bool,
                    limit: int) -> list[dict]:
    rows = [row for row in candidates
            if (str(row.get("status") or "") in _OK_STATUSES) is ok]
    rows.sort(key=lambda row: float(row.get("wall_s") or 0.0),
              reverse=True)
    return rows[:max(0, int(limit))]


def _summary(report: dict, top: int = 10) -> dict:
    result = (report.get("results") or [{}])[0]
    acceptance = result.get("acceptance") or {}
    coordinator = result.get("coordinator") or {}
    motions = [_motion_row(row) for row in _motions(report)]
    candidates = _candidates(motions)
    sources: dict[str, int] = defaultdict(int)
    for row in motions:
        sources[str(row["plan_source"] or "")] += 1
    path_reuse = dict(report.get("path_reuse") or {})
    path_reuse.update(result.get("path_reuse") or {})
    return {
        "all_ok": bool(report.get("all_ok")),
        "run_ok": bool(result.get("ok")),
        "steps": int(result.get("steps") or 0),
        "sim_time": float(result.get("sim_time") or 0.0),
        "acceptance": {
            "ok": bool(acceptance.get("ok")),
            "tasks_done": bool(acceptance.get("tasks_done")),
            "frozen": bool(coordinator.get("frozen")),
            "aborted": bool(coordinator.get("aborted")),
            "any_safety_latch": bool(acceptance.get("any_safety_latch")),
            "order_status": acceptance.get("order_status"),
            "final_count": acceptance.get("final_count"),
        },
        "path_reuse": path_reuse,
        "motions": motions,
        "motion_aggregate": {
            "by_state": _aggregate(motions, "state"),
            "by_unit": _aggregate(motions, "unit"),
            "by_phase": _aggregate(motions, "phase"),
            "by_variant": _aggregate(motions, "variant"),
            "by_source": _aggregate(motions, "plan_source"),
            "motion_sources": dict(sorted(sources.items())),
            "top_success_candidates": _top_candidates(
                candidates, True, top),
            "top_failure_candidates": _top_candidates(
                candidates, False, top),
        },
    }


def _compare(run1: dict, run2: dict) -> dict:
    r1 = run1["path_reuse"]
    r2 = run2["path_reuse"]
    phases = sorted(set(r1.get("by_phase") or {})
                    | set(r2.get("by_phase") or {}))
    rows = []
    for phase in phases:
        a = (r1.get("by_phase") or {}).get(phase) or {}
        b = (r2.get("by_phase") or {}).get(phase) or {}
        rows.append({
            "phase": phase,
            "run1": a,
            "run2": b,
        })
    # 规划墙钟只在汇总/按臂统计中可见; 按阶段计数用于命中/回退对比.
    return {
        "run1_lookup": r1.get("lookup"),
        "run1_replay": r1.get("replay"),
        "run1_fallback": r1.get("fallback"),
        "run1_planner_calls": r1.get("planner_calls"),
        "run1_planner_wall_s": r1.get("planner_wall_s"),
        "run1_export_saved": r1.get("export_saved"),
        "run2_lookup": r2.get("lookup"),
        "run2_replay": r2.get("replay"),
        "run2_fallback": r2.get("fallback"),
        "run2_planner_calls": r2.get("planner_calls"),
        "run2_planner_wall_s": r2.get("planner_wall_s"),
        "run2_export_saved": r2.get("export_saved"),
        "run2_lookup_wall_s": r2.get("lookup_wall_s"),
        "planner_wall_saved_s": round(
            float(r1.get("planner_wall_s") or 0.0)
            - float(r2.get("planner_wall_s") or 0.0), 6),
        "by_phase": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run1", required=True)
    parser.add_argument("--run2", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--top", type=int, default=10,
                        help="输出最昂贵成功/失败候选的条数")
    args = parser.parse_args()
    run1 = _summary(_read(Path(args.run1)), top=args.top)
    run2 = _summary(_read(Path(args.run2)), top=args.top)
    payload = {
        "run1_report": str(Path(args.run1)),
        "run2_report": str(Path(args.run2)),
        "run1": run1,
        "run2": run2,
        "comparison": _compare(run1, run2),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2,
                              sort_keys=True), encoding="utf-8")
    print(json.dumps({
        "out": str(out),
        "run1": {k: run1[k] for k in ("all_ok", "steps", "sim_time")},
        "run2": {k: run2[k] for k in ("all_ok", "steps", "sim_time")},
        "comparison": {k: v for k, v in payload["comparison"].items()
                       if k != "by_phase"},
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())