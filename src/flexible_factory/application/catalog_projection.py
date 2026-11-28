"""catalog_projection.py — 场景输入到本次运行目录的只读投影.

本模块是 `H-application` 的唯一场景目录适配层:

  - 输入是完整的 `ProcessCatalog`、显式 baseline 设备集合和场景文件的
    `devices.add` / `devices.remove`；
  - 输出是不可变 `ProcessCatalog` 及诊断报告，源目录保持不变；
  - 候选设备只在投影目录中过滤，`OperationTemplate` 的原始候选保存在报告里；
  - 不导入 CoppeliaSim、不写数据库、不修改 `default_catalog()`。

`devices.add` 只激活已登记且已绑定的实例，不创建物理对象、alias 或控制器；
新设备 ID 必须在 `H-simulation` 完成绑定和 adapter 后才能进入本层。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Mapping, Optional

from .. import spec
from ..domain.process_model import ProcessCatalog
from ..simulation.device_binding import DeviceBindingError, binding_for

__all__ = [
    "ScenarioCatalogProjection",
    "ScenarioError",
    "project_catalog",
]


class ScenarioError(RuntimeError):
    """场景输入/投影的稳定错误; CLI 只暴露 `code` 和 message."""

    def __init__(self, code: str, message: str, **details) -> None:
        super().__init__(str(message))
        self.code = str(code)
        self.details = dict(details)


@dataclass(frozen=True)
class ScenarioCatalogProjection:
    """一次运行的投影目录和可序列化诊断."""

    catalog: ProcessCatalog
    active_device_ids: tuple[str, ...]
    added_device_ids: tuple[str, ...]
    removed_device_ids: tuple[str, ...]
    report: Mapping[str, object]


def _normalize_ids(values: Iterable[str], *, field: str) -> tuple[str, ...]:
    out: list[str] = []
    for value in values or ():
        text = str(value or "").strip()
        if not text:
            raise ScenarioError(
                "SCENARIO_FILE_INVALID",
                f"{field} 含空设备 ID")
        if text not in out:
            out.append(text)
    return tuple(out)


def _require_registered(catalog: ProcessCatalog, ids: Iterable[str], *,
                        field: str) -> None:
    known = {device.id for device in catalog.devices}
    unknown = [device_id for device_id in ids if device_id not in known]
    if unknown:
        raise ScenarioError(
            "SCENARIO_DEVICE_NOT_REGISTERED",
            f"{field} 引用未登记设备: {unknown}")


def _check_add_binding(device_id: str,
                       manifest_aliases: Optional[set[str]]) -> None:
    try:
        binding = binding_for(device_id)
    except DeviceBindingError as exc:
        raise ScenarioError(
            "SCENARIO_DEVICE_UNBOUND",
            f"设备 {device_id!r} 没有静态绑定: {exc}") from exc
    if manifest_aliases is None:
        return
    required = {str(alias) for alias in binding.aliases if str(alias)}
    missing = sorted(required - manifest_aliases)
    if missing:
        raise ScenarioError(
            "SCENARIO_DEVICE_UNBOUND",
            f"设备 {device_id!r} 的工件 alias 缺失: {missing}")


def project_catalog(
        catalog: ProcessCatalog, *,
        baseline_device_ids: Iterable[str],
        added_device_ids: Iterable[str] = (),
        removed_device_ids: Iterable[str] = (),
        manifest_aliases: Optional[Iterable[str]] = None,
        template_ids: Optional[Iterable[str]] = None,
) -> ScenarioCatalogProjection:
    """生成一次运行的目录投影; ``baseline_device_ids`` 必须显式给出.

    ``baseline_device_ids`` 来自场景 profile 的目录策略，代表本次逻辑基线；
    函数不会默认使用完整目录。``added_device_ids`` / ``removed_device_ids``
    以显式集合表达场景文件差异；源 `catalog` 不被修改。
    ``template_ids`` 给出 profile 允许的工序模板；缺省表示保留目录全部模板。
    """
    baseline = _normalize_ids(
        baseline_device_ids, field="baseline_device_ids")
    if not baseline:
        raise ScenarioError(
            "SCENARIO_FILE_INVALID",
            "baseline_device_ids 必须由 profile 显式给出且非空")
    added = _normalize_ids(added_device_ids, field="devices.add")
    removed = _normalize_ids(removed_device_ids, field="devices.remove")
    allowed_templates = (None if template_ids is None
                         else frozenset(str(value) for value in template_ids))

    _require_registered(catalog, baseline, field="baseline_device_ids")
    _require_registered(catalog, added, field="devices.add")
    _require_registered(catalog, removed, field="devices.remove")

    conflict = sorted(set(added) & set(removed))
    if conflict:
        raise ScenarioError(
            "SCENARIO_DEVICE_ADD_REMOVE_CONFLICT",
            f"设备不能同时 add 和 remove: {conflict}")

    aliases = (None if manifest_aliases is None
               else {str(value) for value in manifest_aliases})
    for device_id in added:
        _check_add_binding(device_id, aliases)

    active_set = (set(baseline) | set(added)) - set(removed)
    active_devices = tuple(
        device for device in catalog.devices if device.id in active_set)
    active_ids = tuple(device.id for device in active_devices)
    inactive_ids = tuple(device.id for device in catalog.devices
                         if device.id not in active_set)

    original_candidates: dict[str, list[str]] = {}
    projected_candidates: dict[str, list[str]] = {}
    empty_operations: list[str] = []
    new_recipes = []
    for recipe in catalog.recipes:
        new_operations = []
        for operation in recipe.operations:
            if allowed_templates is not None \
                    and operation.id not in allowed_templates:
                continue
            original = tuple(str(value)
                             for value in operation.candidate_devices)
            projected = tuple(value for value in original
                              if value in active_set)
            original_candidates[operation.id] = list(original)
            projected_candidates[operation.id] = list(projected)
            if original and not projected:
                empty_operations.append(operation.id)
            new_operations.append(replace(
                operation, candidate_devices=projected))
        if new_operations:
            new_recipes.append(replace(
                recipe, operations=tuple(new_operations)))

    if empty_operations:
        raise ScenarioError(
            "SCENARIO_DEVICE_REMOVAL_INVALID",
            f"投影后工序没有可用候选设备: {empty_operations}")

    projected_catalog = ProcessCatalog(
        recipes=tuple(new_recipes),
        capabilities=catalog.capabilities,
        devices=active_devices,
        zones=catalog.zones,
        known_resources=catalog.known_resources,
        version=catalog.version)
    report = {
        "policy_version": spec.SCENARIO_EXTENSION_POLICY_VERSION,
        "catalog_version": catalog.version,
        "baseline_device_ids": list(baseline),
        "added_device_ids": list(added),
        "removed_device_ids": list(removed),
        "inactive_device_ids": list(inactive_ids),
        "active_device_ids": list(active_ids),
        "original_candidate_devices": original_candidates,
        "projected_candidate_devices": projected_candidates,
        "template_ids": (sorted(allowed_templates)
                         if allowed_templates is not None else None),
    }
    return ScenarioCatalogProjection(
        catalog=projected_catalog,
        active_device_ids=active_ids,
        added_device_ids=added,
        removed_device_ids=removed,
        report=report)
