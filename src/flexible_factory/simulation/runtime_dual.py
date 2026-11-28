"""runtime_dual.py — 旧导入路径兼容层.

双站层 runtime builder、共享容器类型和双站构建错误已并入
:mod:`flexible_factory.simulation.runtime` / :mod:`runtime_common`. 本文件
只 re-export, 不复制实现.

``RuntimeBuildError`` 是旧名别名, 现在指向
:class:`flexible_factory.simulation.runtime.StationRuntimeBuildError`;
错误码为 ``STATION_RUNTIME``. 新代码使用 ``build_station_runtime`` 和
``StationRuntimeBuildError``.

删除条件: 全仓库及外部脚本不再导入 ``runtime_dual`` 时, 删除本文件并把
调用方改为从 ``runtime`` / ``runtime_common`` 导入. 工件契约 ID 仍由
``spec.CONTROLLER_ID`` 单独冻结.
"""

from __future__ import annotations

from .runtime import (StationRuntimeBuildError, build_stage3_runtime,
                      build_station_runtime)
from .runtime_common import (SessionArmRuntime, SessionRuntime,
                             Stage3ArmRuntime, Stage3Runtime, UnitSceneView)

# 旧异常名兼容: 实现与错误码由 StationRuntimeBuildError 提供.
RuntimeBuildError = StationRuntimeBuildError

__all__ = [
    "RuntimeBuildError",
    "SessionArmRuntime",
    "SessionRuntime",
    "Stage3ArmRuntime",
    "Stage3Runtime",
    "StationRuntimeBuildError",
    "UnitSceneView",
    "build_stage3_runtime",
    "build_station_runtime",
]