"""scenario.py — 声明式场景文件加载与启动前预检.

本模块只处理 `scenarios/<scenario_id>.json`:

  - 严格解析 v1 JSON，拒绝未知字段/版本/非法类型；
  - 读取工件 manifest 判定 profile 和物理能力；
  - 通过 `catalog_projection` 生成本次运行专用目录；
  - 复用 `validate_scenario_catalog()` 和现有订单编译校验。

不创建 CoppeliaSim 连接、不写数据库、不持有句柄；`scenario run` 的 CLI
复用 `OrderService` 和现有 runner。
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Mapping

from .. import spec
from ..artifacts.store import (ArtifactError, ArtifactNotFoundError,
                               ArtifactStore)
from ..domain.fleet_policy import FLEET_MODES
from ..domain.order_compiler import OrderDagCompiler
from ..domain.orders import OrderSpec
from ..domain.scene_profile import (SCENE_PROFILES, SceneCapabilities,
                                    SceneProfileError,
                                    capabilities_from_manifest,
                                    order_profile_diagnostics)
from ..persistence.errors import (OrderNotFoundError,
                                  OrderVersionNotFoundError)
from ..persistence.orders import OrderRepository
from ..simulation.motion.path_reuse import PATH_REUSE_MODES
from .catalog import validate_scenario_catalog
from .catalog_projection import (ScenarioCatalogProjection, ScenarioError,
                                 project_catalog)

if TYPE_CHECKING:  # 仅类型标注, 不在运行期扩大 CLI 导入面
    from .orders import ScenarioRunContext

__all__ = [
    "ScenarioError",
    "ScenarioSpec",
    "ScenarioValidation",
    "load_scenario_file",
    "parse_scenario",
    "validate_scenario",
]

_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SCENARIO_FIELDS = {
    "schema_version", "scenario_id", "artifact_id", "scene_profile",
    "order", "transport_fleet", "max_sim_time", "path_reuse",
    "record_video", "devices",
}
_ORDER_FIELDS = {"order_id", "version"}
_DEVICE_FIELDS = {"add", "remove"}
_PATH_REUSE_CHOICES = ("off", *PATH_REUSE_MODES)


@dataclass(frozen=True)
class ScenarioSpec:
    """一次场景文件的不可变声明；不包含运行时句柄."""

    scenario_id: str
    artifact_id: str
    scene_profile: str
    order_id: str
    order_version: int
    transport_fleet: str = "single"
    max_sim_time: float = 1200.0
    #: 场景文件省略时默认启用缓存; 显式 "off" 仍可关闭.
    path_reuse: str = "CACHE_THEN_PLAN"
    record_video: bool = False
    added_device_ids: tuple[str, ...] = ()
    removed_device_ids: tuple[str, ...] = ()
    schema_version: str = spec.SCENARIO_SPEC_VERSION
    source: str = ""

    def as_dict(self) -> dict:
        return {
            "schema_version": self.schema_version,
            "scenario_id": self.scenario_id,
            "artifact_id": self.artifact_id,
            "scene_profile": self.scene_profile,
            "order": {"order_id": self.order_id,
                      "version": int(self.order_version)},
            "transport_fleet": self.transport_fleet,
            "max_sim_time": float(self.max_sim_time),
            "path_reuse": self.path_reuse,
            "record_video": bool(self.record_video),
            "devices": {
                "add": list(self.added_device_ids),
                "remove": list(self.removed_device_ids),
            },
        }


@dataclass(frozen=True)
class ScenarioValidation:
    """场景文件的只读预检结果; `report` 可直接 JSON 序列化."""

    spec: ScenarioSpec
    artifact_id: str
    scene_profile: str
    capabilities: SceneCapabilities
    projection: ScenarioCatalogProjection
    order: OrderSpec
    report: Mapping[str, object]

    def run_context(self) -> "ScenarioRunContext":
        """转换为 `OrderRunCommand` 的运行元数据."""
        from .orders import ScenarioRunContext
        return ScenarioRunContext(
            scenario_id=self.spec.scenario_id,
            active_device_ids=self.projection.active_device_ids,
            added_device_ids=self.projection.added_device_ids,
            removed_device_ids=self.projection.removed_device_ids,
            policy_version=spec.SCENARIO_EXTENSION_POLICY_VERSION,
        )


def _invalid(message: str) -> ScenarioError:
    return ScenarioError("SCENARIO_FILE_INVALID", message)


def _require_object(value, field: str) -> dict:
    if not isinstance(value, dict):
        raise _invalid(f"{field} 必须是对象")
    return value


def _require_text(data: dict, field: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise _invalid(f"{field} 必须是非空字符串")
    return value.strip()


def _require_bool(data: dict, field: str, *, default: bool) -> bool:
    if field not in data:
        return default
    value = data[field]
    if not isinstance(value, bool):
        raise _invalid(f"{field} 必须是布尔值")
    return value


def _require_number(data: dict, field: str, *, default: float) -> float:
    if field not in data:
        return default
    value = data[field]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _invalid(f"{field} 必须是数字")
    value = float(value)
    if value <= 0:
        raise _invalid(f"{field} 必须大于 0")
    return value


def _require_ids(data: dict, key: str, *, path: str) -> tuple[str, ...]:
    value = data.get(key, [])
    if not isinstance(value, list):
        raise _invalid(f"{path} 必须是数组")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise _invalid(f"{path} 只能包含非空字符串")
        text = item.strip()
        if text not in out:
            out.append(text)
    return tuple(out)


def parse_scenario(data: object, *, source: str = "") -> ScenarioSpec:
    """解析并校验场景 JSON 对象; 不读取文件/数据库."""
    if not isinstance(data, dict):
        raise _invalid("场景文件顶层必须是对象")
    unknown = sorted(set(data) - _SCENARIO_FIELDS)
    if unknown:
        raise ScenarioError(
            "SCENARIO_UNKNOWN_FIELD", f"场景文件含未知字段: {unknown}")

    schema_version = data.get("schema_version")
    if not isinstance(schema_version, str):
        raise _invalid("schema_version 必须是字符串")
    if schema_version != spec.SCENARIO_SPEC_VERSION:
        raise ScenarioError(
            "SCENARIO_VERSION_UNSUPPORTED",
            f"场景版本 {schema_version!r} 不受支持; 当前 "
            f"{spec.SCENARIO_SPEC_VERSION!r}")

    scenario_id = _require_text(data, "scenario_id")
    if not _ID_PATTERN.match(scenario_id):
        raise _invalid(f"scenario_id 不合法: {scenario_id!r}")
    artifact_id = _require_text(data, "artifact_id")
    scene_profile = _require_text(data, "scene_profile")
    if scene_profile not in SCENE_PROFILES:
        raise _invalid(
            f"scene_profile 未知: {scene_profile!r}; "
            f"允许 {list(SCENE_PROFILES)}")

    order = _require_object(data.get("order"), "order")
    unknown_order = sorted(set(order) - _ORDER_FIELDS)
    if unknown_order:
        raise ScenarioError(
            "SCENARIO_UNKNOWN_FIELD",
            f"order 含未知字段: {unknown_order}")
    order_id = _require_text(order, "order_id")
    version = order.get("version")
    if isinstance(version, bool) or not isinstance(version, int) \
            or version <= 0:
        raise _invalid("order.version 必须是正整数")

    devices = _require_object(data.get("devices", {}), "devices")
    unknown_devices = sorted(set(devices) - _DEVICE_FIELDS)
    if unknown_devices:
        raise ScenarioError(
            "SCENARIO_UNKNOWN_FIELD",
            f"devices 含未知字段: {unknown_devices}")

    transport_fleet = data.get("transport_fleet", "single")
    if transport_fleet not in FLEET_MODES:
        raise _invalid(
            f"transport_fleet 未知: {transport_fleet!r}; "
            f"允许 {list(FLEET_MODES)}")
    path_reuse = data.get("path_reuse", "CACHE_THEN_PLAN")
    if path_reuse not in _PATH_REUSE_CHOICES:
        raise _invalid(
            f"path_reuse 未知: {path_reuse!r}; "
            f"允许 {list(_PATH_REUSE_CHOICES)}")

    return ScenarioSpec(
        scenario_id=scenario_id,
        artifact_id=artifact_id,
        scene_profile=scene_profile,
        order_id=order_id,
        order_version=int(version),
        transport_fleet=str(transport_fleet),
        max_sim_time=_require_number(
            data, "max_sim_time", default=1200.0),
        path_reuse=str(path_reuse),
        record_video=_require_bool(data, "record_video", default=False),
        added_device_ids=_require_ids(
            devices, "add", path="devices.add"),
        removed_device_ids=_require_ids(
            devices, "remove", path="devices.remove"),
        schema_version=schema_version,
        source=str(source or ""),
    )


def load_scenario_file(path: str) -> ScenarioSpec:
    """读取并解析场景 JSON; 路径 `-` 从 stdin 读取."""
    text = str(path or "")
    if not text:
        raise _invalid("场景文件路径为空")
    if text == "-":
        raw = sys.stdin.read()
        source = "<stdin>"
        file_stem = ""
    else:
        file_path = Path(text)
        try:
            raw = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise _invalid(f"无法读取场景文件 {text!r}: {exc}") from exc
        source = str(file_path)
        file_stem = file_path.stem
    try:
        data = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise _invalid(f"场景 JSON 无法解析: {exc}") from exc
    spec_data = parse_scenario(data, source=source)
    if file_stem and file_stem != spec_data.scenario_id:
        raise _invalid(
            f"scenario_id {spec_data.scenario_id!r} 与文件名 "
            f"{file_stem!r} 不一致")
    return spec_data


def _artifact(store: ArtifactStore, spec_data: ScenarioSpec):
    try:
        return store.find(spec_data.artifact_id)
    except ArtifactNotFoundError as exc:
        raise ScenarioError(
            "SCENARIO_ARTIFACT_NOT_FOUND",
            f"工件 {spec_data.artifact_id!r} 不存在: {exc}") from exc
    except ArtifactError as exc:
        raise ScenarioError(
            "SCENARIO_ARTIFACT_MISMATCH",
            f"工件 {spec_data.artifact_id!r} 无法解析: {exc}") from exc


def _capabilities(artifact, catalog, spec_data: ScenarioSpec
                  ) -> SceneCapabilities:
    try:
        capabilities = capabilities_from_manifest(
            artifact.manifest, catalog, artifact_id=artifact.artifact_id)
    except SceneProfileError as exc:
        raise ScenarioError(
            "SCENARIO_ARTIFACT_MISMATCH",
            f"工件 {artifact.artifact_id!r} profile 非法: {exc}") from exc
    if capabilities.scene_profile != spec_data.scene_profile:
        raise ScenarioError(
            "SCENARIO_ARTIFACT_MISMATCH",
            f"场景文件 profile {spec_data.scene_profile!r} 与工件 "
            f"{capabilities.scene_profile!r} 不一致")
    return capabilities


def _order(repository: OrderRepository, spec_data: ScenarioSpec,
           catalog) -> tuple[OrderSpec, dict]:
    try:
        meta = repository.get_version(
            spec_data.order_id, spec_data.order_version)
        order = repository.get_spec(
            spec_data.order_id, spec_data.order_version)
    except (OrderNotFoundError, OrderVersionNotFoundError) as exc:
        raise ScenarioError(
            "SCENARIO_ORDER_NOT_FOUND",
            f"订单 {spec_data.order_id}@{spec_data.order_version} 不存在: "
            f"{exc}") from exc
    stored_catalog = str(meta.get("catalog_version") or "")
    if stored_catalog and stored_catalog != catalog.version:
        raise ScenarioError(
            "SCENARIO_PREFLIGHT_FAILED",
            f"订单 {spec_data.order_id}@{spec_data.order_version} 使用目录 "
            f"{stored_catalog!r}, 当前目录 {catalog.version!r}")
    return order, meta


def validate_scenario(
        spec_data: ScenarioSpec, *,
        catalog,
        artifact_store: ArtifactStore,
        order_repository: OrderRepository,
) -> ScenarioValidation:
    """只读解析工件/profile/订单并生成本次投影目录.

    失败抛 `ScenarioError`（稳定 code）；成功返回可序列化报告和投影目录。
    """
    artifact = _artifact(artifact_store, spec_data)
    capabilities = _capabilities(artifact, catalog, spec_data)
    baseline = tuple(row.device_id for row in capabilities.devices)
    if not baseline:
        raise ScenarioError(
            "SCENARIO_PREFLIGHT_FAILED",
            f"profile {spec_data.scene_profile!r} 没有可用设备实例")
    aliases = {str(row.get("alias") or "")
               for row in artifact.manifest.get("objects") or []
               if isinstance(row, dict)}
    projection = project_catalog(
        catalog,
        baseline_device_ids=baseline,
        added_device_ids=spec_data.added_device_ids,
        removed_device_ids=spec_data.removed_device_ids,
        manifest_aliases=aliases,
        template_ids=(row.id for row in capabilities.templates),
    )
    order, meta = _order(order_repository, spec_data, catalog)
    issues = order_profile_diagnostics(order, capabilities)
    if issues:
        raise ScenarioError(
            "SCENARIO_PREFLIGHT_FAILED",
            "订单与场景 profile 不兼容: "
            + "; ".join(f"{row.code}: {row.message}" for row in issues))
    try:
        OrderDagCompiler(projection.catalog).compile(
            order, run_id="scenario_validate")
    except Exception as exc:
        raise ScenarioError(
            "SCENARIO_PREFLIGHT_FAILED",
            f"订单无法在投影目录中编译: {type(exc).__name__}: {exc}"
        ) from exc
    inactive_ids = tuple(
        device.id for device in catalog.devices
        if device.id not in projection.active_device_ids)
    preflight = validate_scenario_catalog(
        projection.catalog,
        removed_device_ids=inactive_ids)
    if not preflight["ok"]:
        errors = list(preflight.get("errors") or ())
        code = ("SCENARIO_DEVICE_REMOVAL_INVALID"
                if any("候选设备" in str(row) for row in errors)
                else "SCENARIO_PREFLIGHT_FAILED")
        raise ScenarioError(
            code, "场景预检失败: " + "; ".join(errors[:5]), errors=errors)
    if spec_data.transport_fleet == "dual":
        if "cart_2" not in projection.active_device_ids:
            raise ScenarioError(
                "SCENARIO_DEVICE_REMOVAL_INVALID",
                "dual 车队需要 cart_2 处于活动设备目录")
        missing = sorted({"Cart2", "Cart2_Tray"} - aliases)
        if missing:
            raise ScenarioError(
                "SCENARIO_DEVICE_UNBOUND",
                f"dual 车队缺少工件 alias: {missing}")
    report = {
        "scenario_id": spec_data.scenario_id,
        "artifact_id": artifact.artifact_id,
        "scene_profile": capabilities.scene_profile,
        "order": {
            "order_id": spec_data.order_id,
            "version": int(spec_data.order_version),
            "catalog_version": str(meta.get("catalog_version") or ""),
        },
        "projection": dict(projection.report),
        "preflight": preflight,
    }
    return ScenarioValidation(
        spec=spec_data,
        artifact_id=artifact.artifact_id,
        scene_profile=capabilities.scene_profile,
        capabilities=capabilities,
        projection=projection,
        order=order,
        report=report)
