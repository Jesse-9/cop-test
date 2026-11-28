"""固定动作路径复用: 记录版本、精确匹配与三种模式 (不需要 CoppeliaSim)."""

from __future__ import annotations

import json
import math

import pytest

from flexible_factory.simulation import config_motion as cfg
from flexible_factory.simulation.motion.contact import LocalBox, contact_pose
from flexible_factory.simulation.motion.path_library import (
    PATH_RECORD_VERSION, PR_LOOKUP, PR_PLAN_FALLBACK, PR_REPLAY,
    SUPPORTED_PATH_RECORD_VERSIONS, PathKey, PathLibrary, PathRecord,
    PathRecordError, goals_digest, motion_config_version,
    record_from_plan, start_digest)
from flexible_factory.simulation.motion.path_reuse import (
    DEFAULT_ENABLED_PHASES, PathReusePolicy, mark_replay_done)
from flexible_factory.simulation.motion.plan_types import (
    Goal, MotionContext, MotionPlan, MotionSegment, PlanStatus)
from flexible_factory.simulation.unit_controller_base import UnitTaskState
from flexible_factory.simulation.unit_controller import FlowUnitController
from flexible_factory.simulation.unit_controller_motion import (
    MotionUnitController, lift_pose)

SCENE = "v1/L5_UFLOW/v001_test"
PHASE = "PLACING:place"
START_Q = [0.10, -0.20, 0.30, 0.0, math.pi / 2, 0.0]
START_POSE = [0.2, 0.1, 0.5, 0.0, 0.0, 0.0, 1.0]
GOAL_POSE = [0.3, 0.1, 0.4, 0.0, 0.0, 0.0, 1.0]
PAYLOAD = "box:test"
TOOL = "UR5+suction_pad:cup=0.0236"


def make_goal(pose=None, lock_joint=0):
    return Goal("place", list(pose or GOAL_POSE), cartesian=True,
                strict_orientation=True, allow_final_load_contact=True,
                lock_joint=lock_joint)


def make_context():
    return MotionContext(phase="PLACE", target_handle=-1, carrying=True)


def make_plan(start_q=None, goals=None):
    start = [float(v) for v in (start_q or START_Q)]
    goal = (goals or [make_goal()])[-1]
    q0 = list(start)
    q1 = list(start)
    q1[0] += 0.05
    q2 = list(start)
    q2[0] += 0.10
    segment = MotionSegment(
        goal.name, q0, q2, cartesian=bool(goal.cartesian),
        samples=2, waypoint_count=2,
        target_pose=list(goal.pose), lock_joint=goal.lock_joint,
        lock_value=q0[goal.lock_joint] if goal.lock_joint is not None else None,
        lock_tol=goal.lock_tol if goal.lock_joint is not None else None)
    return MotionPlan(
        PlanStatus.DIRECT_OK, waypoints=[q0, q1, q2], segments=[segment],
        goal_pose=list(goal.pose), final_contact=goal.final_contact,
        strict_orientation=goal.strict_orientation,
        allow_final_load_contact=goal.allow_final_load_contact,
        strategy="direct", branch_anchor="positive",
        lock_policy="lock" if goal.lock_joint is not None else "free",
        locked_segments=["place"] if goal.lock_joint is not None else [],
        samples=7, configs=9, wall_s=0.01)


def make_multi_goal_plan(goals, start_q=None):
    start = [float(v) for v in (start_q or START_Q)]
    q0 = list(start)
    q1 = list(start)
    q1[0] += 0.05
    q2 = list(q1)
    q2[0] += 0.05
    segments = [
        MotionSegment(str(goals[0].name), q0, q1, waypoint_count=1,
                      target_pose=list(goals[0].pose)),
        MotionSegment(str(goals[1].name), q1, q2, waypoint_count=1,
                      target_pose=list(goals[1].pose)),
    ]
    return MotionPlan(
        PlanStatus.DIRECT_OK, waypoints=[q0, q1, q2], segments=segments,
        contexts=[make_context()] * 3,
        goal_pose=list(goals[-1].pose),
        final_contact=bool(goals[-1].final_contact),
        strict_orientation=bool(goals[-1].strict_orientation),
        allow_final_load_contact=bool(goals[-1].allow_final_load_contact),
        strategy="direct", branch_anchor="positive", lock_policy="free",
        samples=5, configs=5, wall_s=0.01)


