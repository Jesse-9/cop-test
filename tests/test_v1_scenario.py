"""声明式场景文件与启动前预检的纯逻辑测试 (不需要 CoppeliaSim)."""

from __future__ import annotations

import json

import pytest

from flexible_factory.artifacts.store import ArtifactNotFoundError
from flexible_factory.application.scenario import (ScenarioError,
                                                   load_scenario_file,
                                                   parse_scenario,
                                                   validate_scenario)
from flexible_factory.domain import rules as cfg
from flexible_factory.domain.default_process import default_catalog
from flexible_factory.persistence.db import (CatalogDatabase,
                                              initialize_database)
from flexible_factory.persistence.orders import OrderRepository
from order_fixtures import full_flow_order

CATALOG = default_catalog()
ARTIFACT_ID = "v1/L5_UFLOW/v001_test"


class _Artifact:
    artifact_id = ARTIFACT_ID
    manifest = {
        "objects": [{"alias": "Cart2"}, {"alias": "Cart2_Tray"}],
        "extra": {"v1": {
            "scene_profile": "full_flow",
            "material_model": {"types": list(cfg.ITEM_TYPES)},
        }},
    }


class _Store:
    def __init__(self, manifest=None):
        self.artifact = _Artifact()
        if manifest is not None:
            self.artifact.manifest = manifest

    def find(self, ref):
        if ref != ARTIFACT_ID:
            raise ArtifactNotFoundError(f"unknown {ref!r}")
        return self.artifact


def _payload(**overrides):
    data = {
        "schema_version": "v1_scenario_20261128b",
        "scenario_id": "full_flow_default",
        "artifact_id": ARTIFACT_ID,
        "scene_profile": "full_flow",
        "order": {"order_id": "order-full-flow-001", "version": 1},
        "transport_fleet": "single",
        "max_sim_time": 1200.0,
        "path_reuse": "off",
        "record_video": False,
        "devices": {"add": [], "remove": []},
    }
    data.update(overrides)
    return data


@pytest.fixture()
def repository(tmp_path):
    database = CatalogDatabase(tmp_path / "scenario.db")
    initialize_database(database)
    repo = OrderRepository(database)
    repo.create_order(
        full_flow_order(), catalog_version=CATALOG.version)
    return repo


def _spec(**overrides):
    return parse_scenario(_payload(**overrides), source="test")


def _validate(spec, repository, *, store=None):
    return validate_scenario(
        spec, catalog=CATALOG, artifact_store=store or _Store(),
        order_repository=repository)


def _code(action) -> str:
    with pytest.raises(ScenarioError) as excinfo:
        action()
    return excinfo.value.code


# ═══════════════════════════════════════════════════════════════
# 文件解析
# ═══════════════════════════════════════════════════════════════

def test_parse_accepts_minimal_payload():
    spec_data = _spec()
    assert spec_data.scenario_id == "full_flow_default"
    assert spec_data.added_device_ids == ()
    assert spec_data.removed_device_ids == ()
    assert spec_data.record_video is False


def test_parse_defaults_path_reuse_to_cache_then_plan():
    data = _payload()
    data.pop("path_reuse")
    spec_data = parse_scenario(data, source="test")
    assert spec_data.path_reuse == "CACHE_THEN_PLAN"
    assert spec_data.as_dict()["path_reuse"] == "CACHE_THEN_PLAN"


def test_parse_keeps_explicit_path_reuse_off():
    assert _spec(path_reuse="off").path_reuse == "off"


@pytest.mark.parametrize(("override", "code"), [
    ({"schema_version": "v2"}, "SCENARIO_VERSION_UNSUPPORTED"),
    ({"batch": {"RAW_A": 1}}, "SCENARIO_UNKNOWN_FIELD"),
    ({"devices": {"add": [], "remove": [], "x": []}},
     "SCENARIO_UNKNOWN_FIELD"),
    ({"order": {"order_id": "o", "version": 0}},
     "SCENARIO_FILE_INVALID"),
    ({"transport_fleet": "triple"}, "SCENARIO_FILE_INVALID"),
    ({"path_reuse": "unknown"}, "SCENARIO_FILE_INVALID"),
    ({"record_video": "yes"}, "SCENARIO_FILE_INVALID"),
])
def test_parse_rejects_invalid_fields(override, code):
    assert _code(lambda: _spec(**override)) == code


