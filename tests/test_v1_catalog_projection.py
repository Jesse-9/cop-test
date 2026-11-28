"""场景目录投影的纯逻辑测试 (不需要 CoppeliaSim)."""

from __future__ import annotations

import pytest

from flexible_factory.application.catalog_projection import (ScenarioError,
                                                             project_catalog)
from flexible_factory.domain.default_process import default_catalog
from flexible_factory.domain.process_model import DeviceSpec, ProcessCatalog


def _baseline():
    return tuple(device.id for device in default_catalog().devices)


def _with_device(device: DeviceSpec) -> ProcessCatalog:
    base = default_catalog()
    return ProcessCatalog(
        recipes=base.recipes, capabilities=base.capabilities,
        devices=(*base.devices, device), zones=base.zones,
        known_resources=base.known_resources, version=base.version)


def _code(action) -> str:
    with pytest.raises(ScenarioError) as excinfo:
        action()
    return excinfo.value.code


# ═══════════════════════════════════════════════════════════════
# 基线 / 增删
# ═══════════════════════════════════════════════════════════════

def test_baseline_must_be_explicit_and_non_empty():
    catalog = default_catalog()
    assert _code(lambda: project_catalog(
        catalog, baseline_device_ids=())) == "SCENARIO_FILE_INVALID"


def test_projection_active_ids_are_explicit_and_source_is_unchanged():
    catalog = default_catalog()
    source_before = {
        op.id: tuple(op.candidate_devices)
        for recipe in catalog.recipes for op in recipe.operations
    }
    baseline = tuple(device.id for device in catalog.devices
                     if device.id not in {"cart_2", "logic_MVP"})
    projection = project_catalog(
        catalog, baseline_device_ids=baseline,
        added_device_ids=("logic_MVP",))
    assert projection.active_device_ids == (
        "arm_A", "arm_B", "arm_C", "arm_D", "arm_E",
        "agv_1", "logic_E", "logic_MVP")
    assert "cart_2" not in projection.active_device_ids
    # 源目录和源候选不被修改.
    assert {
        op.id: tuple(op.candidate_devices)
        for recipe in catalog.recipes for op in recipe.operations
    } == source_before


def test_candidate_filtering_preserves_original_for_diagnostics():
    catalog = default_catalog()
    projection = project_catalog(
        catalog, baseline_device_ids=_baseline(),
        removed_device_ids=("cart_2",))
    report = projection.report
    assert report["original_candidate_devices"]["transport_DE"] == [
        "agv_1", "cart_2"]
    assert report["projected_candidate_devices"]["transport_DE"] == [
        "agv_1"]
    assert report["removed_device_ids"] == ["cart_2"]
    assert "cart_2" not in projection.active_device_ids


def test_add_existing_bound_instance_is_idempotent():
    catalog = default_catalog()
    baseline = _baseline()
    projection = project_catalog(
        catalog, baseline_device_ids=baseline,
        added_device_ids=("cart_2",),
        manifest_aliases={"Cart2", "Cart2_Tray"})
    assert projection.active_device_ids == baseline
    assert projection.added_device_ids == ("cart_2",)


def test_add_new_registered_but_unbound_device_is_rejected():
    catalog = _with_device(DeviceSpec(
        id="agv_2", kind="agv", capabilities=("agv_transport",)))
    assert _code(lambda: project_catalog(
        catalog, baseline_device_ids=_baseline(),
        added_device_ids=("agv_2",))) == "SCENARIO_DEVICE_UNBOUND"


def test_add_device_requires_manifest_aliases():
    catalog = default_catalog()
    assert _code(lambda: project_catalog(
        catalog, baseline_device_ids=_baseline(),
        added_device_ids=("cart_2",), manifest_aliases=set()
    )) == "SCENARIO_DEVICE_UNBOUND"


def test_add_remove_conflict_and_unknown_ids():
    catalog = default_catalog()
    assert _code(lambda: project_catalog(
        catalog, baseline_device_ids=_baseline(),
        added_device_ids=("cart_2",),
        removed_device_ids=("cart_2",)
    )) == "SCENARIO_DEVICE_ADD_REMOVE_CONFLICT"
    assert _code(lambda: project_catalog(
        catalog, baseline_device_ids=_baseline(),
        added_device_ids=("missing",)
    )) == "SCENARIO_DEVICE_NOT_REGISTERED"
    assert _code(lambda: project_catalog(
        catalog, baseline_device_ids=_baseline(),
        removed_device_ids=("missing",)
    )) == "SCENARIO_DEVICE_NOT_REGISTERED"
    assert _code(lambda: project_catalog(
        catalog, baseline_device_ids=("missing",)
    )) == "SCENARIO_DEVICE_NOT_REGISTERED"


def test_removing_critical_device_raises_stable_error():
    catalog = default_catalog()
    assert _code(lambda: project_catalog(
        catalog, baseline_device_ids=_baseline(),
        removed_device_ids=("arm_A",)
    )) == "SCENARIO_DEVICE_REMOVAL_INVALID"


def test_added_logic_device_is_active_without_new_physical_object():
    catalog = default_catalog()
    baseline = tuple(device.id for device in catalog.devices
                     if device.id != "logic_MVP")
    projection = project_catalog(
        catalog, baseline_device_ids=baseline,
        added_device_ids=("logic_MVP",))
    assert "logic_MVP" in projection.active_device_ids
    assert projection.catalog.device("logic_MVP").physical is False
    assert projection.report["projected_candidate_devices"]["transport_DE"] == [
        "agv_1", "cart_2"]