class FakePlanner:
    def __init__(self):
        self.calls = 0

    def plan(self, start_q, goals, context, **kwargs):
        self.calls += 1
        return make_plan(start_q, goals)


def key_for(start_q=None, goals=None, **kwargs):
    start = [float(v) for v in (start_q or START_Q)]
    return PathKey(
        scene=kwargs.get("scene", SCENE),
        phase=kwargs.get("phase", PHASE),
        unit=kwargs.get("unit", "A"),
        robot=kwargs.get("robot", "UR5"),
        tool=kwargs.get("tool", TOOL),
        payload=kwargs.get("payload", PAYLOAD),
        start_digest=start_digest(start),
        targets_digest=goals_digest(goals or [make_goal()]),
        motion_version=motion_config_version())


def policy(library, mode, **kwargs):
    kwargs.setdefault("scene_artifact_id", SCENE)
    kwargs.setdefault("enabled_units", ("A",))
    return PathReusePolicy(library, mode, **kwargs)


def run(policy_obj, planner, goals=None, start_q=None, context=None,
        **overrides):
    kwargs = {"phase": PHASE, "unit_id": "A", "tool": TOOL,
              "payload": PAYLOAD, "start_pose": START_POSE,
              "direct_only": True, "wall_s": 10.0}
    kwargs.update(overrides)
    return policy_obj.plan(planner, start_q or START_Q,
                           goals or [make_goal()],
                           context or make_context(), **kwargs)


# ── 记录读写 ────────────────────────────────────────────────

def test_record_roundtrip_preserves_waypoints_and_static_fields(tmp_path):
    library = PathLibrary(tmp_path)
    key = key_for()
    plan = make_plan()
    record = record_from_plan(plan, key, goals=[make_goal()])
    assert record is not None
    path = library.put(record)
    loaded = library.get_exact(key)
    assert loaded is not None
    assert loaded.waypoints == [[round(float(v), 6) for v in q]
                                for q in plan.waypoints]
    assert loaded.segments[0]["name"] == "place"
    assert loaded.segments[0]["waypoint_count"] == 2
    assert loaded.branch_anchor == "positive"
    assert loaded.format_version == PATH_RECORD_VERSION
    assert [row["name"] for row in loaded.targets] == ["place"]
    assert loaded.targets[0]["allow_final_load_contact"] is True
    assert path.parent.name == "PLACING_place"
    assert path.parent.parent.name == "v1_L5_UFLOW_v001_test"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "contexts" not in data
    assert "handle" not in path.read_text(encoding="utf-8")


def test_record_with_inconsistent_segment_counts_is_rejected():
    plan = make_plan()
    plan.segments[0].waypoint_count = 1
    assert record_from_plan(plan, key_for()) is None


def test_record_with_start_not_matching_key_is_rejected():
    plan = make_plan()
    other = list(START_Q)
    other[0] += 0.5
    assert record_from_plan(plan, key_for(start_q=other)) is None


def test_library_reports_missing_corrupted_and_version_mismatch(tmp_path):
    library = PathLibrary(tmp_path)
    key = key_for()
    assert library.get_exact(key) is None
    assert library.last_error == ""

    path = library.path_for(key)
    path.parent.mkdir(parents=True)
    path.write_text("{not json", encoding="utf-8")
    assert library.get_exact(key) is None
    assert "JSONDecodeError" in library.last_error

    record = record_from_plan(make_plan(), key)
    assert record is not None
    library.put(record)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["format_version"] = "v0"
    path.write_text(json.dumps(data), encoding="utf-8")
    assert library.get_exact(key) is None
    assert "版本不匹配" in library.last_error


