"""contract.py — v1 场景契约: extra.v1 内容与只读校验.

`extra.v1` 记录稳定规格, 不记录运行时句柄:
  - 产品/契约/控制器/协调器/运行入口版本;
  - v1 配置摘要与布局摘要;
  - 布局、五岛拓扑、四条物流线、A→C 固定交接、E 配对规则;
  - 物料类型/谱系/区域容量/背压;
  - 资源表、AGV 路线图、任务流、优先级与验收场景;
  - 来源工件 provenance (只追溯, 运行期不比较 stage2/3 当前摘要).

只读校验不创建影子臂/集合、不修改场景; 任一稳定字段不匹配、发现
`Shadow_*` 残留都判失败.
"""

from __future__ import annotations

from .. import spec
from ..modules import H_MODULE_IDS, module_metadata
from ..domain import rules as domain
from ..domain.default_process import (DEFAULT_RECIPE_ID,
                                      PROCESS_MODEL_VERSION,
                                      default_catalog)
from ..util import check as _check
from ..util import checks_ok, jsonable, jsonable as _jsonable
from ..util import pick_upper, stable_digest
from ..domain import assembly_mvp as mvp
from . import assembly_mvp_scene as mvp_scene
from . import config as cfg
from . import config_base as base
from . import config_dual as s3cfg
from . import config_motion as s2cfg
from .layout import (FlowLayout, default_layout, layout_from_dict,
                     validate_layout)

# 规范名称别名与 legacy stage 别名值完全相同. 规范名只用于代码可读性,
# 不改变已冻结的 config_digest, 因此从摘要中排除; 旧 STAGE*_ 名称仍保留
# 在摘要中, 保证旧工件的 config_digest 继续可校验.
_MODULE_NAMING_EXCLUDE = frozenset({
    # config.py
    "FLOW_CONTRACT_VERSION", "FLOW_CONTROLLER_ID", "RUN_COORDINATOR_ID",
    "FLOW_RUNNER_ID", "FLOW_EXECUTION_PROFILE",
    "FLOW_SCENE_BUILDER_VERSION", "FLOW_TASK_FLOW_VERSION",
    "FLOW_RESOURCE_POLICY_VERSION", "FLOW_AGV_ROUTE_VERSION",
    "FLOW_MATERIAL_MODEL_VERSION", "FLOW_METRICS_VERSION",
    "FLOW_LAYOUT_NAME", "FLOW_SCENARIOS", "FLOW_FAULT_CHOICES",
    # config_motion.py
    "MOTION_CONTRACT_VERSION", "MOTION_CONTROLLER_ID", "MOTION_RUNNER_ID",
    "MOTION_PHASE", "MOTION_FAULT_CHOICES",
    # config_dual.py
    "STATION_CONTRACT_VERSION", "STATION_CONTROLLER_ID",
    "STATION_COORDINATOR_ID", "STATION_RUNNER_ID", "STATION_PHASE",
    "STATION_SCENE_BUILDER_VERSION", "STATION_TASK_FLOW_VERSION",
    "STATION_RESOURCE_POLICY_VERSION", "STATION_AGV_ROUTE_VERSION",
    "STATION_LAYOUT_NAME", "STATION_SCENARIOS", "STATION_FAULT_CHOICES",
})
_CONFIG_EXCLUDE = frozenset({"MODEL_BASE", "DEFAULT_LOG_FILE"}) | \
    _MODULE_NAMING_EXCLUDE


def config_summary() -> dict:
    """v1 全部稳定配置的分模块快照."""
    return {
        "base": pick_upper(base, exclude=_CONFIG_EXCLUDE),
        "motion": pick_upper(s2cfg, exclude=_CONFIG_EXCLUDE),
        "dual": pick_upper(s3cfg, exclude=_CONFIG_EXCLUDE),
        "v1": pick_upper(cfg, exclude=_CONFIG_EXCLUDE),
    }


def config_digest() -> str:
    return stable_digest(config_summary())


def layout_digest(layout: FlowLayout | None = None) -> str:
    layout = default_layout() if layout is None else layout
    return stable_digest(layout.digest_payload())


