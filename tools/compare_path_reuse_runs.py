"""compare_path_reuse_runs.py — 对比两次 v1 运行的路径复用/运动计时.

用法::

    python tools/compare_path_reuse_runs.py \
        --run1 docs/implementation/runs/v1_run_full_flow_run1.json \
        --run2 docs/implementation/runs/v1_run_full_flow_run2.json \
        --out docs/implementation/runs/all_phase_reuse_comparison.json

只读取 `flexible-factory run` 生成的 JSON 报告, 不连接 CoppeliaSim。
输出按阶段/按状态/按臂的回放、回退、规划计数、规划墙钟、命令数、
执行步数和 TCP 终点误差摘要; 完整报告仍留在 Git 忽略的 runs/ 目录.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Iterable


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
        "plan_wall_s": float(plan.get("wall_s") or 0.0),
        "commands": int(totals.get("commands") or 0),
        "steps": int(totals.get("steps") or 0),
        "sim_duration_s": float(totals.get("sim_duration") or 0.0),
        "tv_total": float(totals.get("tv_total") or 0.0),
        "max_step": float(totals.get("max_step") or 0.0),
        "tcp_error_pos": pos,
        "tcp_error_ang": ang,
    }


def _aggregate(rows: list[dict]) -> dict:
    by_state: dict[str, dict] = {}
    by_source: dict[str, int] = defaultdict(int)
    for row in rows:
        by_source[str(row["plan_source"] or "")] += 1
        state = str(row["state"] or "")
        bucket = by_state.setdefault(state, {
            "motions": 0, "online": 0, "cache": 0,
            "search_wall_s": 0.0, "verify_wall_s": 0.0,
            "postprocess_wall_s": 0.0, "plan_wall_s": 0.0,
            "commands": 0, "steps": 0, "sim_duration_s": 0.0,
            "tv_total": 0.0, "max_tcp_error_pos": 0.0,
            "max_tcp_error_ang": 0.0,
        })
        bucket["motions"] += 1
        if row["plan_source"] == "online":
            bucket["online"] += 1
        elif row["plan_source"] == "cache":
            bucket["cache"] += 1
        for key in ("search_wall_s", "verify_wall_s",
                    "postprocess_wall_s", "plan_wall_s", "sim_duration_s",
                    "tv_total"):
            bucket[key] += float(row[key])
        for key in ("commands", "steps"):
            bucket[key] += int(row[key])
        pos = row["tcp_error_pos"]
        ang = row["tcp_error_ang"]
        if not math.isnan(pos):
            bucket["max_tcp_error_pos"] = max(
                bucket["max_tcp_error_pos"], pos)
        if not math.isnan(ang):
            bucket["max_tcp_error_ang"] = max(
                bucket["max_tcp_error_ang"], ang)
    for bucket in by_state.values():
        for key in list(bucket):
            if isinstance(bucket[key], float):
                bucket[key] = round(bucket[key], 6)
    return {"by_state": dict(sorted(by_state.items())),
            "motion_sources": dict(sorted(by_source.items()))}


def _summary(report: dict) -> dict:
    result = (report.get("results") or [{}])[0]
    acceptance = result.get("acceptance") or {}
    coordinator = result.get("coordinator") or {}
    motions = [_motion_row(row) for row in _motions(report)]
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
        "motion_aggregate": _aggregate(motions),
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
    args = parser.parse_args()
    run1 = _summary(_read(Path(args.run1)))
    run2 = _summary(_read(Path(args.run2)))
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