def test_library_rejects_non_finite_values(tmp_path):
    library = PathLibrary(tmp_path)
    key = key_for()
    record = record_from_plan(make_plan(), key)
    assert record is not None
    path = library.path_for(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = record.as_dict()
    data["waypoints"][0][0] = float("nan")
    path.write_text(json.dumps(data), encoding="utf-8")
    assert library.get_exact(key) is None
    assert "非有限" in library.last_error


def test_library_rejects_record_at_path_with_other_key(tmp_path):
    library = PathLibrary(tmp_path)
    record = record_from_plan(make_plan(), key_for())
    assert record is not None
    library.put(record)
    other = key_for(goals=[make_goal(pose=[0.4, 0.1, 0.4,
                                           0.0, 0.0, 0.0, 1.0])])
    path = library.path_for(other)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record.as_dict()), encoding="utf-8")
    assert library.get_exact(other) is None
    assert "键" in library.last_error


def test_library_rejects_non_success_record(tmp_path):
    library = PathLibrary(tmp_path)
    record = record_from_plan(make_plan(), key_for())
    assert record is not None
    record.status = PlanStatus.PATH_COLLISION.value
    with pytest.raises(PathRecordError):
        library.put(record)


# ── 三种模式 ────────────────────────────────────────────────

def test_plan_only_ignores_cache_and_marks_online(tmp_path):
    library = PathLibrary(tmp_path)
    planner = FakePlanner()
    first = run(policy(library, "PLAN_ONLY", export=False), planner)
    assert first.ok
    assert first.plan_source == "online"
    assert planner.calls == 1
    assert first.replay["phases"] == []
    # 即使库里有记录, PLAN_ONLY 也不读取.
    exporter = policy(library, "PLAN_ONLY", export=True)
    run(exporter, planner)
    assert exporter.lookup_count == 0


def test_cache_hit_replays_without_calling_planner(tmp_path):
    library = PathLibrary(tmp_path)
    exporter = policy(library, "PLAN_ONLY", export=True)
    online_planner = FakePlanner()
    online = run(exporter, online_planner)
    assert online.ok and online_planner.calls == 1
    assert exporter.commit(online)["saved"] is True

    cache_planner = FakePlanner()
    replay = run(policy(library, "CACHE_ONLY"), cache_planner)
    assert replay.ok
    assert replay.plan_source == "cache"
    assert cache_planner.calls == 0
    assert replay.status is PlanStatus.OK
    assert replay.replay["phases"] == [PR_LOOKUP, PR_REPLAY]
    assert replay.replay["record_id"]
    assert replay.replay["original_strategy"] == "direct"
    assert replay.waypoints[0] == pytest.approx(START_Q)
    assert replay.waypoints[-1][0] == pytest.approx(START_Q[0] + 0.10)
    # 回放使用当前实时 context, 不用记录中的旧 context.
    assert replay.contexts[0].phase == "PLACE"
    assert replay.contexts[-1].goal_pose == GOAL_POSE
    assert replay.contexts[-1].allow_final_load_contact is True
    assert replay.segments[0].waypoint_count == 2
    assert replay.segments[0].lock_joint == 0


def test_cache_only_miss_fails_without_planner(tmp_path):
    planner = FakePlanner()
    plan = run(policy(PathLibrary(tmp_path), "CACHE_ONLY"), planner)
    assert plan.status is PlanStatus.PATH_REPLAY_MISS
    assert not plan.ok
    assert plan.plan_source == "cache"
    assert planner.calls == 0
    assert "未命中" in plan.message
    assert plan.replay["phases"] == [PR_LOOKUP]


def test_cache_then_plan_calls_planner_once_then_hits(tmp_path):
    library = PathLibrary(tmp_path)
    planner = FakePlanner()
    policy_obj = policy(library, "CACHE_THEN_PLAN")
    first = run(policy_obj, planner)
    assert first.ok
    assert first.plan_source == "online"
    assert planner.calls == 1
    assert first.replay["phases"] == [PR_LOOKUP, PR_PLAN_FALLBACK]
    assert first.replay["fallback_reason"]
    # 在线计划先挂起; 控制器完成阶段复核后才提交.
    assert first.replay["export"]["pending"] is True
    assert first.replay["export"]["saved"] is False
    assert library.count_records(SCENE) == 0
    committed = policy_obj.commit(first)
    assert committed["saved"] is True
    assert committed["path"]
    assert library.count_records(SCENE) == 1

    second = run(policy_obj, planner)
    assert second.ok
    assert second.plan_source == "cache"
    assert planner.calls == 1
    assert second.replay["phases"] == [PR_LOOKUP, PR_REPLAY]