def build_contract_extra(*, sim=None, scene=None, provenance=None,
                         notes: str = "", profile: str = "") -> dict:
    """生成可写入 manifest ``extra.v1`` 的稳定契约."""
    from .agv import route_map

    provenance = dict(provenance or {})
    profile = str(profile or "")
    if not profile:
        profile = (mvp_scene.profile_of(sim, scene)
                   if sim is not None else mvp.SCENE_PROFILE_FULL_FLOW)
    if profile not in (mvp.SCENE_PROFILE_FULL_FLOW, mvp.PROFILE):
        raise ValueError(f"未知场景 profile: {profile!r}")
    layout = (scene.flow_layout if scene is not None
              and getattr(scene, "flow_layout", None) is not None
              else default_layout())
    units = {
        unit.unit_id: {
            "index": unit.index,
            "arm_base": list(unit.arm_base),
            "island_pos": list(unit.island_pos),
            "station_pos": list(unit.station_pos),
            "dock": (None if unit.dock is None else list(unit.dock)),
            "has_station": unit.has_station,
            "has_dock": unit.has_dock,
            "aliases": unit.aliases,
            "dock_sensor_alias": unit.dock_sensor_alias,
            "targets": {name: list(pose)
                        for name, pose in unit.targets(layout.lines).items()},
        }
        for unit in layout.units
    }
    topology = {
        "islands": list(cfg.UNIT_IDS),
        "sources": ["S1", "S2"],
        "edges": [
            {"id": "S1_to_A", "from": "S1", "to": "A", "medium": "conveyor",
             "line": "line_s1a"},
            {"id": "S1_to_B", "from": "S1", "to": "B", "medium": "conveyor",
             "line": "line_s1b"},
            {"id": "B_to_A", "from": "B", "to": "A", "medium": "agv",
             "priority": 0, "preemption": False},
            {"id": "A_to_C", "from": "A", "to": "C", "medium": "handoff",
             "handoff": cfg.HANDOFF_AC["id"]},
            {"id": "C_to_E", "from": "C", "to": "E", "medium": "conveyor",
             "line": "line_ce"},
            {"id": "S2_to_D", "from": "S2", "to": "D", "medium": "conveyor",
             "line": "line_s2d"},
            {"id": "D_to_E", "from": "D", "to": "E", "medium": "agv",
             "priority": 1,
             "starvation_upgrade_s": domain.D_E_STARVATION_UPGRADE_S},
        ],
    }
    lines = {line_id: line.as_dict()
             for line_id, line in layout.lines.items()}
    material_types = list(domain.ITEM_TYPES)
    if profile == mvp.PROFILE:
        material_types.extend(mvp.ITEM_TYPES)
    material_model = {
        "version": spec.MATERIAL_MODEL_VERSION,
        "types": material_types,
        "extension_types": (list(mvp.ITEM_TYPES)
                            if profile == mvp.PROFILE else []),
        "process_transitions": {
            f"{island}:{source}": target
            for (island, source), target in domain.PROCESS_TRANSITIONS.items()},
        "join": {
            "inputs": list(domain.JOIN_INPUTS),
            "output": domain.JOIN_OUTPUT,
            "buffers": dict(domain.JOIN_BUFFER_OF),
            "atomic_consume": True,
            "duplicate_policy": domain.JOIN_DUPLICATE_POLICY,
            "missing_input": "wait_no_final",
            "geometric_assembly": False,
        },
        "zone_capacity": dict(domain.ZONE_CAPACITY),
        "source_items": {key: {
            "line": item["line"], "item_type": item["item_type"],
            "position": list(item["position"])}
            for key, item in cfg.SOURCE_ITEMS.items()},
        "backpressure": {
            "reasons": dict(cfg.BACKPRESSURE_REASONS),
            "max_wait_s": cfg.BACKPRESSURE_MAX_WAIT_S,
            "no_silent_drop": True,
            "no_auto_retry": True,
        },
        "finite_batch": {name: dict(batch)
                         for name, batch in cfg.SCENARIO_BATCH.items()},
    }
    resources = {
        "policy_version": spec.RESOURCE_POLICY_VERSION,
        "order": list(domain.RESOURCE_ORDER),
        "roles": {name: domain.RESOURCE_ROLES.get(name, "")
                  for name in domain.RESOURCE_ORDER},
        "all_or_nothing": True,
        "agv_route_requires_all_docks": cfg.AGV_ROUTE_REQUIRES_ALL_DOCKS,
        "adjacency_zones": {name: list(pair)
                            for name, pair in
                            cfg.ARM_ADJACENCY_ZONES.items()},
        "rules": [
            "任务一次性申请完整资源集; 任一忙则不持有部分资源",
            "AGV 航线持有实际经过的直道资源与全部 dock; "
            "任一臂 dock 装卸时车辆不通过",
            "臂间互锁区按基座间距导出; 相邻臂不同时运动",
            "失败/停止释放普通调度锁; 安全锁存不由资源释放清除",
        ],
    }
    route = route_map(layout)
    task_flow = {
        "version": spec.TASK_FLOW_VERSION,
        "flow": list(domain.TASK_FLOW),
        "kinds": list(domain.TASK_KINDS),
        "priority": dict(domain.TASK_PRIORITY),
        "process_model_version": PROCESS_MODEL_VERSION,
        "recipe_id": DEFAULT_RECIPE_ID,
        "process_routes": default_catalog().route_lines(),
        "starvation_upgrade_s": domain.D_E_STARVATION_UPGRADE_S,
        "preemption": False,
        "duplicate_policy": domain.DUPLICATE_REQUEST_POLICY,
        "max_attempts": domain.TASK_MAX_ATTEMPTS,
        "queue_capacity": domain.QUEUE_CAPACITY,
        "task_timeout": domain.TASK_TIMEOUT,
        "failed_to_done": False,
    }
    collision = {
        "inter_arm_policy": "all_other_units_in_workcell",
        "conveyor_policy": "line_pads_filtered_by_arm_envelope",
        "safety_latch": "independent_per_unit",
        "no_ompl": True,
        "note": "每台臂仍由 v1 ConfigurationChecker 逐段检查; "
                "其余 4 台真实臂以及本岛线与包络附近物流线的 pad "
                "已加入本臂工作区集合",
    }
    acceptance = {
        "scenarios": list(cfg.FLOW_SCENARIOS),
        "full_flow": {
            "final_count": 1,
            "unpaired_semi_ce": 1,
            "both_agv_routes": True,
            "priority_decision_logged": True,
        },
        "no_pair": {"final_count": 1},
        "agv_priority": {"priority_decision_ok": True,
                         "no_preemption": True},
        "agv_blocked": {"enter_blocked": True, "resume_after_clear": True,
                        "never_done_while_blocked": True},
        "conveyor_fault": {"affected_task_blocked": True,
                           "no_final": True, "site_preserved": True},
        "exit_criteria": [
            "两类输入到 E 的物流与配对",
            "B→A 与 D→E 实际轮速路线",
            "E 缺件不生成 FINAL, 配对仅生成一个且保留父 UID",
            "有限批次结束并给出完成数/等待/堵塞/异常摘要",
            "一次代表性故障停住受影响支路并保留现场",
        ],
    }
    return {
        "contract_version": spec.SCENE_CONTRACT_VERSION,
        "product_version": spec.PRODUCT_VERSION,
        "module": module_metadata("h-scenarios", include_legacy=True),
        "module_ids": list(H_MODULE_IDS),
        "scene_profile": profile,
        "assembly_mvp": (mvp_scene.contract_payload()
                         if profile == mvp.PROFILE else None),
        "controller": {
            "id": spec.CONTROLLER_ID,
            "module_id": "h-simulation",
            "coordinator": spec.COORDINATOR_ID,
            "coordinator_module_id": "h-application",
            "runner": spec.RUNNER_ID,
            "runner_module_id": "h-application",
            # 旧字段 ``phase`` 保留读取兼容; 新记录写规范 profile 名.
            "phase": cfg.FLOW_EXECUTION_PROFILE,
            "execution_profile": cfg.FLOW_EXECUTION_PROFILE,
        },
        "config": {
            "digest": config_digest(),
            "summary": config_summary(),
        },
        "layout": {
            "digest": layout_digest(layout),
            "spec": layout.as_dict(),
            "units": units,
            "lines": lines,
            "height_datum": dict(layout.height_datum),
            "agv_network": {
                "nodes": {key: list(value)
                          for key, value in layout.agv_nodes.items()},
                "edges": [edge.as_dict(layout.agv_nodes)
                          for edge in layout.agv_edges],
                "lanes": list(cfg.AGV_LANES),
                "turn_nodes": list(layout.agv_turn_nodes),
            },
        },
        "topology": topology,
        "material_model": material_model,
        "resources": resources,
        "agv_route": route,
        "task_flow": task_flow,
        "collision": collision,
        "acceptance": acceptance,
        "provenance": provenance,
        "inheritance": provenance,
        "notes": notes,
    }