def test_load_scenario_file_checks_scenario_id_and_json(tmp_path):
    path = tmp_path / "wrong_name.json"
    path.write_text(json.dumps(_payload()), encoding="utf-8")
    assert _code(lambda: load_scenario_file(str(path))) == \
        "SCENARIO_FILE_INVALID"

    path.write_text("{", encoding="utf-8")
    assert _code(lambda: load_scenario_file(str(path))) == \
        "SCENARIO_FILE_INVALID"


# ═══════════════════════════════════════════════════════════════
# 预检与投影
# ═══════════════════════════════════════════════════════════════

def test_validate_default_scenario(repository):
    validation = _validate(_spec(), repository)
    assert validation.report["artifact_id"] == ARTIFACT_ID
    assert validation.report["scene_profile"] == "full_flow"
    assert "cart_2" in validation.projection.active_device_ids
    assert validation.report["preflight"]["ok"] is True
    assert validation.run_context().scenario_id == "full_flow_default"


def test_validate_remove_noncritical_device(repository):
    validation = _validate(_spec(
        devices={"add": [], "remove": ["cart_2"]}), repository)
    assert "cart_2" not in validation.projection.active_device_ids
    assert validation.projection.report[
        "projected_candidate_devices"]["transport_DE"] == ["agv_1"]


def test_validate_add_existing_cart2_is_idempotent(repository):
    validation = _validate(_spec(
        devices={"add": ["cart_2"], "remove": []}), repository)
    assert "cart_2" in validation.projection.active_device_ids
    assert validation.projection.added_device_ids == ("cart_2",)
    assert validation.projection.report[
        "projected_candidate_devices"]["transport_DE"] == [
        "agv_1", "cart_2"]


def test_validate_remove_critical_device_is_rejected(repository):
    assert _code(lambda: _validate(_spec(
        devices={"add": [], "remove": ["arm_A"]}), repository)) == \
        "SCENARIO_DEVICE_REMOVAL_INVALID"


def test_validate_add_requires_registered_and_bound_device(repository):
    assert _code(lambda: _validate(_spec(
        devices={"add": ["agv_2"], "remove": []}), repository)) == \
        "SCENARIO_DEVICE_NOT_REGISTERED"


def test_validate_add_requires_manifest_alias(repository):
    store = _Store(manifest={
        "objects": [],
        "extra": {"v1": {
            "scene_profile": "full_flow",
            "material_model": {"types": list(cfg.ITEM_TYPES)},
        }},
    })
    assert _code(lambda: _validate(
        _spec(devices={"add": ["cart_2"], "remove": []}),
        repository, store=store)) == "SCENARIO_DEVICE_UNBOUND"


def test_validate_add_logic_device_uses_profile_baseline(repository):
    # full_flow profile 的基线不含 logic_MVP; add 必须真正改变活动目录.
    validation = _validate(_spec(
        devices={"add": ["logic_MVP"], "remove": []}), repository)
    assert "logic_MVP" in validation.projection.active_device_ids
    assert validation.projection.added_device_ids == ("logic_MVP",)


def test_validate_profile_mismatch(repository):
    assert _code(lambda: _validate(
        _spec(scene_profile="assembly_mvp"), repository)) == \
        "SCENARIO_ARTIFACT_MISMATCH"


def test_validate_order_not_found(repository):
    assert _code(lambda: _validate(
        _spec(order={"order_id": "missing", "version": 1}),
        repository)) == "SCENARIO_ORDER_NOT_FOUND"


def test_validate_dual_requires_cart2(repository):
    assert _code(lambda: _validate(_spec(
        transport_fleet="dual",
        devices={"add": [], "remove": ["cart_2"]}), repository)) == \
        "SCENARIO_DEVICE_REMOVAL_INVALID"


def test_validate_artifact_not_found(repository):
    spec_data = _spec(artifact_id="v1/missing")
    assert _code(lambda: _validate(spec_data, repository)) == \
        "SCENARIO_ARTIFACT_NOT_FOUND"


def test_run_record_compact_summary_keeps_scenario_context():
    from flexible_factory.persistence.runs import _compact_summary
    summary = {
        "scenario": "full_flow",
        "path_reuse": {
            "mode": "CACHE_THEN_PLAN",
            "by_phase": {"PLACING:place": {"replay": 1}},
        },
        "scenario_context": {
            "scenario_id": "demo",
            "active_device_ids": ["agv_1"],
            "policy_version": "v1_scenario_extension_20261127",
        },
    }
    compact = _compact_summary(summary)
    assert compact["scenario"] == "full_flow"
    assert compact["path_reuse"] == summary["path_reuse"]
    assert compact["scenario_context"] == summary["scenario_context"]
