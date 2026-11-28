"""unit_controller_dual.py — 旧导入路径兼容层.

:class:`StationUnitController` 与 ``TrayCheck`` 的实现已并入
:mod:`flexible_factory.simulation.unit_controller`, 与 UFLOW 层控制器位于
同一导航模块. 本文件只 re-export, 不复制实现; 同时保留
``Stage3UnitController`` 兼容别名, 供迁移期调用方使用.

删除条件: 全仓库及外部脚本不再导入 ``unit_controller_dual`` 时, 删除本
文件并把调用方改为从 ``unit_controller`` 导入. 工件契约 ID 仍由
``spec.CONTROLLER_ID`` 单独冻结, 不随类名变化.
"""

from __future__ import annotations

from .unit_controller import (Stage3UnitController, StationUnitController,
                              TrayCheck)

__all__ = ["Stage3UnitController", "StationUnitController", "TrayCheck"]