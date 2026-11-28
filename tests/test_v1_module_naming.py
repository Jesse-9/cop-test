"""H 模块命名迁移的契约测试 (不需要 CoppeliaSim).

覆盖 H1/H2/H3 的稳定面:

- ``H_MODULE_IDS`` 与 ``module_id``/``package`` 映射唯一且可规范化;
- 旧类名是同一实现的兼容别名, 不是第二份实现;
- ``STAGE*`` 配置名是规范名的等价别名;
- 冻结的 ``config_digest`` 不因命名迁移变化;
- manifest schema 2.1 要求模块元数据, 旧 2.0 工件仍可读取;
- 场景 profile / 契约 extra / 运行快照输出模块元数据.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from flexible_factory import spec
from flexible_factory.application.ports import (RUN_SNAPSHOT_VERSION,
                                                RunSnapshot)
from flexible_factory.artifacts import store as sa
from flexible_factory.domain.default_process import default_catalog
from flexible_factory.domain.scene_profile import capabilities_for_profile
from flexible_factory.modules import (H_MODULE_IDS, H_MODULES,
                                      MODULE_NAMING_VERSION, legacy_phase_for,
                                      module_catalog, module_id_for,
                                      module_metadata, module_name_for,
                                      normalize_module_id)
from flexible_factory.simulation.contract import (build_contract_extra,
                                                  config_digest)

SRC = Path(__file__).resolve().parent.parent / "src" / "flexible_factory"

# 旧类名 -> 规范名; 仅允许在定义模块内的别名赋值和兼容 shim 中出现.
OLD_CLASS_NAMES = {
    "Stage4Coordinator": "RunCoordinator",
    "Stage4Task": "OperationTask",
    "Stage1UnitController": "BaseUnitController",
    "Stage2UnitController": "MotionUnitController",
    "Stage3UnitController": "StationUnitController",
    "Stage4UnitController": "FlowUnitController",
    "Stage2TaskState": "MotionTaskState",
    "Stage2Safety": "MotionSafety",
    "Stage4UnitControllerError": "FlowUnitControllerError",
    "Stage4Runtime": "FlowRuntime",
    "Stage3Runtime": "SessionRuntime",
    "Stage3ArmRuntime": "SessionArmRuntime",
    "Stage3RuntimeBuildError": "StationRuntimeBuildError",
    "Stage4Scene": "FlowScene",
    "Stage3Scene": "StationScene",
    "Stage1Scene": "BaseScene",
    "Stage4Unit": "FlowUnit",
    "Stage3Unit": "StationUnit",
    "Stage4Layout": "FlowLayout",
    "Stage3Layout": "StationLayout",
    "UnitSpec4": "FlowUnitSpec",
    "UnitView4": "FlowUnitView",
    "Stage4SceneError": "FlowSceneError",
    "Stage3SceneError": "StationSceneError",
    "Stage2SuctionController": "MotionSuctionController",
    "Stage2AttachResult": "MotionAttachResult",
    "Stage2ReleaseResult": "MotionReleaseResult",
}
OLD_FUNCTION_NAMES = {
    "build_stage4_scene": "build_flow_scene",
    "adopt_stage4_scene": "adopt_flow_scene",
    "adopt_stage3_scene": "adopt_station_scene",
    "build_stage3_runtime": "build_station_runtime",
}
# 兼容 shim 允许从实现模块导入旧名, 但不得定义第二份实现.
IMPORT_SHIMS = {
    "simulation/unit_controller_dual.py",
    "simulation/runtime_dual.py",
}


def _load_aliases(module_path: str):
    import importlib

    return importlib.import_module(module_path)


# ═══════════════════════════════════════════════════════════════
# H1: 模块 ID
# ═══════════════════════════════════════════════════════════════

def test_h_module_catalog_is_stable_and_unique():
    assert H_MODULE_IDS == (
        "h-cli", "h-api", "h-application", "h-domain", "h-simulation",
        "h-persistence", "h-artifacts", "h-scenarios", "h-frontend")
    assert len(set(H_MODULE_IDS)) == len(H_MODULES)
    assert len({row.module_name for row in H_MODULES}) == len(H_MODULES)
    assert len({row.package for row in H_MODULES}) == len(H_MODULES)
    assert MODULE_NAMING_VERSION == "v1_module_naming_20261127"
    assert spec.MODULE_NAMING_VERSION == MODULE_NAMING_VERSION


def test_module_id_normalization_accepts_id_name_package_and_path():
    assert normalize_module_id("h-simulation") == "h-simulation"
    assert normalize_module_id("H-Simulation") == "h-simulation"
    assert normalize_module_id("simulation") == "h-simulation"
    assert normalize_module_id("flexible_factory.simulation") == "h-simulation"
    assert normalize_module_id(
        "src/flexible_factory/simulation/scene.py") == "h-simulation"
    assert module_id_for("flexible_factory.frontend") == "h-frontend"
    assert module_id_for("docs/scene_artifacts") == "h-scenarios"
    assert module_name_for("h-application") == "application"
    assert legacy_phase_for("h-simulation") == "stage4"
    with pytest.raises(ValueError):
        normalize_module_id("stage4")  # 阶段标签不能反向映射为唯一模块
    with pytest.raises(ValueError):
        normalize_module_id("unknown-module")


def test_module_metadata_is_versioned_and_legacy_is_optional():
    data = module_metadata("h-simulation", include_legacy=True)
    assert data["module_id"] == "h-simulation"
    assert data["module_name"] == "simulation"
    assert data["legacy_phase"] == "stage4"
    assert data["naming_version"] == MODULE_NAMING_VERSION
    assert "legacy_phase" not in module_metadata("h-frontend")
    assert module_metadata("h-frontend")["naming_version"] == \
        MODULE_NAMING_VERSION
    catalog = module_catalog()
    assert len(catalog) == len(H_MODULES)
    assert {row["module_id"] for row in catalog} == set(H_MODULE_IDS)


# ═══════════════════════════════════════════════════════════════
# H2: 类名兼容别名
# ═══════════════════════════════════════════════════════════════

def test_core_class_names_are_single_implementations():
    from flexible_factory.application import coordinator
    from flexible_factory.domain import tasks
    from flexible_factory.simulation import (layout, layout_dual,
                                             runtime, runtime_common, scene,
                                             scene_base, scene_dual,
                                             unit_controller,
                                             unit_controller_base,
                                             unit_controller_motion)
    from flexible_factory.simulation.motion import safety, suction

    pairs = [
        (tasks.Stage4Task, tasks.OperationTask),
        (coordinator.Stage4Coordinator, coordinator.RunCoordinator),
        (unit_controller_base.Stage1UnitController,
         unit_controller_base.BaseUnitController),
        (unit_controller_motion.Stage2UnitController,
         unit_controller_motion.MotionUnitController),
        (unit_controller.Stage3UnitController,
         unit_controller.StationUnitController),
        (unit_controller.Stage4UnitController,
         unit_controller.FlowUnitController),
        (unit_controller_motion.Stage2TaskState,
         unit_controller_motion.MotionTaskState),
        (safety.Stage2Safety, safety.MotionSafety),
        (unit_controller.Stage4UnitControllerError,
         unit_controller.FlowUnitControllerError),
        (runtime.Stage4Runtime, runtime.FlowRuntime),
        (runtime.Stage3RuntimeBuildError, runtime.StationRuntimeBuildError),
        (runtime_common.Stage3Runtime, runtime_common.SessionRuntime),
        (runtime_common.Stage3ArmRuntime, runtime_common.SessionArmRuntime),
        (runtime.RuntimeBuildError, runtime.FlowRuntimeBuildError),
        (scene_base.Stage1Scene, scene_base.BaseScene),
        (scene_dual.Stage3Scene, scene_dual.StationScene),
        (scene_dual.Stage3Unit, scene_dual.StationUnit),
        (scene_dual.Stage3SceneError, scene_dual.StationSceneError),
        (scene.Stage4Scene, scene.FlowScene),
        (scene.Stage4Unit, scene.FlowUnit),
        (scene.Stage4SceneError, scene.FlowSceneError),
        (layout_dual.Stage3Layout, layout_dual.StationLayout),
        (layout.Stage4Layout, layout.FlowLayout),
        (layout.UnitSpec4, layout.FlowUnitSpec),
        (layout.UnitView4, layout.FlowUnitView),
        (suction.Stage2SuctionController, suction.MotionSuctionController),
        (suction.Stage2AttachResult, suction.MotionAttachResult),
        (suction.Stage2ReleaseResult, suction.MotionReleaseResult),
    ]
    for old, new in pairs:
        assert old is new, f"{old!r} 不是 {new!r} 的别名"

    assert scene.build_stage4_scene is scene.build_flow_scene
    assert scene.adopt_stage4_scene is scene.adopt_flow_scene
    assert scene_dual.adopt_stage3_scene is scene_dual.adopt_station_scene
    assert runtime.build_stage3_runtime is runtime.build_station_runtime


def test_source_does_not_reference_old_names_outside_alias_declarations():
    old_names = set(OLD_CLASS_NAMES) | set(OLD_FUNCTION_NAMES)
    violations: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        relative = path.relative_to(SRC).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id in old_names and \
                    isinstance(node.ctx, ast.Load):
                violations.append(f"{relative}:{node.lineno}: Name {node.id}")
            elif isinstance(node, ast.Attribute) and node.attr in old_names:
                violations.append(
                    f"{relative}:{node.lineno}: Attribute {node.attr}")
            elif isinstance(node, ast.ImportFrom):
                if relative in IMPORT_SHIMS:
                    continue
                for alias in node.names:
                    if alias.name in old_names:
                        violations.append(
                            f"{relative}:{node.lineno}: import {alias.name}")
    assert not violations, "旧阶段类名只允许出现在兼容别名/兼容 shim: " + \
        "; ".join(violations)


# ═══════════════════════════════════════════════════════════════
# H3: 配置名与冻结摘要
# ═══════════════════════════════════════════════════════════════

def test_config_legacy_names_are_value_aliases():
    from flexible_factory.simulation import (config, config_dual,
                                             config_motion)

    pairs = [
        (config.STAGE4_CONTRACT_VERSION, config.FLOW_CONTRACT_VERSION),
        (config.STAGE4_CONTROLLER_ID, config.FLOW_CONTROLLER_ID),
        (config.STAGE4_COORDINATOR_ID, config.RUN_COORDINATOR_ID),
        (config.STAGE4_RUNNER_ID, config.FLOW_RUNNER_ID),
        (config.STAGE4_PHASE, config.FLOW_EXECUTION_PROFILE),
        (config.STAGE4_SCENE_BUILDER_VERSION,
         config.FLOW_SCENE_BUILDER_VERSION),
        (config.STAGE4_TASK_FLOW_VERSION, config.FLOW_TASK_FLOW_VERSION),
        (config.STAGE4_RESOURCE_POLICY_VERSION,
         config.FLOW_RESOURCE_POLICY_VERSION),
        (config.STAGE4_AGV_ROUTE_VERSION, config.FLOW_AGV_ROUTE_VERSION),
        (config.STAGE4_MATERIAL_MODEL_VERSION,
         config.FLOW_MATERIAL_MODEL_VERSION),
        (config.STAGE4_METRICS_VERSION, config.FLOW_METRICS_VERSION),
        (config.STAGE4_LAYOUT_NAME, config.FLOW_LAYOUT_NAME),
        (config.STAGE4_SCENARIOS, config.FLOW_SCENARIOS),
        (config.STAGE4_FAULT_CHOICES, config.FLOW_FAULT_CHOICES),
        (config_motion.STAGE2_CONTRACT_VERSION,
         config_motion.MOTION_CONTRACT_VERSION),
        (config_motion.STAGE2_CONTROLLER_ID,
         config_motion.MOTION_CONTROLLER_ID),
        (config_motion.STAGE2_RUNNER_ID, config_motion.MOTION_RUNNER_ID),
        (config_motion.STAGE2_PHASE, config_motion.MOTION_PHASE),
        (config_motion.STAGE2_FAULT_CHOICES,
         config_motion.MOTION_FAULT_CHOICES),
        (config_dual.STAGE3_CONTRACT_VERSION,
         config_dual.STATION_CONTRACT_VERSION),
        (config_dual.STAGE3_CONTROLLER_ID,
         config_dual.STATION_CONTROLLER_ID),
        (config_dual.STAGE3_COORDINATOR_ID,
         config_dual.STATION_COORDINATOR_ID),
        (config_dual.STAGE3_RUNNER_ID, config_dual.STATION_RUNNER_ID),
        (config_dual.STAGE3_PHASE, config_dual.STATION_PHASE),
        (config_dual.STAGE3_SCENE_BUILDER_VERSION,
         config_dual.STATION_SCENE_BUILDER_VERSION),
        (config_dual.STAGE3_TASK_FLOW_VERSION,
         config_dual.STATION_TASK_FLOW_VERSION),
        (config_dual.STAGE3_RESOURCE_POLICY_VERSION,
         config_dual.STATION_RESOURCE_POLICY_VERSION),
        (config_dual.STAGE3_AGV_ROUTE_VERSION,
         config_dual.STATION_AGV_ROUTE_VERSION),
        (config_dual.STAGE3_LAYOUT_NAME, config_dual.STATION_LAYOUT_NAME),
        (config_dual.STAGE3_SCENARIOS, config_dual.STATION_SCENARIOS),
        (config_dual.STAGE3_FAULT_CHOICES,
         config_dual.STATION_FAULT_CHOICES),
    ]
    for old, new in pairs:
        assert old == new
    # 冻结的工件契约 ID 有意保留历史类名, 不随本次类名迁移变化.
    assert spec.CONTROLLER_ID.endswith("Stage4UnitController")
    assert spec.COORDINATOR_ID.endswith("Stage4Coordinator")
    assert config_dual.STATION_CONTROLLER_ID.endswith("Stage3UnitController")
    assert config_motion.MOTION_CONTROLLER_ID.endswith(
        "Stage2UnitController")


def test_config_digest_is_frozen_for_existing_artifacts():
    # 该值来自 v005 受保护工件的 config.digest 校验链; 命名迁移不得改动它.
    assert config_digest() == (
        "c132340c0cdbbbfcb8ebf10a0f42a73d260d14d2aa267801c676e8ba30a5ae9d")


# ═══════════════════════════════════════════════════════════════
# H1/H4: manifest、契约、场景 profile 与运行快照
# ═══════════════════════════════════════════════════════════════

def _manifest(schema_version: str, *, module: bool) -> dict:
    data = {
        "schema_version": schema_version,
        "product_version": spec.PRODUCT_VERSION,
        "scene_contract_version": spec.SCENE_CONTRACT_VERSION,
        "artifact_id": "v1/L5_UFLOW/v001_test",
        "created_at": "2026-11-27T12:00:00+08:00",
        "source_phase": "v1",
        "protected": True,
        "parent_artifact": None,
        "code": {},
        "config": {"digest": config_digest(), "summary": {}},
        "simulator": {"product_version": "4.10.0.0"},
        "models": [],
        "layout": {"name": "L5_UFLOW"},
        "objects": [],
        "geometry": {},
        "tool": {},
        "physics": {},
        "scripts": {},
        "builder": {"version": "test"},
        "contract": {"ok": True},
        "artifact": {"scene_file": "scene.ttt", "sha256": "0" * 64,
                     "size": 0},
        "extra": {"v1": {}},
    }
    if module:
        data["module"] = module_metadata("h-scenarios", include_legacy=True)
        data["module_ids"] = list(H_MODULE_IDS)
    return data


def test_manifest_schema_requires_module_for_2_1_and_accepts_2_0():
    assert spec.SCHEMA_VERSION == "2.1"
    old = _manifest("2.0", module=False)
    assert sa.checks_ok(sa.validate_manifest_schema(old))
    new = _manifest(spec.SCHEMA_VERSION, module=True)
    assert sa.checks_ok(sa.validate_manifest_schema(new))
    missing = _manifest(spec.SCHEMA_VERSION, module=False)
    assert not sa.checks_ok(sa.validate_manifest_schema(missing))


def test_contract_extra_reports_module_ids():
    extra = build_contract_extra()
    assert extra["module"]["module_id"] == "h-scenarios"
    assert extra["module"]["naming_version"] == MODULE_NAMING_VERSION
    assert "h-simulation" in extra["module_ids"]
    assert "h-application" in extra["module_ids"]
    controller = extra["controller"]
    assert controller["module_id"] == "h-simulation"
    assert controller["coordinator_module_id"] == "h-application"
    assert controller["runner_module_id"] == "h-application"
    assert controller["execution_profile"] == "v1"
    # 旧契约 ID 不变, 旧工件继续可校验.
    assert controller["id"] == spec.CONTROLLER_ID
    assert controller["coordinator"] == spec.COORDINATOR_ID


def test_scene_profile_reports_h_scenarios_module():
    capabilities = capabilities_for_profile("full_flow", default_catalog())
    data = capabilities.as_dict()
    assert data["module"]["module_id"] == "h-scenarios"
    assert data["module"]["naming_version"] == MODULE_NAMING_VERSION


def test_device_binding_and_execution_report_report_h_simulation_module():
    from flexible_factory.simulation.device_binding import binding_for
    from flexible_factory.simulation.execution.base import (ExecutionReport,
                                                            ExecutionState)

    data = binding_for("arm_A").as_dict()
    assert data["module_id"] == "h-simulation"
    assert data["device_type"] == "arm"

    report = ExecutionReport(
        execution_id="arm_A#1", device_id="arm_A", operation_id="op_A",
        state=ExecutionState.SUCCEEDED, finished=True)
    assert report.as_dict()["module_id"] == "h-simulation"


def test_run_snapshot_reports_h_application_module():
    snapshot = RunSnapshot(
        run_id="run_test", catalog_version="v1",
        operations=(), materials=(), genealogy=(), resource_events=(),
        run_events=())
    assert snapshot.module_id == "h-application"
    assert snapshot.module_name == "application"
    assert snapshot.legacy_phase == "stage4"
    assert snapshot.module_naming_version == MODULE_NAMING_VERSION
    assert snapshot.snapshot_version == RUN_SNAPSHOT_VERSION
    assert RUN_SNAPSHOT_VERSION == "v1_run_snapshot_20261127c"