def test_plan_only_export_also_waits_for_commit(tmp_path):
    library = PathLibrary(tmp_path)
    policy_obj = policy(library, "PLAN_ONLY", export=True)
    plan = run(policy_obj, FakePlanner())
    assert plan.replay["export"]["pending"] is True
    assert library.count_records(SCENE) == 0
    assert policy_obj.commit(plan)["saved"] is True
    assert library.count_records(SCENE) == 1
    # 幂等: 再次提交不重复生成记录.
    again = policy_obj.commit(plan)
    assert again["saved"] is True
    assert policy_obj.export_saved == 1


def test_failed_plan_is_not_committed(tmp_path):
    class FailingPlanner(FakePlanner):
        def plan(self, start_q, goals, context, **kwargs):
            self.calls += 1
            return MotionPlan(PlanStatus.PATH_COLLISION,
                              message="blocked")

    library = PathLibrary(tmp_path)
    policy_obj = policy(library, "CACHE_THEN_PLAN")
    plan = run(policy_obj, FailingPlanner())
    assert not plan.ok
    assert plan.pending_path_record is None
    info = policy_obj.commit(plan)
    assert info["saved"] is False
    assert library.count_records(SCENE) == 0
    stats = policy_obj.stats()
    assert stats["plan_failed"] == 1
    assert stats["by_phase"][PHASE]["failed"] == 1


def test_stats_report_phase_counters(tmp_path):
    library = PathLibrary(tmp_path)
    policy_obj = policy(library, "CACHE_THEN_PLAN")
    planner = FakePlanner()
    first = run(policy_obj, planner)
    policy_obj.commit(first)
    run(policy_obj, planner)
    stats = policy_obj.stats()
    row = stats["by_phase"][PHASE]
    assert row == {"lookup": 2, "replay": 1, "miss": 1,
                   "planner_calls": 1, "write": 1,
                   "write_failed": 0, "failed": 0,
                   "rejected": 0}
    assert stats["export_saved"] == 1
    assert stats["by_unit"]["A"]["export_saved"] == 1


def test_reject_discards_pending_record_and_counts(tmp_path):
    library = PathLibrary(tmp_path)
    policy_obj = policy(library, "CACHE_THEN_PLAN")
    plan = run(policy_obj, FakePlanner())
    assert plan.pending_path_record is not None
    policy_obj.reject(plan, "水平转运路径偏差")
    assert plan.pending_path_record is None
    assert policy_obj.commit(plan)["saved"] is False
    assert library.count_records(SCENE) == 0
    stats = policy_obj.stats()
    assert stats["review_rejected"] == 1
    assert stats["by_unit"]["A"]["review_rejected"] == 1
    assert stats["by_phase"][PHASE]["rejected"] == 1
    assert plan.replay["review_rejected"] == "水平转运路径偏差"


def test_transfer_variants_have_distinct_phase_keys(tmp_path):
    library = PathLibrary(tmp_path)
    policy_obj = policy(library, "CACHE_THEN_PLAN")
    planner = FakePlanner()
    direct = run(policy_obj, planner,
                 phase="TRANSFERRING:horizontal_direct")
    detour = run(policy_obj, planner,
                 phase="TRANSFERRING:horizontal_detour_+0.30")
    assert policy_obj.commit(direct)["saved"] is True
    assert policy_obj.commit(detour)["saved"] is True
    assert library.count_records(SCENE) == 2
    direct_dir = library.scene_dir(SCENE) / "TRANSFERRING_horizontal_direct"
    detour_dir = (library.scene_dir(SCENE)
                  / "TRANSFERRING_horizontal_detour__0.30")
    assert list(direct_dir.glob("*.json"))
    assert list(detour_dir.glob("*.json"))


