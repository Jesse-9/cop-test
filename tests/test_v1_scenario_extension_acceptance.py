"""场景契约与扩展验收收尾的 focused 测试 (不需要 CoppeliaSim).

覆盖 closeout 规划的三条纯逻辑路径:

- 默认目录/绑定/快照仍与命名迁移基线一致;
- 已注册设备类型（AGV）的第二个实例 `cart_2` 可被发现、绑定和预检;
- 删除非关键设备在显式 ``removed_device_ids`` 策略下可运行预检通过;
- 删除关键能力设备在启动前失败并给出明确诊断;
- 删除设备后的目录 seed 不再产生悬空绑定。
"""

from __future__ import annotations

import pytest

from flexible_factory.application.catalog import (scene_binding_records,
                                                   validate_scenario_catalog)
from flexible_factory.domain.default_process import (DEFAULT_RECIPE_ID,
                                                     default_catalog)
from flexible_factory.domain.process_model import ProcessCatalog
from flexible_factory.domain.scene_profile import capabilities_for_profile
from flexible_factory.persistence.errors import CatalogIntegrityError
from flexible_factory.simulation.contract import config_digest, layout_digest
from flexible_factory.simulation.device_binding import (binding_for,
                                                        validate_bindings)


# ═══════════════════════════════════════════════════════════════
# 场景构造
# ═══════════════════════════════════════════════════════════════

def _catalog_without(removed_device_ids) -> ProcessCatalog:
    """保持工序候选不变, 只从目录删除设备实例; 用于验证可选删除语义."""
    base = default_catalog()
    removed = set(removed_device_ids)
    return ProcessCatalog(
        recipes=base.recipes, capabilities=base.capabilities,
        devices=tuple(device for device in base.devices
                      if device.id not in removed),
        zones=base.zones, known_resources=base.known_resources,
        version=base.version)


# ═══════════════════════════════════════════════════════════════
# 默认场景
# ═══════════════════════════════════════════════════════════════

def test_default_scenario_preflight_and_frozen_digests():
    catalog = default_catalog()
    report = validate_scenario_catalog(catalog)
    assert report["ok"], report["errors"]
    assert report["policy_version"] == "v1_scenario_extension_20261127"
    assert report["removed_device_ids"] == []
    assert report["catalog"]["ok"] and report["bindings"]["ok"]
    assert config_digest() == (
        "c132340c0cdbbbfcb8ebf10a0f42a73d260d14d2aa267801c676e8ba30a5ae9d")
    assert layout_digest() == (
        "ed7759fddfc55eb546fd29363cea003898236cac6a85b32f2cf9717b72afddef")


# ═══════════════════════════════════════════════════════════════
# 增加已注册设备类型的实例
# ═══════════════════════════════════════════════════════════════

def test_registered_agv_instance_is_available_for_scenario_extension():
    catalog = default_catalog()
    agvs = [device for device in catalog.devices if device.kind == "agv"]
    assert [device.id for device in agvs] == ["agv_1", "cart_2"]
    assert agvs[0].capabilities == agvs[1].capabilities == (
        "agv_transport",)

    cart2 = binding_for("cart_2")
    assert cart2.kind == "agv"
    assert cart2.device_type == "agv"
    assert cart2.zones == ("agv",)
    assert "dock_D" in cart2.resources and "dock_E" in cart2.resources

    operation_ids = {operation.id for operation
                     in catalog.operations_for_device("cart_2")}
    assert "transport_DE" in operation_ids
    assert validate_scenario_catalog(catalog)["ok"]


def test_scene_profile_lists_registered_device_instances():
    capabilities = capabilities_for_profile("full_flow", default_catalog())
    data = capabilities.as_dict()
    assert data["profile_version"] == "v1_scene_profile_20261127"
    rows = {row["device_id"]: row for row in data["devices"]}
    assert {"arm_A", "agv_1", "cart_2", "logic_E"} <= set(rows)
    assert "logic_MVP" not in rows       # full_flow 不包含 MVP 扩展模板
    assert rows["cart_2"]["device_type"] == "agv"
    assert rows["cart_2"]["capabilities"] == ["agv_transport"]
    assert rows["agv_1"]["device_type"] == "agv"


# ═══════════════════════════════════════════════════════════════
# 删除设备实例
# ═══════════════════════════════════════════════════════════════

def test_remove_non_critical_device_requires_explicit_policy():
    catalog = _catalog_without({"cart_2"})
    strict = catalog.validate_report()
    assert not strict["ok"]
    assert any("未知设备" in row and "cart_2" in row
               for row in strict["errors"])

    report = validate_scenario_catalog(
        catalog, removed_device_ids={"cart_2"})
    assert report["ok"], report["errors"]
    assert report["removed_device_ids"] == ["cart_2"]
    assert any(row["name"].endswith("optional_devices_missing")
               for row in report["catalog"]["checks"])
    assert report["bindings"]["ignored_bindings"] == ["cart_2"]
    checks = {row["name"]: row["ok"]
              for row in report["bindings"]["checks"]}
    assert checks["removed_devices_absent"] is True


def test_remove_non_critical_device_keeps_binding_seed_clean():
    catalog = _catalog_without({"cart_2"})
    with pytest.raises(CatalogIntegrityError):
        scene_binding_records(catalog)

    records = scene_binding_records(
        catalog, removed_device_ids={"cart_2"})
    assert records
    assert not any(row.device_id == "cart_2" for row in records)
    assert {row.device_id for row in records} >= {"arm_A", "agv_1"}


def test_remove_critical_capability_is_rejected_before_start():
    catalog = _catalog_without({"agv_1", "cart_2"})
    report = validate_scenario_catalog(
        catalog, removed_device_ids={"agv_1", "cart_2"})
    assert not report["ok"]
    text = "\n".join(report["errors"])
    assert "缺少可用候选设备" in text
    assert "transport_BA" in text or "transport_DE" in text
    assert not report["bindings"]["ok"]


def test_removed_device_still_present_is_reported():
    report = validate_scenario_catalog(
        default_catalog(), removed_device_ids={"cart_2"})
    assert not report["ok"]
    text = "\n".join(report["errors"])
    assert "仍存在于目录中" in text
    assert "cart_2" in text
    with pytest.raises(CatalogIntegrityError):
        scene_binding_records(default_catalog(),
                              removed_device_ids={"cart_2"})


def test_removed_arm_requires_remaining_candidate_or_fails():
    catalog = _catalog_without({"arm_A"})
    report = validate_scenario_catalog(
        catalog, removed_device_ids={"arm_A"})
    assert not report["ok"]
    assert any("缺少可用候选设备" in row for row in report["errors"])
    # 目录覆盖/绑定本身仍然可解释: 已删除的 arm_A 不作为 orphan 重复报错.
    assert report["bindings"]["removed_devices_absent"] is True
    assert report["bindings"]["ignored_bindings"] == ["arm_A"]


# ═══════════════════════════════════════════════════════════════
# 绑定校验参数保持默认严格
# ═══════════════════════════════════════════════════════════════

def test_default_binding_validation_stays_strict():
    catalog = _catalog_without({"cart_2"})
    report = validate_bindings(catalog)
    assert not report["ok"]
    assert any("cart_2" in row for row in report["errors"])
    assert report["removed_device_ids"] == []
    assert report["ignored_bindings"] == []