def validate_contract(sim, artifact, scene=None, *, context=None) -> dict:
    """校验 manifest ``extra.v1`` 与当前场景.

    ``context`` 可由调用方在同一次启动校验内复用, 避免重复 alias 枚举和
    ``scene.verify()``; 未传入时本函数自行建立一次.
    """
    manifest = artifact.manifest
    extra = (manifest.get("extra") or {}).get("v1")
    checks: list[dict] = []
    differences: list[dict] = []

    _check(checks, "v1_extra_present", isinstance(extra, dict),
           f"type={type(extra).__name__}")
    if not isinstance(extra, dict):
        return {"ok": False, "checks": checks, "differences": differences}

    if context is None:
        from .scene_base import build_validation_context
        context = build_validation_context(sim, scene)

    _check(checks, "v1_source_phase",
           manifest.get("source_phase") == "v1",
           f"source_phase={manifest.get('source_phase')!r}")
    _check(checks, "v1_contract_version",
           extra.get("contract_version") == spec.SCENE_CONTRACT_VERSION,
           f"saved={extra.get('contract_version')!r} "
           f"current={spec.SCENE_CONTRACT_VERSION!r}")
    controller = extra.get("controller") or {}
    for key, expected in (("id", spec.CONTROLLER_ID),
                          ("coordinator", spec.COORDINATOR_ID),
                          ("runner", spec.RUNNER_ID)):
        _check(checks, f"v1_{key}", controller.get(key) == expected,
               f"saved={controller.get(key)!r} current={expected!r}")
    # 模块命名元数据是增量字段: 旧工件没有这些键时跳过, 新工件必须一致.
    module = extra.get("module") or {}
    if module:
        _check(checks, "v1_module_id", module.get("module_id") == "h-scenarios",
               f"saved={module.get('module_id')!r} expected='h-scenarios'")
        _check(checks, "v1_module_naming_version",
               module.get("naming_version") == spec.MODULE_NAMING_VERSION,
               f"saved={module.get('naming_version')!r} "
               f"current={spec.MODULE_NAMING_VERSION!r}")
    for key, expected in (("module_id", "h-simulation"),
                          ("coordinator_module_id", "h-application"),
                          ("runner_module_id", "h-application")):
        if key in controller:
            _check(checks, f"v1_controller_{key}",
                   controller.get(key) == expected,
                   f"saved={controller.get(key)!r} expected={expected!r}")
    if "execution_profile" in controller:
        _check(checks, "v1_controller_execution_profile",
               controller.get("execution_profile")
               == cfg.FLOW_EXECUTION_PROFILE,
               f"saved={controller.get('execution_profile')!r} "
               f"current={cfg.FLOW_EXECUTION_PROFILE!r}")

    saved_digest = (extra.get("config") or {}).get("digest")
    current_digest = config_digest()
    _check(checks, "v1_config_digest", saved_digest == current_digest,
           f"saved={saved_digest} current={current_digest}")
    if saved_digest != current_digest:
        differences.append({"kind": "v1_config", "saved": saved_digest,
                            "current": current_digest})

    layout_saved = (extra.get("layout") or {}).get("digest")
    layout_current = layout_digest()
    _check(checks, "v1_layout_digest", layout_saved == layout_current,
           f"saved={layout_saved} current={layout_current}")
    if layout_saved != layout_current:
        differences.append({"kind": "v1_layout", "saved": layout_saved,
                            "current": layout_current})

    provenance = extra.get("provenance") or {}
    _check(checks, "v1_provenance_present",
           bool(provenance.get("source_artifact_id")),
           f"source={provenance.get('source_artifact_id')}")

    resources = extra.get("resources") or {}
    _check(checks, "v1_resource_order",
           tuple(resources.get("order") or ()) == tuple(domain.RESOURCE_ORDER),
           f"saved={resources.get('order')}")
    topology = extra.get("topology") or {}
    _check(checks, "v1_topology_islands",
           list(topology.get("islands") or ()) == list(cfg.UNIT_IDS),
           f"saved={topology.get('islands')}")
    edge_ids = {edge.get("id") for edge in topology.get("edges") or ()}
    expected_edges = {"S1_to_A", "S1_to_B", "B_to_A", "A_to_C",
                      "C_to_E", "S2_to_D", "D_to_E"}
    _check(checks, "v1_topology_edges", edge_ids == expected_edges,
           f"saved={sorted(edge_ids)}")
    route = extra.get("agv_route") or {}
    expected_docks = {
        unit_id: [round(float(v), 6) for v in pos]
        for unit_id, pos in default_layout().dock_positions.items()}
    saved_docks = {str(key): [round(float(v), 6) for v in value]
                   for key, value in (route.get("docks") or {}).items()}
    _check(checks, "v1_route_docks", saved_docks == expected_docks,
           f"saved={saved_docks}")
    _check(checks, "v1_route_lanes",
           list(route.get("lanes") or ()) == list(cfg.AGV_LANES),
           f"saved={route.get('lanes')}")
    _check(checks, "v1_route_turn_nodes",
           list(route.get("turn_nodes") or ())
           == list(default_layout().agv_turn_nodes),
           f"saved={route.get('turn_nodes')}")
    layout_extra = extra.get("layout") or {}
    saved_datum = layout_extra.get("height_datum") or {}
    _check(checks, "v1_height_datum",
           abs(float(saved_datum.get("Z_base", -1.0)) - cfg.Z_BASE) <= 1e-9
           and abs(float(saved_datum.get("H_transfer", -1.0))
                   - cfg.H_TRANSFER) <= 1e-9,
           f"saved_Z_base={saved_datum.get('Z_base')} "
           f"saved_H_transfer={saved_datum.get('H_transfer')}")
    saved_network = layout_extra.get("agv_network") or {}
    _check(checks, "v1_agv_network_nodes",
           {key: [round(float(v), 6) for v in value]
            for key, value in (saved_network.get("nodes") or {}).items()}
           == {key: [round(float(v), 6) for v in value]
               for key, value in default_layout().agv_nodes.items()},
           f"saved={saved_network.get('nodes')}")
    material_model = extra.get("material_model") or {}
    profile = str(extra.get("scene_profile") or mvp.SCENE_PROFILE_FULL_FLOW)
    expected_types = list(domain.ITEM_TYPES)
    if profile == mvp.PROFILE:
        expected_types.extend(mvp.ITEM_TYPES)
    _check(checks, "v1_material_types",
           list(material_model.get("types") or ()) == expected_types,
           f"profile={profile!r} saved={material_model.get('types')}")
    detected_profile = (mvp_scene.profile_of(sim, scene) if sim is not None
                        else profile)
    _check(checks, "v1_scene_profile", profile == detected_profile,
           f"saved={profile!r} detected={detected_profile!r}")
    if profile == mvp.PROFILE:
        errors = mvp_scene.extension_contract_mismatches(
            extra.get("assembly_mvp"))
        _check(checks, "v1_assembly_mvp_contract", not errors,
               "; ".join(errors) if errors else "extension contract ok")
    join = material_model.get("join") or {}
    _check(checks, "v1_join_inputs",
           list(join.get("inputs") or ()) == list(domain.JOIN_INPUTS),
           f"saved={join.get('inputs')}")
    _check(checks, "v1_join_output",
           join.get("output") == domain.JOIN_OUTPUT,
           f"saved={join.get('output')}")
    flow = extra.get("task_flow") or {}
    _check(checks, "v1_task_kinds",
           set(flow.get("kinds") or ()) == set(domain.TASK_KINDS),
           f"saved={flow.get('kinds')}")
    saved_process_version = flow.get("process_model_version")
    if saved_process_version is not None:
        _check(checks, "v1_process_model_version",
               saved_process_version == PROCESS_MODEL_VERSION,
               f"saved={saved_process_version!r} "
               f"current={PROCESS_MODEL_VERSION!r}")

    index = context.alias_index
    for alias in cfg.REQUIRED_ALIASES:
        hits = index.get(alias, [])
        _check(checks, f"v1_alias_unique:{alias}", len(hits) == 1,
               f"{len(hits)} 个匹配")
    shadow = sorted({alias for alias, hits in index.items()
                     if alias.startswith(cfg.SESSION_RESOURCE_PREFIX)
                     for _ in hits})
    _check(checks, "v1_no_session_resources", not shadow,
           f"found={shadow}")

    if scene is not None:
        try:
            units = getattr(scene, "units", {})
            _check(checks, "v1_scene_units",
                   set(units) == set(cfg.UNIT_IDS), f"units={sorted(units)}")
            for unit_id in cfg.UNIT_IDS:
                unit = units.get(unit_id)
                if unit is None:
                    _check(checks, f"v1_unit:{unit_id}", False, "missing")
                    continue
                _check(checks, f"v1_unit:{unit_id}",
                       len(unit.robot_joints) == 6,
                       f"joints={len(unit.robot_joints)}")
                modes = []
                for joint in unit.robot_joints:
                    mode = sim.getJointMode(joint)
                    modes.append(int(mode[0] if isinstance(mode, (tuple, list))
                                     else mode))
                _check(checks, f"v1_joint_modes:{unit_id}",
                       all(mode == int(sim.jointmode_kinematic)
                           for mode in modes), f"modes={modes}")
                local = list(sim.getObjectPosition(unit.tcp,
                                                   unit.suction_root))
                _check(checks, f"v1_tcp_offset:{unit_id}",
                       all(abs(local[i] - base.TCP_LOCAL_POS[i])
                           <= base.SUCTION_MOUNT_POS_TOL for i in range(3)),
                       f"TCP local={[round(v, 5) for v in local]}")
                if unit.spec.has_dock:
                    pose = list(sim.getObjectPosition(
                        unit.dock_sensor, sim.handle_world))
                    expected = [unit.spec.dock[0], unit.spec.dock[1],
                                base.AGV_DOCK_SENSOR_Z]
                    _check(checks, f"v1_dock_sensor:{unit_id}",
                           all(abs(pose[i] - expected[i]) <= 0.002
                               for i in range(3)),
                           f"pos={[round(v, 4) for v in pose]}")
            report = context.scene_report
            if report is None and not context.scene_error:
                report = scene.verify()
            if context.scene_error:
                _check(checks, "v1_scene_observable", False,
                       context.scene_error)
            else:
                report = report or {}
                _check(checks, "v1_scene_contract", bool(report.get("ok")),
                       f"{sum(1 for c in report.get('checks', []) if c['ok'])}"
                       f"/{len(report.get('checks', []))} checks")
                for item in report.get("checks", []):
                    if not item.get("ok"):
                        differences.append({"kind": "contract",
                                            "name": item.get("name"),
                                            "detail": item.get("detail")})
        except Exception as exc:
            _check(checks, "v1_scene_observable", False,
                   f"{type(exc).__name__}: {exc}")

    ok = checks_ok(checks) and not differences
    return {
        "ok": ok,
        "contract_version": extra.get("contract_version"),
        "checks": checks,
        "differences": differences,
    }


def validate_layout_or_raise(layout: FlowLayout) -> dict:
    report = validate_layout(layout)
    if not report.get("ok"):
        raise ValueError(f"布局校验失败: {report.get('differences')}")
    return report