def test_legacy_record_without_targets_is_readable_and_replayable(tmp_path):
    library = PathLibrary(tmp_path)
    key = key_for()
    record = record_from_plan(make_plan(), key)
    assert record is not None
    data = record.as_dict()
    data["format_version"] = "v1_path_record_20261121"
    data.pop("targets", None)
    path = library.path_for(key)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(data), encoding="utf-8")

    loaded = library.get_exact(key)
    assert loaded is not None
    assert loaded.format_version == "v1_path_record_20261121"
    assert loaded.targets == []
    plan = run(policy(library, "CACHE_ONLY"), FakePlanner())
    assert plan.ok and plan.plan_source == "cache"


def test_put_rejects_legacy_record_version(tmp_path):
    library = PathLibrary(tmp_path)
    record = record_from_plan(make_plan(), key_for())
    assert record is not None
    record.format_version = "v1_path_record_20261121"
    with pytest.raises(PathRecordError):
        library.put(record)


def test_goal_change_is_a_cache_miss(tmp_path):
    library = PathLibrary(tmp_path)
    planner = FakePlanner()
    exporter = policy(library, "PLAN_ONLY", export=True)
    exporter.commit(run(exporter, planner))
    other_goal = make_goal(pose=[0.4, 0.1, 0.4, 0.0, 0.0, 0.0, 1.0])
    plan = run(policy(library, "CACHE_ONLY"), planner,
               goals=[other_goal])
    assert plan.status is PlanStatus.PATH_REPLAY_MISS
    assert planner.calls == 1


def test_start_outside_execution_tolerance_is_a_cache_miss(tmp_path):
    library = PathLibrary(tmp_path)
    key = key_for()
    record = record_from_plan(make_plan(), key)
    assert record is not None
    record.start_q[0] += 2.0 * cfg.EXEC_JOINT_TOL
    record.waypoints[0][0] += 2.0 * cfg.EXEC_JOINT_TOL
    library.put(record)

    plan = run(policy(library, "CACHE_ONLY"), FakePlanner())
    assert plan.status is PlanStatus.PATH_REPLAY_MISS
    assert "起始关节偏差" in plan.replay["miss_reason"]


def test_branch_mismatch_is_a_cache_miss(tmp_path):
    library = PathLibrary(tmp_path)
    key = key_for()
    record = record_from_plan(make_plan(), key)
    assert record is not None
    record.branch_anchor = "negative"
    library.put(record)

    plan = run(policy(library, "CACHE_ONLY"), FakePlanner())
    assert plan.status is PlanStatus.PATH_REPLAY_MISS
    assert "腕部分支" in plan.replay["miss_reason"]


def test_multi_goal_record_replays_with_per_goal_contexts(tmp_path):
    goals = [
        Goal("pre_pick", [0.25, 0.1, 0.5, 0.0, 0.0, 0.0, 1.0]),
        Goal("pick", [0.30, 0.1, 0.4, 0.0, 0.0, 0.0, 1.0],
             cartesian=True, allow_target_contact=True,
             final_contact=True),
    ]
    library = PathLibrary(tmp_path)
    record = record_from_plan(make_multi_goal_plan(goals),
                              key_for(goals=goals), goals=goals)
    assert record is not None
    assert [row["name"] for row in record.targets] == [
        "pre_pick", "pick"]
    library.put(record)

    plan = run(policy(library, "CACHE_ONLY"), FakePlanner(), goals=goals)
    assert plan.ok
    assert plan.plan_source == "cache"
    assert [segment.name for segment in plan.segments] == [
        "pre_pick", "pick"]
    # 逐 waypoint 上下文按目标段重建: 接近段不继承抓取段的接触许可.
    assert [context.allow_target_contact for context in plan.contexts] == [
        False, False, True]
    assert plan.contexts[0].goal_pose is None
    assert plan.contexts[1].goal_pose == goals[0].pose
    assert plan.contexts[2].goal_pose == goals[1].pose


