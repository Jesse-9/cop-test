"""阶段 5 WP3 focused 仿真: 未启动 transport_DE 从 cart_2 改派 agv_1.

    FLEXIBLE_FACTORY_SIM=1 python -m pytest -q \
        tests/test_v1_stage5_reassignment_sim.py -s

未启用时 skip, 报告中记"未执行". 本用例只验证一个 AGV 工序及其物料提交流程:
- dual 固定分工先选 cart_2;
- 注入 cart_2 FAULTED 后撤销未启动选择并重选 agv_1;
- 物理上把 cart_2 停到停车位, 由 agv_1 完成 A→D 空载调机和 D→E 载货路线,
  运输工序提交 DONE, 不冻结/中止.

这不是完整 full_flow 验收: 支架 D 工序和 E 臂未执行, 载荷由测试直接放在
agv_1 托盘; 不使用瞬移修改账本或放宽安全阈值.
"""
from __future__ import annotations

from flexible_factory.application.coordinator import RunCoordinator
from flexible_factory.domain.materials import ItemType
from flexible_factory.domain.operation_runtime import TaskStatus
from flexible_factory.simulation import config as cfg
from flexible_factory.simulation.transport_fleet import park_cart2
from stage2_harness import drive, open_context, require_sim, write_evidence


def test_transport_de_reassigned_before_start_runs_on_agv1(tmp_path):
    require_sim()
    log_path = str(tmp_path / "stage5_reassignment_harness.log")
    with open_context(log_path=log_path) as ctx:
        coordinator = RunCoordinator(
            ctx.sim, ctx.scene, ctx.comp, scenario="full_flow",
            fleet_mode="dual", logger=ctx.logger)
        coordinator._batch = {}
        coordinator.start(coordinator._sim_time())
        assert park_cart2(ctx.sim)

        now = coordinator._sim_time()
        coordinator.op_runtime.instantiate_entry(
            "s2d", 1, item_type="RAW_D", sim_time=now)
        ctx.inject_tray_material(
            coordinator, uid=1, item_type=ItemType.RAW_D)
        coordinator.flow.process(1, "D", now)
        coordinator.flow.occupy(1, "agv", now)
        d = coordinator.op_runtime.instance("run0001:1:bracket_process")
        coordinator.op_runtime.mark_started(d.instance_id, now)
        coordinator.op_runtime.commit_success(
            d.instance_id, output_uids=[1], sim_time=now)
        transport = coordinator.op_runtime.instance(
            "run0001:1:transport_DE")

        # 首次选择仍按 dual 固定分工.
        coordinator._dispatch_ready(now)
        assert transport.selected_device_id == "cart_2"
        assert coordinator.queue.get("transport_de_uid1") is not None

        coordinator.set_device_state(
            "cart_2", "FAULTED", source="fault_injection",
            reason="focused: cart_2 unavailable before transport_DE",
            sim_time=now, evidence={"case": "stage5_focus"})
        coordinator._dispatch_ready(now)

        assert transport.selected_device_id == "agv_1"
        assert transport.attempts == 0
        assert transport.state is TaskStatus.PENDING
        assert len(coordinator.schedule_reassignments) == 1
        record = coordinator.schedule_reassignments[0]
        assert record["old_device_id"] == "cart_2"
        assert record["new_device_id"] == "agv_1"
        assert record["reason"] == "DEVICE_STATE_FAULTED"
        assert record["revoke_result"] == "REVOKED"
        assert record["attempts"] == 0
        assert coordinator.queue.get("transport_de_uid1") is not None
        assert len(coordinator.queue.all()) == 1

        result = drive(
            coordinator,
            should_stop=lambda: (transport.state is TaskStatus.DONE
                                 or coordinator.frozen
                                 or coordinator.aborted),
            max_steps=40000, max_wall_s=900.0)
        acceptance = coordinator.acceptance()
        routes = coordinator.agv_history
        payload = {
            "source_report":
                "tests/test_v1_stage5_reassignment_sim.py",
            "note": ("WP3 focused 仿真: 撤销未启动 cart_2 选择并改派 agv_1; "
                     "D 工序/E 臂未执行, 载荷由测试放在 agv_1 托盘"),
            "drive": result,
            "reassignments": coordinator.schedule_reassignments,
            "reassign_refusals": coordinator.schedule_reassign_refusals,
            "transport": transport.as_dict(),
            "routes": routes,
            "acceptance": {
                "reassignments": acceptance["reassignments"],
                "frozen": acceptance["frozen"],
                "aborted": acceptance["aborted"],
                "stop_reason": acceptance["stop_reason"],
            },
        }
        path = write_evidence(
            "reassignment_focus", payload, prefix="v1_stage5_")
        print(f"[stage5] focused 证据: {path}")

        assert result["sim_time"] >= 0.0
        assert transport.state is TaskStatus.DONE, transport.as_dict()
        assert transport.committed
        assert transport.selected_device_id == "agv_1"
        assert transport.attempts == 1
        assert not coordinator.frozen and not coordinator.aborted
        assert acceptance["reassignments"] == 1
        loaded = [row for row in routes
                  if (row.get("spec") or {}).get("loaded")]
        assert loaded and all(row.get("vehicle_id") == "agv_1"
                              for row in loaded)
        assert all(
            row.get("metrics", {}).get("stop_error") is not None
            and row["metrics"]["stop_error"] <= cfg.AGV_ROUTE_ARRIVE_TOL
            for row in loaded)