"""v1 运动层规划器候选/预算/失败测试."""

import math

import pytest

from flexible_factory.simulation.ur5_ik import IKResult
from flexible_factory.simulation.motion.branch import branch_ok
from flexible_factory.simulation.motion.collisions import QueryResult, QueryState
from flexible_factory.simulation.motion.path_planning import (ConfigCheck, Goal, LocalPlanner,
                                  MotionContext, PlanBudget,
                                  PlanBudgetExceeded, PlanStatus,
                                  SegmentCheck)
from flexible_factory.simulation.motion.plan_checks import ConfigurationChecker

WRIST_UP = math.pi / 2


class FakeIK:
    """按目标位置返回构型; 可选模拟段内固定 q[0] 的可解性."""

    def __init__(self, q4=WRIST_UP, respect_lock=True):
        self.q4 = float(q4)
        self.respect_lock = respect_lock

    def solve_candidates(self, pose, seeds, max_candidates=6,
                         dedupe_tol=0.05, lock_joint=None,
                         lock_value=None, lock_tol=None):
        q = [float(pose[0]), float(pose[1]), float(pose[2]),
             0.0, self.q4, 0.0]
        if (self.respect_lock and lock_joint is not None
                and abs(q[int(lock_joint)] - float(lock_value))
                > float(lock_tol) + 1e-9):
            return []
        return [IKResult(True, q, 1, 0, [0.0, 0.0], False, "ok")]


class FakeChecker:
    def __init__(self, block=None, fail_after=None):
        self.block = block or (lambda q: None)
        self.fail_after = fail_after
        self.calls = 0
        self.budget = None

    def tcp_at(self, q):
        return [float(q[0]), float(q[1]), float(q[2]), 0.0, 0.0, 0.0, 1.0]

    def _result(self, q, context, **kwargs):
        self.calls += 1
        if self.fail_after is not None and self.calls > self.fail_after:
            raise PlanBudgetExceeded("test budget")
        if getattr(context, "branch", None) is not None:
            ok, label, margin = branch_ok(
                q, context.branch, context.branch_margin)
            if not ok:
                return ConfigCheck(
                    PlanStatus.WRIST_BRANCH_MISMATCH, list(q),
                    tcp=self.tcp_at(q),
                    message=f"branch {label} margin {margin:.3f}")
        state = self.block(q)
        if state is None:
            return None
        status, message = state
        return ConfigCheck(status, list(q), tcp=self.tcp_at(q),
                           message=message)

    def check(self, q, context, **kwargs):
        return self._result(q, context, **kwargs) or ConfigCheck(
            PlanStatus.OK, list(q), tcp=self.tcp_at(q))

    def check_segment(self, q0, q1, context, **kwargs):
        start = self._result(q0, context, **kwargs)
        if start is not None and not start.ok:
            return SegmentCheck(start.status, list(q0),
                                list(q1), samples=1, first_failure=start,
                                message=start.message)
        end = self._result(q1, context, **kwargs)
        if end is not None and not end.ok:
            return SegmentCheck(end.status, list(q0),
                                list(q1), samples=2, first_failure=end,
                                message=end.message)
        mid = [(float(a) + float(b)) / 2 for a, b in zip(q0, q1)]
        mid_result = self._result(mid, context, **kwargs)
        if mid_result is not None and not mid_result.ok:
            return SegmentCheck(mid_result.status, list(q0), list(q1),
                                samples=3, first_failure=mid_result,
                                message=mid_result.message)
        return SegmentCheck(PlanStatus.OK, list(q0), list(q1), samples=3)


def context():
    return MotionContext(phase="LIFT", target_handle=-1, carrying=True)


def goal(**kwargs):
    pose = kwargs.pop("pose", [0.2, 0.0, 0.7, 0.0, 0.0, 0.0, 1.0])
    return Goal("lift", pose, cartesian=True, **kwargs)


def start_q(x=0.0):
    return [x, 0.0, 0.5, 0.0, WRIST_UP, 0.0]


class DirectOnlyPlanner(LocalPlanner):
    """只尝试直接策略, 用于确定性的锁轴回退测试."""

    def _strategies(self, goals):
        yield ("direct", None, list(goals))


