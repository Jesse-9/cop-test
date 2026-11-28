"""控制器模块导航测试: 双站实现并入 unit_controller, 旧路径/旧类名兼容."""

from __future__ import annotations


def test_station_controller_and_tray_check_share_one_implementation():
    from flexible_factory.simulation import unit_controller as current
    from flexible_factory.simulation import unit_controller_dual as legacy

    assert legacy.StationUnitController is current.StationUnitController
    assert legacy.Stage3UnitController is current.StationUnitController
    assert legacy.TrayCheck is current.TrayCheck


def test_flow_controller_still_inherits_station_controller():
    from flexible_factory.simulation.unit_controller import (
        FlowUnitController, StationUnitController)

    assert issubclass(FlowUnitController, StationUnitController)
    assert StationUnitController.__module__ == FlowUnitController.__module__


def test_legacy_controller_class_names_are_aliases_not_copies():
    from flexible_factory.simulation.unit_controller import (
        FlowUnitController, FlowUnitControllerError, StationUnitController,
        Stage3UnitController, Stage4UnitController,
        Stage4UnitControllerError)

    assert Stage3UnitController is StationUnitController
    assert Stage4UnitController is FlowUnitController
    assert Stage4UnitControllerError is FlowUnitControllerError