def test_policy_applies_only_to_enabled_unit_and_phase(tmp_path):
    policy_obj = policy(PathLibrary(tmp_path), "CACHE_ONLY")
    assert policy_obj.applies("A", "PLACING")
    assert policy_obj.applies("A", "LIFTING")
    assert not policy_obj.applies("B", "PLACING")

    placing_only = policy(PathLibrary(tmp_path), "CACHE_ONLY",
                          enabled_phases=("PLACING",))
    assert placing_only.applies("A", "PLACING")
    assert not placing_only.applies("A", "LIFTING")


def test_default_policy_applies_to_all_units_and_phases(tmp_path):
    policy_obj = PathReusePolicy(PathLibrary(tmp_path), "CACHE_ONLY",
                                 scene_artifact_id=SCENE)
    assert DEFAULT_ENABLED_PHASES == (
        "APPROACHING", "LIFTING", "TRANSFERRING", "PLACING", "RETREATING")
    for unit_id in ("A", "B", "C", "D", "E"):
        for phase in DEFAULT_ENABLED_PHASES:
            assert policy_obj.applies(unit_id, phase)
    assert not policy_obj.applies("A", "WAITING_FOR_ITEM")


def test_policy_requires_scene_artifact_id(tmp_path):
    with pytest.raises(ValueError):
        PathReusePolicy(PathLibrary(tmp_path), "CACHE_ONLY",
                        scene_artifact_id="")


def test_stats_are_split_by_unit(tmp_path):
    library = PathLibrary(tmp_path)
    planner = FakePlanner()
    policy_obj = policy(library, "PLAN_ONLY", export=True,
                        enabled_units=None)
    run(policy_obj, planner, unit_id="A")
    run(policy_obj, planner, unit_id="B")
    stats = policy_obj.stats()
    assert set(stats["by_unit"]) == {"A", "B"}
    assert stats["by_unit"]["A"]["planner_calls"] == 1
    assert stats["by_unit"]["B"]["planner_calls"] == 1
    assert stats["lookup"] == 0
    assert stats["planner_calls"] == 2


def test_cache_then_plan_counts_are_per_unit(tmp_path):
    library = PathLibrary(tmp_path)
    exporter = policy(library, "PLAN_ONLY", export=True,
                      enabled_units=("A",))
    exporter.commit(run(exporter, FakePlanner(), unit_id="A"))

    planner = FakePlanner()
    policy_obj = policy(library, "CACHE_THEN_PLAN", enabled_units=None)
    run(policy_obj, planner, unit_id="A")
    run(policy_obj, planner, unit_id="B")
    stats = policy_obj.stats()
    assert stats["by_unit"]["A"]["lookup"] == 1
    assert stats["by_unit"]["A"]["replay"] == 1
    assert stats["by_unit"]["A"]["fallback"] == 0
    assert stats["by_unit"]["A"]["planner_calls"] == 0
    assert stats["by_unit"]["B"]["lookup"] == 1
    assert stats["by_unit"]["B"]["replay"] == 0
    assert stats["by_unit"]["B"]["fallback"] == 1
    assert stats["by_unit"]["B"]["planner_calls"] == 1
    assert "unit" in stats["by_unit"]["B"]["last_miss_reason"]
    for row in stats["by_unit"].values():
        assert row["lookup"] == row["replay"] + row["fallback"]


def test_mark_replay_done_is_idempotent(tmp_path):
    library = PathLibrary(tmp_path)
    planner = FakePlanner()
    plan = run(policy(library, "PLAN_ONLY"), planner)
    plan.replay = {"phases": []}
    mark_replay_done(plan)
    mark_replay_done(plan)
    assert plan.replay["phases"] == ["PR_DONE"]


def test_motion_plan_dict_exposes_source_and_timings():
    plan = make_plan()
    plan.plan_source = "cache"
    plan.timings = {"search_wall_s": 0.0, "verify_wall_s": 0.0,
                    "postprocess_wall_s": 0.0}
    plan.wall_s = 0.1
    data = plan.as_dict()
    assert data["plan_source"] == "cache"
    assert data["timings"]["search_wall_s"] == 0.0
    assert data["wall_s"] == 0.1
    assert "contexts" not in data


