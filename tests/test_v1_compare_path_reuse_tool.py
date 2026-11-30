"""路径复用对比工具的纯逻辑测试 (不连接 CoppeliaSim)."""

from __future__ import annotations

import importlib.util
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(
        name, _ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


compare = _load("compare_path_reuse_runs",
                "tools/compare_path_reuse_runs.py")


def _work(**kwargs) -> dict:
    values = {"ik_calls": 0, "ik_seeds": 0, "ik_candidates": 0,
              "ik_wall_s": 0.0, "fk_queries": 0, "fk_wall_s": 0.0,
              "link_queries": 0, "link_wall_s": 0.0,
              "config_checks": 0, "check_hits": 0,
              "segment_checks": 0, "collision_wall_s": 0.0,
              "distance_queries": 0, "distance_wall_s": 0.0}
    values.update(kwargs)
    return values


def _motion(state: str, *, plan_source: str, plan: dict,
            replay: dict | None = None) -> dict:
    return {
        "state": state,
        "status": "DONE",
        "plan_source": plan_source,
        "plan": plan,
        "replay": replay or {},
        "execution": {"totals": {"commands": 2, "steps": 5,
                                 "sim_duration": 1.0,
                                 "tv_total": 0.5, "max_step": 0.1}},
        "tcp_pose": [0.0, 0.0, 0.7, 0.0, 0.0, 0.0, 1.0],
    }


def _report() -> dict:
    transfer_work = _work(ik_calls=4, config_checks=20, check_hits=8,
                          segment_checks=6, ik_wall_s=0.4,
                          collision_wall_s=0.8, fk_queries=12,
                          fk_wall_s=0.2, distance_queries=2,
                          distance_wall_s=0.1)
    transfer = _motion(
        "TRANSFERRING", plan_source="online",
        plan={
            "status": "DIRECT_OK", "wall_s": 4.0,
            "strategy": "free:direct",
            "transfer_path": "horizontal_detour_+0.30",
            "timings": {"search_wall_s": 1.0, "verify_wall_s": 2.0,
                        "postprocess_wall_s": 1.0,
                        "diagnostics_wall_s": 0.5},
            "work": transfer_work,
            "attempts": [{
                "strategy": "free:direct", "status": "DIRECT_OK",
                "message": "ok", "wall_s": 4.5, "search_wall_s": 1.0,
                "postprocess_wall_s": 1.0, "verify_wall_s": 2.0,
                "diagnostics_wall_s": 0.5, "verify_runs": 1,
                "work": transfer_work,
            }],
            "transfer_variants": [
                {"variant": "horizontal_direct", "status": "IK_FAILED",
                 "wall_s": 3.0, "plan_wall_s": 3.0,
                 "horizontal_wall_s": 0.0, "timings": {},
                 "work": {"ik_calls": 3}},
                {"variant": "horizontal_detour_+0.30",
                 "status": "DIRECT_OK", "wall_s": 1.0,
                 "plan_wall_s": 0.9, "horizontal_wall_s": 0.1,
                 "timings": {"search_wall_s": 0.5,
                             "verify_wall_s": 0.3,
                             "postprocess_wall_s": 0.1},
                 "work": {"config_checks": 5}},
            ],
            "goal_pose": [0.0, 0.0, 0.7, 0.0, 0.0, 0.0, 1.0],
        })
    placing = _motion(
        "PLACING", plan_source="cache",
        plan={"status": "OK", "wall_s": 0.02, "strategy": "replay"},
        replay={"phase": "PLACING:place", "phases": ["PR_LOOKUP",
                                                     "PR_REPLAY"]})
    return {
        "all_ok": True,
        "results": [{
            "ok": True, "steps": 10, "sim_time": 6.0,
            "acceptance": {"ok": True, "tasks_done": True,
                           "any_safety_latch": False},
            "coordinator": {
                "frozen": False, "aborted": False,
                "controller_history": [
                    {"unit_id": "A",
                     "summary": {"motion": [transfer, placing]}},
                ],
            },
        }],
        "path_reuse": {"lookup": 2},
    }


def test_summary_aggregates_unit_phase_variant_and_work():
    summary = compare._summary(_report(), top=5)
    aggregate = summary["motion_aggregate"]

    assert aggregate["by_unit"]["A"]["motions"] == 2
    assert aggregate["by_unit"]["A"]["online"] == 1
    assert aggregate["by_unit"]["A"]["cache"] == 1
    assert aggregate["by_source"]["online"]["plan_wall_s"] == 4.0
    assert aggregate["by_source"]["online"]["diagnostics_wall_s"] == 0.5
    assert aggregate["by_variant"]["horizontal_detour_+0.30"][
        "motions"] == 1
    assert aggregate["by_phase"]["PLACING:place"]["motions"] == 1

    state = aggregate["by_state"]["TRANSFERRING"]
    assert state["work"]["config_checks"] == 20
    assert state["work"]["check_hits"] == 8
    assert state["work"]["fk_queries"] == 12
    assert state["attempts"] == 1
    assert state["failed_attempts"] == 0


def test_top_candidates_rank_success_and_failure_separately():
    summary = compare._summary(_report(), top=5)
    aggregate = summary["motion_aggregate"]
    success = aggregate["top_success_candidates"]
    failure = aggregate["top_failure_candidates"]

    assert success[0]["kind"] == "attempt"
    assert success[0]["wall_s"] == 4.5
    assert success[0]["diagnostics_wall_s"] == 0.5
    assert any(row["kind"] == "transfer_variant"
               and row["strategy"] == "horizontal_detour_+0.30"
               for row in success)
    assert [row["strategy"] for row in failure] == ["horizontal_direct"]
    assert failure[0]["wall_s"] == 3.0


def test_old_report_without_work_fields_still_summarizes():
    report = _report()
    motion = report["results"][0]["coordinator"]["controller_history"][0][
        "summary"]["motion"][0]
    motion["plan"].pop("work")
    motion["plan"].pop("attempts")
    motion["plan"].pop("transfer_variants")
    summary = compare._summary(report, top=5)
    aggregate = summary["motion_aggregate"]
    assert aggregate["by_state"]["TRANSFERRING"]["work"]["ik_calls"] == 0
    assert aggregate["top_success_candidates"] == []
    assert aggregate["top_failure_candidates"] == []