"""共享运行时装配测试.

用假影子臂/碰撞运行时验证 v1 与双站层共用的单臂 builder:
  - 启动摘要字段与顺序 (Stage3/v1 的证据契约);
  - 场景级差异只通过入参传入, 不由 builder 内部分支;
  - 构建失败时清理本臂半成品.
不启动 CoppeliaSim.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from flexible_factory.simulation import config as cfg
from flexible_factory.simulation import config_motion as movecfg
from flexible_factory.simulation import runtime, runtime_common, runtime_dual
from flexible_factory.simulation.motion.shadow import ShadowProbe


class _Sim:
    simulation_stopped = 0

    def __init__(self) -> None:
        self.positions = []

    def getSimulationState(self):
        return 4

    def getJointPosition(self, joint):
        return 0.0

    def getShapeBB(self, handle):
        return [movecfg.CUP_RADIUS_DESIGN * 2.0,
                movecfg.CUP_RADIUS_DESIGN * 2.0, 0.01]


class _Shadow:
    links = [11, 12]
    link_aliases = ["link_a", "link_b"]
    pad_body = 21
    load = 22
    visibility_applied = True
    alias_names = ["Shadow_UR5_01"]

    def as_dict(self):
        return {"root_alias": "Shadow_UR5_01"}


class _Probe:
    instances = []

    def __init__(self, sim, shadow) -> None:
        self.sim = sim
        self.shadow = shadow
        self.destroyed = False
        _Probe.instances.append(self)

    def set_configuration(self, joints) -> None:
        self.joints = list(joints)

    def verify_fk(self, view):
        return {"ok": True}

    def destroy(self):
        self.destroyed = True
        return [self.shadow.pad_body]


class _Spec:
    items = (1, 2, 3)


class _Geometry:
    excluded = [{"alias": "coarse"}]
    workcell_aliases = ["workcell_a"]
    workcell = [31, 32]


class _Collisions:
    instances = []
    fail_build = False
    semantics = {"ok": True}

    def __init__(self) -> None:
        self.collections = {"self": None, "workcell": None}
        self.specs = [_Spec(), _Spec()]
        self._self_pairs = [(11, 12)]
        self.geometry = _Geometry()
        self.destroyed = False
        _Collisions.instances.append(self)

    @classmethod
    def build(cls, *args, **kwargs):
        if cls.fail_build:
            raise RuntimeError("collision build failed")
        return cls()

    def query_semantics_probe(self):
        return dict(self.semantics)

    def destroy(self) -> None:
        self.destroyed = True


class _Checker:
    def __init__(self, sim, probe, collisions, cup_radius=None) -> None:
        self.cup_radius = cup_radius


class _Planner:
    def __init__(self, checker, ik) -> None:
        self.checker = checker
        self.ik = ik


class _Safety:
    def __init__(self, logger=None) -> None:
        self.logger = logger


def _patch(monkeypatch, *, collisions=None):
    monkeypatch.setattr(runtime_common, "build_shadow_arm",
                        lambda *args, **kwargs: _Shadow())
    monkeypatch.setattr(runtime_common, "ShadowProbe", _Probe)
    monkeypatch.setattr(runtime_common, "CollisionRuntime", collisions or _Collisions)
    monkeypatch.setattr(runtime_common, "ConfigurationChecker", _Checker)
    monkeypatch.setattr(runtime_common, "LocalPlanner", _Planner)
    monkeypatch.setattr(runtime_common, "MotionSafety", _Safety)


def _view():
    return SimpleNamespace(
        unit_id="A",
        unit=SimpleNamespace(
            spec=SimpleNamespace(arm_base=(0.0, 0.0, 0.0)),
            robot_joints=[1, 2, 3, 4, 5, 6],
            aliases={"island": "Island_A"}))


def _build(monkeypatch, *, fail_build=False, semantics=None, **overrides):
    _Probe.instances = []
    _Collisions.instances = []
    _Collisions.fail_build = fail_build
    _Collisions.semantics = ({"ok": True} if semantics is None
                             else dict(semantics))
    _patch(monkeypatch)
    kwargs = dict(
        view=_view(), shadow_aliases={"arm": "Shadow_UR5_01"},
        station_aliases=("Island_A_Station",), obstacles=[41],
        obstacle_info={"other_unit": "B"}, obstacle_key="other_unit",
        ik=SimpleNamespace(name="ik"))
    kwargs.update(overrides)
    return runtime_common.build_arm_runtime(_Sim(), **kwargs)


def test_builders_reject_running_simulation():
    sim = _Sim()
    with pytest.raises(runtime.StationRuntimeBuildError):
        runtime.build_station_runtime(sim, scene=None, ik_by_unit={})
    with pytest.raises(runtime.FlowRuntimeBuildError):
        runtime.build_v1_runtime(sim, scene=None, ik_by_unit={})


def test_runtime_arm_reports_layer_specific_error():
    station = runtime_common.SessionRuntime(
        sim=None, scene=None, arms={},
        build_error=runtime.StationRuntimeBuildError)
    with pytest.raises(runtime.StationRuntimeBuildError):
        station.arm("X")

    flow = runtime.FlowRuntime(
        sim=None, scene=None, arms={},
        build_error=runtime.FlowRuntimeBuildError)
    with pytest.raises(runtime.FlowRuntimeBuildError):
        flow.arm("X")


def test_runtime_dual_is_a_compatibility_shim():
    assert runtime_dual.build_stage3_runtime is runtime.build_stage3_runtime
    assert runtime_dual.build_station_runtime is runtime.build_station_runtime
    assert runtime_dual.RuntimeBuildError is runtime.Stage3RuntimeBuildError
    assert runtime.StationRuntimeBuildError.code == "STATION_RUNTIME"
    assert runtime.FlowRuntimeBuildError.code == "FLOW_RUNTIME"
    # 旧类名是同一实现的别名, 不是第二份实现.
    assert runtime.Stage3RuntimeBuildError is runtime.StationRuntimeBuildError
    assert runtime.RuntimeBuildError is runtime.FlowRuntimeBuildError
    assert runtime.Stage4Runtime is runtime.FlowRuntime
    assert runtime.build_stage3_runtime is runtime.build_station_runtime
    assert runtime_common.Stage3Runtime is runtime_common.SessionRuntime
    assert runtime_common.Stage3ArmRuntime is runtime_common.SessionArmRuntime


def test_startup_summary_keeps_contract_order(monkeypatch):
    arm, semantics = _build(monkeypatch)

    assert list(arm.startup) == [
        "fk", "cup_radius_measured", "cup_radius_design", "other_unit",
        "self_pairs", "collections", "excluded", "workcell_aliases",
        "shadow_hidden", "station_aliases",
    ]
    assert arm.startup["other_unit"] == {"other_unit": "B"}
    assert arm.startup["collections"] == {"self": 3, "workcell": 3}
    assert arm.startup["station_aliases"] == ["Island_A_Station"]
    assert arm.cup_radius == pytest.approx(movecfg.CUP_RADIUS_DESIGN)
    assert semantics is None


def test_extra_startup_is_appended(monkeypatch):
    arm, semantics = _build(
        monkeypatch, probe_semantics=True,
        extra_startup={"conveyor_aliases": ["Conveyor_A"]})

    assert list(arm.startup)[-1] == "conveyor_aliases"
    assert arm.startup["conveyor_aliases"] == ["Conveyor_A"]
    assert semantics == {"ok": True}


def test_build_failure_destroys_partial_arm(monkeypatch):
    with pytest.raises(RuntimeError):
        _build(monkeypatch, fail_build=True)

    assert _Probe.instances and _Probe.instances[-1].destroyed is True


def test_semantics_failure_destroys_arm_and_probe(monkeypatch):
    with pytest.raises(RuntimeError) as excinfo:
        _build(monkeypatch, probe_semantics=True,
               semantics={"ok": False})

    assert "语义自检失败" in str(excinfo.value)
    assert _Collisions.instances[-1].destroyed is True
    assert _Probe.instances[-1].destroyed is True


def test_discovery_cache_reuses_line_and_arm(monkeypatch):
    calls = {"conveyor": 0, "links": 0, "pad": 0}

    def fake_conveyor(sim, belt):
        calls["conveyor"] += 1
        return [belt + 1], [belt + 2]

    def fake_links(sim, root):
        calls["links"] += 1
        return [root + 1], ["link1_visible"]

    def fake_pad(sim, root):
        calls["pad"] += 1
        return root + 2

    monkeypatch.setattr(runtime_common, "discover_conveyor_parts",
                        fake_conveyor)
    monkeypatch.setattr(runtime_common, "discover_ur5_links", fake_links)
    monkeypatch.setattr(runtime_common, "discover_pad_body", fake_pad)

    scene = SimpleNamespace(handle=lambda alias: 100)
    cache = runtime_common.DiscoveryCache()
    assert cache.conveyor(None, scene, "line") == ([101], [102])
    assert cache.conveyor(None, scene, "line") == ([101], [102])
    assert calls["conveyor"] == 1

    assert cache.ur5(None, 200, 300) == ([201], ["link1_visible"], 302)
    assert cache.ur5(None, 200, 300) == ([201], ["link1_visible"], 302)
    assert calls["links"] == 1
    assert calls["pad"] == 1


def test_discovery_cache_applies_query_properties_once(monkeypatch):
    calls = []

    def fake_ensure(sim, handles):
        calls.extend(int(h) for h in handles)
        return [{"handle": int(h), "before": {"collidable": True},
                 "ok": True} for h in handles]

    monkeypatch.setattr(runtime_common, "_ensure_queryable", fake_ensure)
    cache = runtime_common.DiscoveryCache()
    first = cache.ensure_queryable(None, [1, 2, 1])
    second = cache.ensure_queryable(None, [1, 2, 1])

    assert calls == [1, 2]
    assert [row["handle"] for row in first] == [1, 2, 1]
    assert first == second
    assert len(cache.query_restore) == 2


class _FkSim:
    handle_all = 0
    handle_world = 0

    def __init__(self):
        self.tree_calls = 0

    def getObjectsInTree(self, root, what, options):
        self.tree_calls += 1
        return [1, 11, 12]

    def getObjectType(self, handle):
        return 1

    def getObjectAlias(self, handle):
        return {1: "Real", 11: "link1_visible",
                12: "link2_visible"}.get(int(handle), "")

    def getObjectPose(self, handle, reference):
        return [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0]

    def getJointPosition(self, joint):
        return 0.0


def test_verify_fk_builds_real_index_once():
    sim = _FkSim()
    shadow = SimpleNamespace(
        link_aliases=["link1_visible", "link2_visible"],
        links=[21, 22], tcp=30, joints=[1, 2, 3, 4, 5, 6])
    probe = ShadowProbe(sim, shadow)
    scene = SimpleNamespace(robot_root=1, tcp=40)

    report = probe.verify_fk(scene)

    assert report["ok"], report["links"]
    assert sim.tree_calls == 1


def test_normalize_unit_ids_defaults_and_subset():
    assert runtime.normalize_unit_ids(None) == cfg.UNIT_IDS
    assert runtime.normalize_unit_ids(["C", "A", "C"]) == ("A", "C")
    with pytest.raises(ValueError):
        runtime.normalize_unit_ids([])
    with pytest.raises(ValueError):
        runtime.normalize_unit_ids(["X"])


class _SubsetSim:
    simulation_stopped = 0

    def getSimulationState(self):
        return 0


class _SubsetScene:
    def __init__(self):
        self.units = {
            uid: SimpleNamespace(
                spec=SimpleNamespace(has_station=True,
                                     arm_base=(0.0, 0.0, 0.0)),
                aliases={"station": f"Island_{uid}_Station"},
                robot_root=100 + ord(uid),
                suction_root=200 + ord(uid),
                island=300 + ord(uid),
            )
            for uid in cfg.UNIT_IDS
        }

    def unit(self, unit_id):
        return self.units[unit_id]


def test_build_v1_runtime_builds_only_requested_units(monkeypatch):
    built = []

    def fake_obstacles(sim, scene, unit_id, discovery):
        return [], {}

    def fake_build(sim, **kwargs):
        unit_id = kwargs["view"].unit_id
        built.append(unit_id)
        return SimpleNamespace(
            collisions=SimpleNamespace(
                specs=[], geometry=SimpleNamespace(workcell=[])),
            cup_radius=0.02,
            destroy=lambda: None), None

    monkeypatch.setattr(runtime, "_unit_obstacles", fake_obstacles)
    monkeypatch.setattr(runtime, "build_arm_runtime", fake_build)

    result = runtime.build_v1_runtime(
        _SubsetSim(), _SubsetScene(),
        ik_by_unit={uid: object() for uid in "ACE"},
        unit_ids=["E", "A", "C"])

    assert built == ["A", "C", "E"]
    assert list(result.arms) == ["A", "C", "E"]
    assert result.startup["units"] == ["A", "C", "E"]


class _DestroySim:
    def __init__(self):
        self.removed = []

    def removeObjects(self, handles):
        self.removed.append(list(handles))

    def getObjectsInTree(self, *args):
        raise AssertionError("shadow fast destroy must not enumerate")


def test_shadow_destroy_removes_roots_without_full_scan():
    sim = _DestroySim()
    shadow = SimpleNamespace(
        root=1, pad_root=2, tcp=3, load=4,
        alias_names=["Shadow_UR5_01", "Shadow_Pad_01",
                     "Shadow_TCP_01", "Shadow_Load_01"])
    probe = ShadowProbe(sim, shadow)

    removed = probe.destroy()

    assert sim.removed == [[1, 2, 3, 4]]
    assert removed == [1, 2, 3, 4]