# ── 控制器 PLACING 接入 ────────────────────────────────────

class _NoMaterials:
    def by_uid(self, _uid):
        return None


class _Runtime:
    cup_radius = cfg.CUP_RADIUS_DESIGN


class ControllerPlanner(FakePlanner):
    pass


class ControllerApproachPlanner:
    """APPROACHING 多目标计划: pre_pick → pick."""

    def __init__(self):
        self.calls = 0

    def plan(self, start_q, goals, context, **kwargs):
        self.calls += 1
        return make_multi_goal_plan(goals, start_q)


def bare_controller():
    controller = object.__new__(MotionUnitController)
    controller.state = UnitTaskState.PLACING
    controller.sim_time = 0.0
    controller.uid = 1
    controller.target = "station"
    controller.unit_id = "A"
    controller.materials = _NoMaterials()
    controller.runtime = _Runtime()
    controller._pick_box = LocalBox.from_size((0.10, 0.10, 0.10))
    controller._plan = None
    controller._last_plan = None
    controller._executor = None
    controller._motion_reports = []
    controller._motion_reported = False
    controller.events = []
    controller.failures = []
    controller._event = lambda message: controller.events.append(message)
    controller._fail = lambda reason: controller.failures.append(reason)
    controller._planning_start = lambda: (list(START_Q), list(START_POSE),
                                          "test")
    controller._place_pose = lambda: list(GOAL_POSE)
    return controller


def controller_goal():
    return Goal("place", list(GOAL_POSE), cartesian=True,
                strict_orientation=True, allow_final_load_contact=True,
                lock_joint=cfg.Q0_LOCK_JOINT)


def controller_key(controller):
    return PathKey(
        scene=SCENE, phase=PHASE, unit="A", robot="UR5",
        tool=controller._tool_id(), payload=controller._payload_id(),
        start_digest=start_digest(START_Q),
        targets_digest=goals_digest([controller_goal()]),
        motion_version=motion_config_version())


def test_controller_tool_and_payload_ids_use_stable_quantization():
    controller = bare_controller()
    assert controller._tool_id() == "UR5+suction_pad:cup=0.0236"
    assert controller._payload_id() == (
        "box[-0.0500,-0.0500,-0.0500,0.0500,0.0500,0.0500];types[]")


def test_controller_placing_replays_before_calling_planner(tmp_path):
    library = PathLibrary(tmp_path)
    controller = bare_controller()
    goal = controller_goal()
    record = record_from_plan(make_plan(goals=[goal]),
                              controller_key(controller))
    assert record is not None
    library.put(record)

    planner = ControllerPlanner()
    controller.planner = planner
    controller._path_reuse = PathReusePolicy(
        library, "CACHE_ONLY", scene_artifact_id=SCENE,
        enabled_units=("A",))
    plan = controller._build_plan()
    assert plan.ok
    assert plan.plan_source == "cache"
    assert plan.replay["phases"] == [PR_LOOKUP, PR_REPLAY]
    assert planner.calls == 0


def test_controller_placing_cache_miss_does_not_call_planner(tmp_path):
    controller = bare_controller()
    planner = ControllerPlanner()
    controller.planner = planner
    controller._path_reuse = PathReusePolicy(
        PathLibrary(tmp_path), "CACHE_ONLY", scene_artifact_id=SCENE,
        enabled_units=("A",))
    plan = controller._build_plan()
    assert plan.status is PlanStatus.PATH_REPLAY_MISS
    assert planner.calls == 0


def test_controller_without_policy_keeps_original_planner_call(tmp_path):
    controller = bare_controller()
    planner = ControllerPlanner()
    controller.planner = planner
    plan = controller._build_plan()
    assert plan.ok
    assert plan.plan_source == ""
    assert planner.calls == 1


