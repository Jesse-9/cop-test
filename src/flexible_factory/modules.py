"""modules.py — v1 H 模块标识与命名元数据 (H 模块命名迁移 H1).

``H-<name>`` 是人类可读的模块 ID, 用于文档、manifest、运行快照和日志;
Python 导入名保持合法的 snake_case 包名. 本模块只含常量和纯函数, 不导入
CoppeliaSim、文件系统实现或 CLI.

约定:

  - ``module_id`` 统一为小写 ``h-<name>``;
  - ``module_name`` 是去掉前缀的短名, 与包名一致;
  - ``legacy_phase`` 记录该模块当前职责最近一次迁移来源的阶段标签, 只用于
    读取历史工件; 新代码和新字段不得把它当作模块边界;
  - ``naming_version`` 钉住映射与元数据字段契约 (``MODULE_NAMING_VERSION``).
    修改模块集合、短名或字段含义时必须递增该版本.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from .spec import MODULE_NAMING_VERSION

__all__ = [
    "H_MODULE_IDS",
    "H_MODULES",
    "MODULE_NAMING_VERSION",
    "ModuleIdentity",
    "legacy_phase_for",
    "module_catalog",
    "module_id_for",
    "module_identity",
    "module_metadata",
    "module_name_for",
    "normalize_module_id",
]


@dataclass(frozen=True)
class ModuleIdentity:
    """一个 H 模块的稳定标识; ``package`` 是合法 Python 导入名."""

    module_id: str
    module_name: str
    package: str
    legacy_phase: str = ""

    def as_dict(self, *, include_legacy: bool = False) -> dict:
        data = {
            "module_id": self.module_id,
            "module_name": self.module_name,
        }
        if include_legacy and self.legacy_phase:
            data["legacy_phase"] = self.legacy_phase
        data["naming_version"] = MODULE_NAMING_VERSION
        return data


# 顺序与依赖方向一致: 外层入口在前, 领域/数据/场景适配居中, 前端独立.
# legacy_phase 只记录职责迁移来源, 不代表运行时层级.
H_MODULES: tuple[ModuleIdentity, ...] = (
    ModuleIdentity("h-cli", "cli", "flexible_factory.cli", "stage4"),
    ModuleIdentity("h-api", "api", "flexible_factory.api", "stage4"),
    ModuleIdentity("h-application", "application",
                   "flexible_factory.application", "stage4"),
    ModuleIdentity("h-domain", "domain", "flexible_factory.domain", "stage3"),
    ModuleIdentity("h-simulation", "simulation",
                   "flexible_factory.simulation", "stage4"),
    ModuleIdentity("h-persistence", "persistence",
                   "flexible_factory.persistence", "stage4"),
    ModuleIdentity("h-artifacts", "artifacts",
                   "flexible_factory.artifacts", "stage4"),
    ModuleIdentity("h-scenarios", "scenarios", "scenarios", "stage4"),
    ModuleIdentity("h-frontend", "frontend", "frontend", ""),
)

H_MODULE_IDS: tuple[str, ...] = tuple(row.module_id for row in H_MODULES)

_BY_ID: Mapping[str, ModuleIdentity] = {
    row.module_id: row for row in H_MODULES}
_BY_NAME: Mapping[str, ModuleIdentity] = {
    row.module_name: row for row in H_MODULES}
_BY_PACKAGE: Mapping[str, ModuleIdentity] = {
    row.package: row for row in H_MODULES}
# 场景工件目录不是 Python 包, 但属于 H-scenarios 的稳定落点.
_PATH_ALIASES: Mapping[str, str] = {
    "docs/scene_artifacts": "h-scenarios",
    "scene_artifacts": "h-scenarios",
}


def normalize_module_id(value: object) -> str:
    """把 H ID、短名或包名规范化为 ``h-<name>``.

    接受 ``h-simulation``、``simulation``、``H-Simulation``、
    ``flexible_factory.simulation`` 和 ``src/flexible_factory/simulation``;
    空值和未知值抛出 ``ValueError``. 不把历史阶段标签反向映射为模块,
    因为 ``stage4`` 同时覆盖多个模块, 反向映射会产生歧义.
    """
    identity = module_identity(value)
    return identity.module_id


def module_id_for(value: object) -> str:
    """``normalize_module_id`` 的语义别名, 用于读取侧."""
    return normalize_module_id(value)


def module_name_for(value: object) -> str:
    """返回模块短名 (``h-simulation`` -> ``simulation``)."""
    return module_identity(value).module_name


def legacy_phase_for(value: object) -> str:
    """返回模块记录的迁移来源阶段; 无历史值返回空串."""
    return module_identity(value).legacy_phase


def module_identity(value: object) -> ModuleIdentity:
    """解析 H ID、短名或包名, 返回唯一的 :class:`ModuleIdentity`."""
    if isinstance(value, ModuleIdentity):
        key = value.module_id
    else:
        text = str(value or "").strip().replace("\\", "/")
        key = text.lower()
    if key in _BY_ID:
        return _BY_ID[key]
    if key in _BY_NAME:
        return _BY_NAME[key]
    if key in _BY_PACKAGE:
        return _BY_PACKAGE[key]
    # 允许传入路径或带 .py 后缀的模块路径.
    candidate = key
    if candidate.endswith(".py"):
        candidate = candidate[:-3]
    candidate = candidate.rstrip("/")
    if candidate.startswith("src/"):
        candidate = candidate[len("src/"):]
    if candidate in _BY_PACKAGE:
        return _BY_PACKAGE[candidate]
    if candidate in _PATH_ALIASES:
        return _BY_ID[_PATH_ALIASES[candidate]]
    if candidate.startswith(("flexible_factory.",
                            "flexible_factory/")):
        suffix = candidate[len("flexible_factory"):].lstrip("./")
        top = suffix.replace("/", ".").split(".", 1)[0]
        if top in _BY_NAME:
            return _BY_NAME[top]
    if candidate in _BY_NAME:
        return _BY_NAME[candidate]
    raise ValueError(
        f"未知 H 模块 {value!r}; 允许 {list(H_MODULE_IDS)} 或 "
        f"{list(_BY_NAME)}")


def module_metadata(value: object = "h-application", *,
                    include_legacy: bool = False) -> dict:
    """返回可直接写入 JSON 的模块元数据.

    ``include_legacy=True`` 时附带 ``legacy_phase``; 读取端必须接受缺省
    ``legacy_phase`` 的旧记录. ``naming_version`` 总是写入新记录.
    """
    return module_identity(value).as_dict(include_legacy=include_legacy)


def module_catalog() -> tuple[dict, ...]:
    """全部模块的只读元数据, 供诊断/健康检查输出."""
    return tuple(row.as_dict(include_legacy=True) for row in H_MODULES)