def test_direct_plan_passes_when_clear():
    planner = LocalPlanner(FakeChecker(), FakeIK())
    plan = planner.plan(start_q(), [goal()], context(),
                        start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    assert plan.ok
    assert plan.status is PlanStatus.DIRECT_OK
    assert len(plan.waypoints) > 1
    assert plan.branch_anchor == "positive"
    assert plan.metrics["totals"]["tv_total"] > 0


def test_plan_records_search_verify_and_postprocess_timings():
    planner = LocalPlanner(FakeChecker(), FakeIK())
    plan = planner.plan(start_q(), [goal()], context(),
                        start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    assert plan.ok
    assert {"search_wall_s", "verify_wall_s", "postprocess_wall_s"} == \
        set(plan.timings)
    assert plan.timings["search_wall_s"] >= 0.0
    assert plan.timings["verify_wall_s"] >= 0.0
    assert plan.timings["postprocess_wall_s"] >= 0.0
    summed = (plan.timings["search_wall_s"]
              + plan.timings["verify_wall_s"]
              + plan.timings["postprocess_wall_s"])
    assert plan.wall_s >= summed - 1e-6
    assert plan.as_dict()["timings"] == plan.timings
    assert plan.as_dict()["work"] == plan.work


def test_plan_records_ik_work_counts():
    """性能基线只记录 IK 调用/种子/候选数, 不参与规划判定."""
    planner = LocalPlanner(FakeChecker(), FakeIK())
    plan = planner.plan(start_q(), [goal()], context(),
                        start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    work = plan.work
    assert work["ik_calls"] >= 1
    assert work["ik_seeds"] >= work["ik_calls"]
    assert work["ik_candidates"] >= work["ik_calls"]
    assert work["ik_wall_s"] >= 0.0
    assert work["config_checks"] == 0     # FakeChecker 不挂 PlanBudget
    assert work["distance_queries"] == 0


def test_plan_budget_records_work_counters():
    budget = PlanBudget()
    budget.record_ik(seeds=3, candidates=2, wall_s=0.5)
    budget.record_collision(0.25)
    budget.record_segment()
    budget.record_distance(0.125)
    work = budget.work_dict()
    assert work["ik_calls"] == 1
    assert work["ik_seeds"] == 3
    assert work["ik_candidates"] == 2
    assert work["ik_wall_s"] == 0.5
    assert work["config_checks"] == 1
    assert work["check_hits"] == 0
    assert work["segment_checks"] == 1
    assert work["collision_wall_s"] == 0.25
    assert work["distance_queries"] == 1
    assert work["distance_wall_s"] == 0.125


class CountingCollisions:
    def __init__(self):
        self.calls = 0

    def probe_configuration(self, **_kwargs):
        self.calls += 1
        return [QueryResult("robot_vs_workcell", QueryState.CLEAR)]


class QuietProbe:
    def set_configuration(self, values):
        self.values = list(values)

    def tcp_pose(self):
        return [0.0, 0.0, 0.5, 0.0, 0.0, 0.0, 1.0]

    def key_link_poses(self):
        return []

    def load_pose(self):
        return [0.0, 0.0, 0.5, 0.0, 0.0, 0.0, 1.0]


def test_configuration_check_cache_reuses_identical_work_only():
    collisions = CountingCollisions()
    checker = ConfigurationChecker(None, QuietProbe(), collisions)
    budget = PlanBudget()
    checker.set_budget(budget)
    budget.begin_plan()
    ctx = MotionContext(phase="LIFT")

    first = checker.check([0.0] * 6, ctx)
    assert checker.check([0.0] * 6, ctx) is first
    assert collisions.calls == 1
    assert budget.check_hits == 1

    checker.check([0.1] * 6, ctx)
    assert collisions.calls == 2

    # 上下文语义不同 (这里仅 goal_pose) 不得复用
    checker.check([0.0] * 6, ctx.with_flags(goal_pose=[1.0] * 7))
    assert collisions.calls == 3

    budget.begin_plan()
    checker.check([0.0] * 6, ctx)
    assert collisions.calls == 4
    assert budget.check_hits == 0

    # 规划结束后的执行期不得复用规划缓存
    budget.end_plan()
    checker.check([0.0] * 6, ctx)
    assert collisions.calls == 5
    assert budget.check_hits == 0


def test_middle_segment_collision_is_not_treated_as_endpoint_only():
    def block(q):
        if 0.05 < q[0] < 0.15 and abs(q[1]) < 1e-6:
            return (PlanStatus.PATH_COLLISION, "middle blocked")
        return None

    planner = LocalPlanner(FakeChecker(block=block), FakeIK())
    plan = planner.plan(start_q(), [goal()], context(),
                        start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    # 直接路径中段被挡; HOME 中转在 z=-1.57 处经过, 应被接受
    assert plan.ok
    assert plan.status is PlanStatus.AVOIDED
    assert plan.strategy != "direct"


def test_all_strategies_blocked_returns_failure_without_partial_path():
    def block(q):
        return (PlanStatus.PATH_COLLISION, "always blocked")

    planner = LocalPlanner(FakeChecker(block=block), FakeIK())
    plan = planner.plan(start_q(), [goal()], context(),
                        start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    assert not plan.ok
    assert plan.status in (PlanStatus.PATH_COLLISION,
                           PlanStatus.LOCAL_AVOIDANCE_FAILED,
                           PlanStatus.START_CONFIG_INVALID)


def test_unknown_query_is_never_safe():
    def block(q):
        if q[0] > 0.05:
            return (PlanStatus.QUERY_UNKNOWN, "unknown")
        return None

    planner = LocalPlanner(FakeChecker(block=block), FakeIK())
    plan = planner.plan(start_q(), [goal()], context(),
                        start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    assert not plan.ok
    assert plan.status is PlanStatus.QUERY_UNKNOWN


def test_budget_exhaustion_is_not_success():
    planner = LocalPlanner(FakeChecker(fail_after=3), FakeIK())
    plan = planner.plan(start_q(), [goal()], context(),
                        start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    assert not plan.ok
    assert plan.status is PlanStatus.PLAN_BUDGET_EXCEEDED


def test_forced_q_is_used_for_joint_goal():
    """forced_q 必须原样进入路径 (阶段 4.1 A 臂 pre_pick 分支选择)."""
    from flexible_factory.simulation.motion.trajectory import joint_distance
    forced = [0.2, 0.0, 0.7, 0.0, WRIST_UP, 0.0]
    planner = LocalPlanner(FakeChecker(), FakeIK())
    plan = planner.plan(
        start_q(), [Goal("pre_pick", [0.2, 0.0, 0.7, 0.0, 0.0, 0.0, 1.0],
                         forced_q=forced)],
        context(), start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    assert plan.ok
    assert any(joint_distance(w, forced) <= 1e-9 for w in plan.waypoints)


def test_forced_q_not_reaching_goal_is_rejected():
    forced = [0.9, 0.9, 0.9, 0.0, WRIST_UP, 0.0]
    planner = LocalPlanner(FakeChecker(), FakeIK())
    plan = planner.plan(
        start_q(), [Goal("pre_pick", [0.2, 0.0, 0.7, 0.0, 0.0, 0.0, 1.0],
                         forced_q=forced)],
        context(), start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    assert not plan.ok


def test_singular_start_is_rejected():
    planner = LocalPlanner(FakeChecker(), FakeIK())
    q = start_q()
    q[4] = 0.05
    plan = planner.plan(q, [goal()], context(),
                        start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    assert not plan.ok
    assert plan.status is PlanStatus.WRIST_SINGULARITY


def test_wrist_branch_mismatch_is_not_accepted():
    planner = DirectOnlyPlanner(FakeChecker(), FakeIK(q4=-WRIST_UP))
    plan = planner.plan(start_q(), [goal()], context(),
                        start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    assert not plan.ok
    assert plan.status is PlanStatus.WRIST_BRANCH_MISMATCH


def test_locked_segment_keeps_q0_and_reports_policy():
    planner = LocalPlanner(FakeChecker(), FakeIK())
    plan = planner.plan(start_q(x=0.2), [goal(lock_joint=0)], context(),
                        start_pose=[0.2, 0.0, 0.5, 0, 0, 0, 1])
    assert plan.ok
    assert plan.lock_policy == "lock"
    assert plan.locked_segments == ["lift"]
    segment = plan.segments[0]
    assert segment.lock_joint == 0
    assert abs(segment.q_start[0] - 0.2) < 1e-6
    assert abs(segment.q_end[0] - 0.2) < 1e-6
    assert plan.metrics["segments"][0]["lock_ok"] is True


def test_lock_unavailable_falls_back_to_free_same_branch():
    planner = DirectOnlyPlanner(FakeChecker(), FakeIK())
    plan = planner.plan(start_q(x=0.0), [goal(lock_joint=0)], context(),
                        start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1])
    assert plan.ok
    assert plan.lock_policy == "free"
    failed = [attempt for attempt in plan.attempts
              if attempt["strategy"].startswith("lock:")]
    assert failed and failed[0]["status"] == \
        PlanStatus.JOINT_LOCK_UNAVAILABLE.value
    assert plan.branch_anchor == "positive"


def test_lock_unavailable_without_fallback_fails():
    planner = DirectOnlyPlanner(FakeChecker(), FakeIK())
    plan = planner.plan(start_q(x=0.0), [goal(lock_joint=0)], context(),
                        start_pose=[0.0, 0.0, 0.5, 0, 0, 0, 1],
                        lock_fallback=False)
    assert not plan.ok
    assert plan.status is PlanStatus.JOINT_LOCK_UNAVAILABLE