def test_controller_approaching_commits_after_acceptance_then_replays(
        tmp_path):
    library = PathLibrary(tmp_path)
    controller = bare_controller()
    controller.state = UnitTaskState.APPROACHING
    controller._pick_pose = [0.30, 0.10, 0.40, 0.0, 0.0, 0.0, 1.0]
    controller._pick_box = LocalBox.from_size((0.10, 0.10, 0.10))
    controller._place_pose = lambda: list(GOAL_POSE)
    planner = ControllerApproachPlanner()
    controller.planner = planner
    controller._path_reuse = PathReusePolicy(
        library, "CACHE_THEN_PLAN", scene_artifact_id=SCENE,
        enabled_units=("A",))

    first = controller._build_plan()
    assert first.ok and first.plan_source == "online"
    assert first.replay["phase"] == "APPROACHING:approach"
    assert first.replay["export"]["pending"] is True
    assert library.count_records(SCENE) == 0
    controller._commit_path(first)
    assert library.count_records(SCENE) == 1
    calls = planner.calls

    second = controller._build_plan()
    assert second.ok and second.plan_source == "cache"
    assert planner.calls == calls
    assert [segment.name for segment in second.segments] == [
        "pre_pick", "pick"]
    assert [context.allow_target_contact for context in second.contexts] == [
        False, False, True]

    # 抓取目标变化 → 目标摘要变化 → 精确键未命中并重新规划.
    controller._pick_pose = [0.30, 0.12, 0.40, 0.0, 0.0, 0.0, 1.0]
    third = controller._build_plan()
    assert third.ok and third.plan_source == "online"
    assert planner.calls == calls + 1


def test_cache_only_lift_replays_joint_variant_when_cartesian_is_absent(
        tmp_path):
    class LiftRuntime:
        cup_radius = cfg.CUP_RADIUS_DESIGN

    class BombPlanner:
        def plan(self, *args, **kwargs):
            raise AssertionError("CACHE_ONLY 不得调用在线规划器")

    pick_pose = [0.30, 0.10, 0.40, 0.0, 0.0, 0.0, 1.0]
    box = LocalBox.from_size((0.10, 0.10, 0.10))
    place = list(GOAL_POSE)
    start_q = [0.0, 0.0, 0.0, 0.0, 1.0, 0.0]
    start_tcp = [-0.3, 0.0, cfg.TRANSFER_HEIGHT, 0.0, 0.0, 0.0, 1.0]
    joint_goal = Goal(
        "lift", lift_pose(contact_pose(pick_pose, box, 0.0), place[3:7]),
        cartesian=False, lock_joint=cfg.Q0_LOCK_JOINT)
    plan = make_plan(start_q=start_q, goals=[joint_goal])

    controller = object.__new__(FlowUnitController)
    controller.state = UnitTaskState.LIFTING
    controller.sim_time = 0.0
    controller.unit_id = "A"
    controller._pick_pose = pick_pose
    controller._pick_box = box
    controller._place_pose = lambda: list(place)
    controller.runtime = LiftRuntime()
    controller.planner = BombPlanner()
    controller.events = []
    controller._event = lambda message: controller.events.append(message)

    library = PathLibrary(tmp_path)
    key = PathKey(
        scene=SCENE, phase="LIFTING:joint", unit="A", robot="UR5",
        tool=controller._tool_id(), payload=controller._payload_id(),
        start_digest=start_digest(start_q),
        targets_digest=goals_digest([joint_goal]),
        motion_version=motion_config_version())
    record = record_from_plan(plan, key, goals=[joint_goal])
    assert record is not None
    library.put(record)

    policy_obj = PathReusePolicy(
        library, "CACHE_ONLY", scene_artifact_id=SCENE,
        enabled_units=("A",))
    controller._path_reuse = policy_obj
    replayed = controller._plan_lift(start_q, start_tcp)
    assert replayed.ok and replayed.plan_source == "cache"
    assert replayed.metrics["lift_fallback"]["reason"] == "cache_miss"
    assert policy_obj.planner_calls == 0
    assert policy_obj.lookup_count == 2
    assert policy_obj.replay_count == 1