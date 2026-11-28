"""ArmExecutor 路径复用注入: 非 PLACING 阶段也必须拿到策略 (无需 CoppeliaSim)."""

from __future__ import annotations

from types import SimpleNamespace

from flexible_factory.domain.default_process import default_catalog
from flexible_factory.simulation.execution import arm as arm_module
from flexible_factory.simulation.execution.arm import ArmExecutor
from flexible_factory.simulation.motion.path_library import PathLibrary
from flexible_factory.simulation.motion.path_reuse import PathReusePolicy


class FakeController:
    """记录构造参数; 不启动状态机."""

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs


class FakeRuntime:
    def arm(self, unit_id: str):
        return SimpleNamespace(unit_id=unit_id, view=SimpleNamespace())


class FakeScene:
    flow_layout = SimpleNamespace(name="L5_UFLOW")

    def unit(self, unit_id: str):
        return SimpleNamespace(layout=SimpleNamespace(name=unit_id))


def test_arm_executor_passes_policy_to_non_placing_controller(
        monkeypatch, tmp_path):
    monkeypatch.setattr(arm_module, "FlowUnitController", FakeController)
    policy = PathReusePolicy(
        PathLibrary(tmp_path), "CACHE_ONLY", scene_artifact_id="v1/test")
    executor = ArmExecutor(
        sim=None, scene=FakeScene(),
        comp={"runtime": FakeRuntime(), "materials": None, "flow": None,
              "conveyor": None, "ik": {"A": None}, "suction": {"A": None},
              "agv": None, "cart2_vehicle": None},
        device=SimpleNamespace(id="arm_A", kind="arm",
                               default_line_id="line_s1a"),
        catalog=default_catalog(), path_reuse=policy)
    operation = default_catalog().operation("housing_direct_A")
    request = SimpleNamespace(operation=operation, uid=1, task=None,
                              vehicle_id="")

    controller = executor._build_controller(operation, request)
    assert controller.kwargs["path_reuse"] is policy
    # 策略本身决定逐阶段 applies(); ArmExecutor 不再按 PLACING 过滤.
    assert policy.applies("A", "APPROACHING")
    assert policy.applies("A", "LIFTING")
    assert policy.applies("A", "TRANSFERRING")
    assert policy.applies("A", "PLACING")
    assert policy.applies("A", "RETREATING")