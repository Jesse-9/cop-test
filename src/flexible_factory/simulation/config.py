"""config.py — v1 UFLOW 层: 五岛车间新增参数.

本模块只保存**v1 UFLOW 层新增**参数. 基础层 (模型、TCP、物料物理、带速、
步长)、运动层物理/规划/联锁、双站层双工位布局与两站 AGV 参数仍来自
v1 基线配置 (config_base / config_motion / config_dual); v1
不得复制或改写这些值 (CLAUDE.md §9). UFLOW 层在其上增加:

  - 五岛 A–E 与两个来源 S1/S2 的相对布局 `L5_UFLOW`;
  - S1→B、S2→D、C→E 三条独立传送带与 A→C 固定交接;
  - 多类型物料、有限批次、区域容量与背压规则;
  - AGV 分段环状路网 (西/南/东三段直道 + 节点原地转向);
  - v1 资源表、故障注入与验收口径.

坐标约定: X = 主输送方向, Y = 横向, Z = 高度; 单位 m / rad / s / kg.
所有位置均为**世界坐标**; 传送带局部坐标只在 layout 派生时使用.

阶段 4.1 布局 (历史设计编号, 现为 v1 `L5_UFLOW`):
  - A/B 保持阶段三 `L2_MIRROR` 锚点 (基座/置物台/dock 不变);
  - 固定物流沿 +X 展开: S1 → A → (短交接) → C → Conveyor → E,
    S2 → D 在南侧独立供料;
  - C→E 与 S2→D 分别位于 y=+1.35 / y=-1.35 两条固定物流边;
  - AGV dock 不再共线: A/B 在 x=0.40, D/E 在 x=2.90, 由西/南/东三段
    直道组成的 U 形外围路网连接, 只在节点处停车转向.
"""

from __future__ import annotations

import math

from . import config_base as base
from . import config_motion as s2cfg
from . import config_dual as s3cfg
from ..spec import (AGV_ROUTE_VERSION, CONTROLLER_ID, COORDINATOR_ID,
                    MATERIAL_MODEL_VERSION, METRICS_VERSION,
                    RESOURCE_POLICY_VERSION, RUNNER_ID,
                    SCENE_BUILDER_VERSION, SCENE_CONTRACT_VERSION,
                    TASK_FLOW_VERSION)

# ═══════════════════════════════════════════════════════════════
# 契约、控制器与版本
# ═══════════════════════════════════════════════════════════════

# 规范名称: UFLOW 层 (H-simulation 的 flow profile) 的稳定契约与版本.
# 这些常量是 config_digest 的排除项 (见 simulation/contract.py), 因为
# 它们只是旧 STAGE4_* 名称的规范别名, 值完全相同; 旧名保留用于工件和
# 测试兼容. 新增规范常量时不得改变已冻结的 config_digest.
FLOW_CONTRACT_VERSION = SCENE_CONTRACT_VERSION
FLOW_CONTROLLER_ID = CONTROLLER_ID
RUN_COORDINATOR_ID = COORDINATOR_ID
FLOW_RUNNER_ID = RUNNER_ID
FLOW_EXECUTION_PROFILE = "v1"
FLOW_SCENE_BUILDER_VERSION = SCENE_BUILDER_VERSION
FLOW_TASK_FLOW_VERSION = TASK_FLOW_VERSION
FLOW_RESOURCE_POLICY_VERSION = RESOURCE_POLICY_VERSION
FLOW_AGV_ROUTE_VERSION = AGV_ROUTE_VERSION
FLOW_MATERIAL_MODEL_VERSION = MATERIAL_MODEL_VERSION
FLOW_METRICS_VERSION = METRICS_VERSION

# 旧阶段标签兼容别名; 新代码使用上面的规范名, 读取端继续接受旧值.
STAGE4_CONTRACT_VERSION = FLOW_CONTRACT_VERSION
STAGE4_CONTROLLER_ID = FLOW_CONTROLLER_ID
STAGE4_COORDINATOR_ID = RUN_COORDINATOR_ID
STAGE4_RUNNER_ID = FLOW_RUNNER_ID
STAGE4_PHASE = FLOW_EXECUTION_PROFILE
STAGE4_SCENE_BUILDER_VERSION = FLOW_SCENE_BUILDER_VERSION
STAGE4_TASK_FLOW_VERSION = FLOW_TASK_FLOW_VERSION
STAGE4_RESOURCE_POLICY_VERSION = FLOW_RESOURCE_POLICY_VERSION
STAGE4_AGV_ROUTE_VERSION = FLOW_AGV_ROUTE_VERSION
STAGE4_MATERIAL_MODEL_VERSION = FLOW_MATERIAL_MODEL_VERSION
STAGE4_METRICS_VERSION = FLOW_METRICS_VERSION

# 会话资源前缀: 与阶段二/三一致, 保存后的工件不得包含这些对象.
SESSION_RESOURCE_PREFIX = "Shadow_"

# 父阶段: 阶段四必须从已验收 stage3 工件只读派生.
PARENT_PHASE = "stage3"

# ═══════════════════════════════════════════════════════════════
# 高度 datum (06-17 §3)
# ═══════════════════════════════════════════════════════════════
# 三类高度必须显式区分, 不得把 island_top_z 当作所有目标的基准:
#   Z_BASE      UR5 模型根所在的安装基面 (本布局 A–E 统一 0.30 m);
#   Z_WORK      工位台面/岛面/承载面 (A/B/E 台面 0.30, C/D 由传送带承载);
#   Z_BELT      内置 conveyor 带面 (0.45 m, 阶段一实测);
#   H_TRANSFER  带载水平段 TCP 高度 (06-15, 0.65 m).
# 物料中心 = 承载面 + MATERIAL_HALF_HEIGHT; 吸盘接触面在物料顶面.

Z_BASE = base.ISLAND_TOP_Z                     # 0.30 m, A–E 统一安装基面
Z_WORK = {
    "A": base.STATION_TOP_Z,                    # 0.30 置物台/交接台
    "B": base.STATION_TOP_Z,                    # 0.30 置物台
    "C": base.CONVEYOR_SURFACE_Z,               # 0.45 C→E 带面
    "D": base.CONVEYOR_SURFACE_Z,               # 0.45 S2→D 带面
    "E": base.ISLAND_TOP_Z,                     # 0.30 E 岛缓冲/输出
}
Z_BELT = base.CONVEYOR_SURFACE_Z                # 0.45 m
H_TRANSFER = s2cfg.TRANSFER_HEIGHT              # 0.65 m
MATERIAL_CENTER_OFFSET = base.MATERIAL_HALF_HEIGHT

# 高度例外: 本布局没有保留局部高台; 全部工位基座为 0.30 m.
# 若后续因碰撞/可达性需要恢复高台, 必须在此记录岛、数值、冲突和证据.
HEIGHT_EXCEPTIONS: tuple[dict, ...] = ()

HEIGHT_DATUM = {
    "Z_base": Z_BASE,
    "Z_work": dict(Z_WORK),
    "Z_belt": Z_BELT,
    "H_transfer": H_TRANSFER,
    "material_half_height": MATERIAL_CENTER_OFFSET,
    "suction_contact_offset": base.TCP_LOCAL_Z,
    "agv_tray_top": base.AGV_TRAY_TOP_Z,
    "exceptions": [dict(item) for item in HEIGHT_EXCEPTIONS],
    "note": "Z_base 是 UR5 模型根安装面; Z_work 是物料承载面; "
            "Z_belt 是带面; H_transfer 是带载水平段 TCP 高度.",
}

# ═══════════════════════════════════════════════════════════════
# 布局: L5_UFLOW
# ═══════════════════════════════════════════════════════════════
# 拓扑 (06-16 §1) 不变:
#   S1 ──► A ──固定衔接──► C ──Conveyor──► E
#    └──► B ──AGV 高优先级 B→A──► A
#   S2 ──► D ──AGV 低优先级 D→E──► E
#
# 阶段 4.1 把固定物流与 AGV 流路在平面上分开:
#   - A/B 保持阶段三锚点 (-0.20, ±0.55, 0.30), dock (0.40, ±0.70);
#   - A→C 短交接仍在 A 置物台 (-0.20, 1.20); C 位于其东侧 (0.35, 1.35);
#   - C→E 沿 +X 输送到 E (2.34, 1.35); S2→D 沿 +X 输送到 D (2.34, -1.35);
#   - D/E dock 在 x=2.90; A/B dock 在 x=0.40, 由西/南/东三段直道连接.

FLOW_LAYOUT_NAME = "L5_UFLOW"
# 旧阶段标签兼容别名; 新代码使用 FLOW_LAYOUT_NAME.
STAGE4_LAYOUT_NAME = FLOW_LAYOUT_NAME

UNIT_DEFS = {
    "A": {
        "index": 1,
        "arm_base": (-0.20, 0.55, Z_BASE),
        "island_pos": (-0.20, 0.55),
        "station_pos": (-0.20, 1.20),
        "dock": (0.40, 0.70),
        "has_station": True,
        "has_dock": True,
    },
    "B": {
        "index": 2,
        "arm_base": (-0.20, -0.55, Z_BASE),
        "island_pos": (-0.20, -0.55),
        "station_pos": (-0.20, -1.20),
        "dock": (0.40, -0.70),
        "has_station": True,
        "has_dock": True,
    },
    "C": {
        "index": 3,
        # C 在 A 交接下游; 基座沿用统一 0.30 m, 由交接台偏置和接近
        # 方向避免 link3 与 A 置物台干涉 (06-17 §3 原则 2).
        "arm_base": (0.35, 1.35, Z_BASE),
        "island_pos": (0.35, 1.35),
        "island_top_z": Z_BASE,
        "island_size": (0.60, 0.60, Z_BASE),
        "station_pos": (1.013, 1.35),       # == C→E 传送带入口 (放置点)
        "dock": None,
        "has_station": False,
        "has_dock": False,
    },
    "D": {
        "index": 4,
        # D 在 S2→D 支线东端; 岛体 0.55 m, 与带面齐平由 conveyor 承载.
        "arm_base": (2.34, -1.35, Z_BASE),
        "island_pos": (2.34, -1.35),
        "island_top_z": Z_BASE,
        "island_size": (0.55, 0.55, Z_BASE),
        "station_pos": (1.830, -1.35),      # == S2→D 传送带停止区
        "dock": (2.90, -1.35),
        "has_station": False,
        "has_dock": True,
    },
    "E": {
        "index": 5,
        # E 在 C→E 末端; C 入口在西侧, AGV dock 在东侧, 输出在北侧.
        # 两个缓冲放在机械臂基座东西两侧的同一径向线上: AGV 卸货
        # (dock→buffer_e_d) 与 C 线取料→buffer_e_c 都是沿径向的短距离
        # 水平转运, 避免横向折叠造成的连续 IK 分支跳变.
        "arm_base": (2.34, 1.35, Z_BASE),
        "island_pos": (2.34, 1.35),
        "island_top_z": Z_BASE,
        "island_size": (0.60, 0.60, Z_BASE),
        "station_pos": (2.10, 1.35),        # == E 缓冲 C 位
        "dock": (2.90, 1.35),
        "has_station": False,
        "has_dock": True,
    },
}

UNIT_IDS = ("A", "B", "C", "D", "E")

# 每台臂的稳定别名 (扁平下划线, 禁止 '/'; CLAUDE.md §3).
UNIT_ALIASES = {
    "A": {
        "island": base.ALIASES["island"],
        "station": base.ALIASES["station"],
        "robot": base.ALIASES["robot"],
        "suction": base.ALIASES["suction"],
        "tcp": base.ALIASES["tcp"],
        "suction_sensor": base.ALIASES["suction_sensor"],
        "ik_target": base.ALIASES["ik_target"],
        "model_sensor": "SuctionPad_01_ModelSensor",
        "output_target": s3cfg.ALIASES["place_target_a"],
    },
    "B": {
        "island": "Island_B",
        "station": "Island_B_Station",
        "robot": "Robot_UR5_02",
        "suction": "SuctionPad_02",
        "tcp": "SuctionPad_02_TCP",
        "suction_sensor": "Sensor_SuctionPad_02",
        "ik_target": "IK_Target_02",
        "model_sensor": "SuctionPad_02_ModelSensor",
        "output_target": s3cfg.ALIASES["place_target_b"],
    },
    "C": {
        "island": "Island_C",
        "station": "Island_C_Output",
        "robot": "Robot_UR5_03",
        "suction": "SuctionPad_03",
        "tcp": "SuctionPad_03_TCP",
        "suction_sensor": "Sensor_SuctionPad_03",
        "ik_target": "IK_Target_03",
        "model_sensor": "SuctionPad_03_ModelSensor",
        "output_target": "PlaceTarget_Conveyor_C_to_E",
    },
    "D": {
        "island": "Island_D",
        "station": "Island_D_Input",
        "robot": "Robot_UR5_04",
        "suction": "SuctionPad_04",
        "tcp": "SuctionPad_04_TCP",
        "suction_sensor": "Sensor_SuctionPad_04",
        "ik_target": "IK_Target_04",
        "model_sensor": "SuctionPad_04_ModelSensor",
        "output_target": "PlaceTarget_AGV_Dock_D",
    },
    "E": {
        "island": "Island_E",
        "station": "Island_E_Buffer_C",
        "robot": "Robot_UR5_05",
        "suction": "SuctionPad_05",
        "tcp": "SuctionPad_05_TCP",
        "suction_sensor": "Sensor_SuctionPad_05",
        "ik_target": "IK_Target_05",
        "model_sensor": "SuctionPad_05_ModelSensor",
        "output_target": "E_Buffer_C",
    },
}

# 每台臂的影子会话资源 (不写入工件).
SHADOW_ALIASES = {
    "A": {"arm": "Shadow_UR5_01", "pad": "Shadow_SuctionPad_01",
          "tcp": "Shadow_TCP_01", "load": "Shadow_Load_01"},
    "B": {"arm": "Shadow_UR5_02", "pad": "Shadow_SuctionPad_02",
          "tcp": "Shadow_TCP_02", "load": "Shadow_Load_02"},
    "C": {"arm": "Shadow_UR5_03", "pad": "Shadow_SuctionPad_03",
          "tcp": "Shadow_TCP_03", "load": "Shadow_Load_03"},
    "D": {"arm": "Shadow_UR5_04", "pad": "Shadow_SuctionPad_04",
          "tcp": "Shadow_TCP_04", "load": "Shadow_Load_04"},
    "E": {"arm": "Shadow_UR5_05", "pad": "Shadow_SuctionPad_05",
          "tcp": "Shadow_TCP_05", "load": "Shadow_Load_05"},
}

# ═══════════════════════════════════════════════════════════════
# 物流线与固定交接
# ═══════════════════════════════════════════════════════════════
# `center` 是传送带模型根的世界 XY; `yaw` 是绕 Z 的朝向 (0 = +X 下游,
# +pi/2 = +Y 下游). 长度沿用阶段一设计长度 (1.216 m).

LINE_DEFS = {
    "line_s1a": {
        "conveyor": base.ALIASES["conveyor"],          # 现有 S1→A 线
        "entry": base.ALIASES["conveyor_entry"],
        "stop": base.ALIASES["conveyor_stop"],
        "sensor": base.ALIASES["pick_sensor"],
        "center": base.CONVEYOR_CENTER,
        "yaw": 0.0,
        "design_length": base.CONVEYOR_DESIGN_LENGTH,
        "source": "S1",
        "destination": "A",
    },
    "line_s1b": {
        "conveyor": "Conveyor_S1_to_B",
        "entry": "Conveyor_S1_to_B_Entry",
        "stop": "Conveyor_S1_to_B_Stop",
        "sensor": "Sensor_Conveyor_S1_to_B_Stop",
        # S1→B 独立短支路, 与 S1→A 不共用岔道; 取料点 (-0.75,-0.65)
        # 到 B 基座 (-0.20,-0.55) 0.56 m.
        "center": (-0.75, -1.07),
        "yaw": math.pi / 2.0,
        "design_length": base.CONVEYOR_DESIGN_LENGTH,
        "source": "S1",
        "destination": "B",
    },
    "line_s2d": {
        "conveyor": "Conveyor_S2_to_D",
        "entry": "Conveyor_S2_to_D_Entry",
        "stop": "Conveyor_S2_to_D_Stop",
        "sensor": "Sensor_Conveyor_S2_to_D_Stop",
        # S2→D 南侧独立支路: 停止区 (1.830,-1.35), D 基座 (2.34,-1.35).
        "center": (1.41, -1.35),
        "yaw": 0.0,
        "design_length": base.CONVEYOR_DESIGN_LENGTH,
        "source": "S2",
        "destination": "D",
    },
    "line_ce": {
        "conveyor": "Conveyor_C_to_E",
        "entry": "Conveyor_C_to_E_Entry",
        "stop": "Conveyor_C_to_E_Stop",
        "sensor": "Sensor_Conveyor_C_to_E_Stop",
        # C 放到入口 (1.013,1.35), E 从停止区 (1.830,1.35) 取料.
        "center": (1.41, 1.35),
        "yaw": 0.0,
        "design_length": base.CONVEYOR_DESIGN_LENGTH,
        "source": "C",
        "destination": "E",
    },
}

LINE_IDS = tuple(LINE_DEFS)

# 固定衔接 A→C: 复用 A 工位置物台作为交接台; 单独传感器确认交接物到位.
HANDOFF_AC = {
    "id": "handoff_ac",
    "alias": s3cfg.ALIASES["place_target_a"],
    "table_alias": base.ALIASES["station"],
    "sensor": "Sensor_Handoff_AC",
    "position": UNIT_DEFS["A"]["station_pos"],
    "source_island": "A",
    "destination_island": "C",
}

# E 岛两个输入缓冲 (位于 E 岛台面上, 不需要额外台体).
# C 线从西侧进入, AGV 从东侧进入; 缓冲固定分区, 输出在北侧.
E_BUFFERS = {
    "buffer_e_c": {
        "alias": "E_Buffer_C",
        "sensor": "Sensor_E_Buffer_C",
        "position": (2.10, 1.35),
        "accepts": "SEMI_CE",
    },
    "buffer_e_d": {
        "alias": "E_Buffer_D",
        "sensor": "Sensor_E_Buffer_D",
        "position": (2.58, 1.35),
        "accepts": "PART_DE",
    },
}

# 成品输出点: E 岛东侧独立输出台, 位于东直道 x=2.90 与地面东缘之间。
# 输出由逻辑装配生成, 不由机械臂搬运; 放在岛外可避免 FINAL 进入 E 臂
# 碰撞包络 (实测放在岛面 (2.40,1.60) 时, E 臂下一次接近 buffer 会与
# FINAL 的 Part 对象发生 link3 碰撞).
E_OUTPUT = {
    "alias": "E_Output",
    "position": (3.50, 1.35),
    "material_z": Z_BASE + base.MATERIAL_HALF_HEIGHT + 0.01,
}

E_OUTPUT_TABLE = {
    "alias": "E_Output_Table",
    "position": (3.50, 1.35),
    "size": (0.30, 0.20, Z_BASE),
    "top_z": Z_BASE,
}

# 仓库/来源
SOURCE_DEFS = {
    "S1": {
        "warehouse": base.ALIASES["warehouse"],       # Warehouse_Raw
        "outlets": {
            "s1a": {"line": "line_s1a", "alias": base.ALIASES["conveyor_entry"]},
            "s1b": {"line": "line_s1b", "alias": "Source_S1_B"},
        },
    },
    "S2": {
        "warehouse": "Warehouse_S2",
        "outlets": {
            "s2d": {"line": "line_s2d", "alias": "Source_S2_D"},
        },
    },
}

# S2 仓库放在 S2→D 支线北侧, 避开西侧 AGV 通道 (x=0.40).
WAREHOUSE_S2_POS = (1.00, -0.90)
WAREHOUSE_S2_SIZE = base.WAREHOUSE_SIZE

# ═══════════════════════════════════════════════════════════════
# 别名清单
# ═══════════════════════════════════════════════════════════════

ALIASES = {
    "units": UNIT_ALIASES,
    "lines": {line_id: {
        "conveyor": spec["conveyor"], "entry": spec["entry"],
        "stop": spec["stop"], "sensor": spec["sensor"],
    } for line_id, spec in LINE_DEFS.items()},
    "handoff_ac": HANDOFF_AC,
    "e_buffers": {key: {"alias": spec["alias"], "sensor": spec["sensor"]}
                  for key, spec in E_BUFFERS.items()},
    "e_output": E_OUTPUT,
    "e_output_table": E_OUTPUT_TABLE,
    "dock_sensor": {
        "A": s3cfg.ALIASES["dock_sensor"]["A"],
        "B": s3cfg.ALIASES["dock_sensor"]["B"],
        "D": "Sensor_AGV_Dock_D",
        "E": "Sensor_AGV_Dock_E",
    },
    "warehouse_s2": "Warehouse_S2",
    "source_s1_b": "Source_S1_B",
    "source_s2_d": "Source_S2_D",
}

REQUIRED_ALIASES = [
    *s3cfg.REQUIRED_ALIASES,
    "Island_C", "Island_D", "Island_E",
    "Robot_UR5_03", "Robot_UR5_04", "Robot_UR5_05",
    "SuctionPad_03", "SuctionPad_04", "SuctionPad_05",
    "SuctionPad_03_TCP", "SuctionPad_04_TCP", "SuctionPad_05_TCP",
    "Sensor_SuctionPad_03", "Sensor_SuctionPad_04", "Sensor_SuctionPad_05",
    "IK_Target_03", "IK_Target_04", "IK_Target_05",
    "Conveyor_S1_to_B", "Conveyor_S1_to_B_Entry", "Conveyor_S1_to_B_Stop",
    "Sensor_Conveyor_S1_to_B_Stop",
    "Conveyor_S2_to_D", "Conveyor_S2_to_D_Entry", "Conveyor_S2_to_D_Stop",
    "Sensor_Conveyor_S2_to_D_Stop",
    "Conveyor_C_to_E", "Conveyor_C_to_E_Entry", "Conveyor_C_to_E_Stop",
    "Sensor_Conveyor_C_to_E_Stop",
    "Sensor_AGV_Dock_D", "Sensor_AGV_Dock_E",
    "Sensor_Handoff_AC", "E_Buffer_C", "E_Buffer_D", "E_Output",
    "Sensor_E_Buffer_C", "Sensor_E_Buffer_D",
    "Warehouse_S2", "Source_S1_B", "Source_S2_D", "E_Output_Table",
]

# 构建时必须存在且唯一的阶段四 target dummy (A→C 交接, C→E 放置, AGV D 放置).
TARGET_DUMMIES = {
    "handoff_ac": s3cfg.ALIASES["place_target_a"],
    "c_to_e_place": "PlaceTarget_Conveyor_C_to_E",
    "agv_dock_d": "PlaceTarget_AGV_Dock_D",
    "buffer_e_c": "E_Buffer_C",
    "buffer_e_d": "E_Buffer_D",
    "e_output": "E_Output",
}

# ═══════════════════════════════════════════════════════════════
# 物料类型、谱系与区域容量
# ═══════════════════════════════════════════════════════════════

ITEM_TYPE_RAW_A = "RAW_A"
ITEM_TYPE_RAW_B = "RAW_B"
ITEM_TYPE_SEMI_AB = "SEMI_AB"
ITEM_TYPE_SEMI_AC = "SEMI_AC"
ITEM_TYPE_SEMI_CE = "SEMI_CE"
ITEM_TYPE_RAW_D = "RAW_D"
ITEM_TYPE_PART_DE = "PART_DE"
ITEM_TYPE_FINAL = "FINAL"

ITEM_TYPES = (
    ITEM_TYPE_RAW_A, ITEM_TYPE_RAW_B, ITEM_TYPE_SEMI_AB,
    ITEM_TYPE_SEMI_AC, ITEM_TYPE_SEMI_CE, ITEM_TYPE_RAW_D,
    ITEM_TYPE_PART_DE, ITEM_TYPE_FINAL,
)

# 物料类型颜色 (按类型着色, 便于现场诊断; 不参与识别逻辑).
ITEM_COLORS = {
    ITEM_TYPE_RAW_A: (0.30, 0.70, 1.00),
    ITEM_TYPE_RAW_B: (1.00, 0.65, 0.25),
    ITEM_TYPE_SEMI_AB: (0.90, 0.85, 0.30),
    ITEM_TYPE_SEMI_AC: (0.55, 0.85, 0.45),
    ITEM_TYPE_SEMI_CE: (0.40, 0.90, 0.80),
    ITEM_TYPE_RAW_D: (0.80, 0.45, 0.90),
    ITEM_TYPE_PART_DE: (0.60, 0.30, 0.80),
    ITEM_TYPE_FINAL: (1.00, 0.80, 0.20),
}

# 工序转换: (工位, 输入类型) → 输出类型. 转换只在放置证据确认后提交,
# 是逻辑加工, 不宣称几何切削/装配.
PROCESS_TRANSITIONS = {
    ("A", ITEM_TYPE_RAW_A): ITEM_TYPE_SEMI_AC,
    ("A", ITEM_TYPE_SEMI_AB): ITEM_TYPE_SEMI_AC,
    ("B", ITEM_TYPE_RAW_B): ITEM_TYPE_SEMI_AB,
    ("C", ITEM_TYPE_SEMI_AC): ITEM_TYPE_SEMI_CE,
    ("D", ITEM_TYPE_RAW_D): ITEM_TYPE_PART_DE,
}

# 来源生成: 每种原料的入口线与初始类型.
SOURCE_ITEMS = {
    "s1a": {"line": "line_s1a", "position": base.MATERIAL_SPAWN_POS,
            "item_type": ITEM_TYPE_RAW_A},
    "s1b": {"line": "line_s1b",
            "position": (-0.75, -1.467,
                         base.CONVEYOR_SURFACE_Z
                         + base.MATERIAL_HALF_HEIGHT + base.MATERIAL_SPAWN_GAP),
            "item_type": ITEM_TYPE_RAW_B},
    "s2d": {"line": "line_s2d",
            "position": (1.013, -1.35,
                         base.CONVEYOR_SURFACE_Z
                         + base.MATERIAL_HALF_HEIGHT + base.MATERIAL_SPAWN_GAP),
            "item_type": ITEM_TYPE_RAW_D},
}

# 区域容量 (WIP 上限). 每条线、每个交接/缓冲/载台一个占位.
ZONE_CAPACITY = {
    "line_s1a": 1, "line_s1b": 1, "line_s2d": 1, "line_ce": 1,
    "handoff_ac": 1,
    "buffer_e_c": 1, "buffer_e_d": 1,
    "agv": 1,
    "output_e": 4,
}

# E 岛配对契约: SEMI_CE + PART_DE → 1 FINAL.
JOIN_INPUTS = (ITEM_TYPE_SEMI_CE, ITEM_TYPE_PART_DE)
JOIN_OUTPUT = ITEM_TYPE_FINAL
JOIN_BUFFER_OF = {ITEM_TYPE_SEMI_CE: "buffer_e_c",
                  ITEM_TYPE_PART_DE: "buffer_e_d"}
JOIN_DUPLICATE_POLICY = "reject_replay_same_parent_pair"

# ═══════════════════════════════════════════════════════════════
# 资源表 (固定顺序; 全部一次性申请, 禁止持有后等待)
# ═══════════════════════════════════════════════════════════════
# 阶段 4.1 把 AGV 单通道拆成三条直道; 路线按实际经过的 lane 申请资源.
# 所有 AGV 路线仍要求全部 dock 空闲 (车辆可能穿过中间 dock).

AGV_LANES = ("agv_lane_west", "agv_lane_south", "agv_lane_east")

RESOURCE_ORDER = (
    "line_s1a",
    "line_s1b",
    "line_s2d",
    "line_ce",
    "handoff_ac",
    "buffer_e_c",
    "buffer_e_d",
    "agv_lane_west",
    "agv_lane_south",
    "agv_lane_east",
    "dock_A",
    "dock_B",
    "dock_D",
    "dock_E",
    "zone_ab",
    "zone_ac",
    "arm_A",
    "arm_B",
    "arm_C",
    "arm_D",
    "arm_E",
)

RESOURCE_ROLES = {
    "line_s1a": "S1→A 传送带与取料区",
    "line_s1b": "S1→B 传送带与取料区",
    "line_s2d": "S2→D 传送带与取料区",
    "line_ce": "C→E 传送带 (C 放置 + E 取料)",
    "handoff_ac": "A→C 固定交接台 (A 放置 + C 取料)",
    "buffer_e_c": "E 岛 C 线输入缓冲",
    "buffer_e_d": "E 岛 D 线输入缓冲",
    "agv_lane_west": "AGV 西直道 x=0.40, y∈[-2.10,0.70]",
    "agv_lane_south": "AGV 南横道 y=-2.10, x∈[0.40,2.90]",
    "agv_lane_east": "AGV 东直道 x=2.90, y∈[-2.10,1.35]",
    "dock_A": "dock A 装卸窗口",
    "dock_B": "dock B 装卸窗口",
    "dock_D": "dock D 装卸窗口",
    "dock_E": "dock E 装卸窗口",
    "zone_ab": "A/B 臂包络互锁区 (基座间距 < 2×reach)",
    "zone_ac": "A/C 臂包络互锁区",
    "arm_A": "A 臂运动包络",
    "arm_B": "B 臂运动包络",
    "arm_C": "C 臂运动包络",
    "arm_D": "D 臂运动包络",
    "arm_E": "E 臂运动包络",
}

# 臂间互锁: 只有基座间距 < ADJACENCY_DISTANCE 的臂需要串行.
# L5_UFLOW: A–B 1.10 m, A–C 0.97 m; C–E 1.99 m, 不再相邻.
ARM_ADJACENCY_DISTANCE = 1.6
ARM_ADJACENCY_ZONES = {
    "zone_ab": ("A", "B"),
    "zone_ac": ("A", "C"),
}

# AGV 路线要求全部 dock 空闲: 车辆可能通过中间 dock, 任一臂在 dock
# 装卸时都不允许车辆通过. 这不是碰撞证明的替代, 而是调度层的空间互斥.
# 该设置同时使任意两条路线互斥 (保守串行): 双车只提供分工/能力可用,
# 不构成并行提速证明. 缩窄为按路线资源锁定前必须补充共存/相向冲突验收.
AGV_ROUTE_REQUIRES_ALL_DOCKS = True

# ═══════════════════════════════════════════════════════════════
# 任务流、优先级与超时
# ═══════════════════════════════════════════════════════════════

TASK_KIND_A_CONVEYOR = "a_conveyor"
TASK_KIND_A_AGV = "a_agv"
TASK_KIND_B = "b_conveyor"
TASK_KIND_C = "c_handoff"
TASK_KIND_D = "d_conveyor"
TASK_KIND_E_CONVEYOR = "e_conveyor"
TASK_KIND_E_AGV = "e_agv"
TASK_KIND_TRANSPORT_BA = "transport_ba"
TASK_KIND_TRANSPORT_DE = "transport_de"
TASK_KIND_REPOSITION = "reposition"

TASK_KINDS = (
    TASK_KIND_A_CONVEYOR, TASK_KIND_A_AGV, TASK_KIND_B, TASK_KIND_C,
    TASK_KIND_D, TASK_KIND_E_CONVEYOR, TASK_KIND_E_AGV,
    TASK_KIND_TRANSPORT_BA, TASK_KIND_TRANSPORT_DE, TASK_KIND_REPOSITION,
)

# 数值越小优先级越高. 只有 AGV 调度读取 priority; 岛内派工使用 FIFO,
# 但 A/E 的 AGV 卸载任务优先于传送带/交接任务 (避免 AGV 被占死).
TASK_PRIORITY = {
    TASK_KIND_TRANSPORT_BA: 0,
    TASK_KIND_TRANSPORT_DE: 1,
    TASK_KIND_A_AGV: 0,
    TASK_KIND_E_AGV: 0,
    TASK_KIND_A_CONVEYOR: 1,
    TASK_KIND_B: 1,
    TASK_KIND_C: 1,
    TASK_KIND_D: 1,
    TASK_KIND_E_CONVEYOR: 1,
    TASK_KIND_REPOSITION: 2,
}

# D→E 低优先级等待超过该仿真时间后升级到与 B→A 相同; 升级只影响下一次
# 派车选择, 不抢占运行中的任务.
D_E_STARVATION_UPGRADE_S = 15.0

TASK_FLOW = (
    "S1→A: conveyor raw → A → handoff_ac",
    "S1→B: conveyor raw → B → AGV@dock_B",
    "B→A: AGV loaded dock_B → dock_A → A → handoff_ac",
    "A→C: handoff_ac → C → line_ce",
    "C→E: line_ce → E → buffer_e_c",
    "S2→D: conveyor raw → D → AGV@dock_D",
    "D→E: AGV loaded dock_D → dock_E → E → buffer_e_d",
    "E join: buffer_e_c + buffer_e_d → FINAL@E_Output",
)

TASK_TIMEOUT = 300.0                # 单任务仿真时间上限 (s)
TASK_WALL_BUDGET = 1500.0           # 单任务墙钟上限 (s)
TASK_MAX_ATTEMPTS = 1               # 阶段四不自动重试
QUEUE_CAPACITY = 32
DUPLICATE_REQUEST_POLICY = "reject_active_same_kind_uid"

# ═══════════════════════════════════════════════════════════════
# AGV 分段路网与停靠 (复用阶段三轮速驱动)
# ═══════════════════════════════════════════════════════════════
# 节点 = 四个 dock + 两个转向节点; 边是轴对齐直道. 载货路线
# (B→A / D→E) 各占一条直道, 空载调机经南横道连接两侧.
# 转向采用"停车 → 原地差速转向 → 停稳"的最小动作; 不在弧线上带载.

AGV_NODES = {
    "A": (0.40, 0.70),
    "B": (0.40, -0.70),
    "D": (2.90, -1.35),
    "E": (2.90, 1.35),
    "J_SW": (0.40, -2.10),
    "J_SE": (2.90, -2.10),
}

AGV_EDGES = (
    ("A", "B", "agv_lane_west"),
    ("B", "J_SW", "agv_lane_west"),
    ("J_SW", "J_SE", "agv_lane_south"),
    ("J_SE", "D", "agv_lane_east"),
    ("D", "E", "agv_lane_east"),
)

AGV_DOCK_IDS = ("A", "B", "D", "E")
AGV_TURN_NODE_IDS = ("J_SW", "J_SE")

AGV_INITIAL_DOCK = "A"
AGV_INITIAL_YAW = s3cfg.AGV_INITIAL_YAW         # -pi/2, 车头朝 -Y
AGV_ROUTE_SPEED = s3cfg.AGV_ROUTE_SPEED         # 0.12 m/s
AGV_ROUTE_RESUME_SPEED = s3cfg.AGV_ROUTE_RESUME_SPEED
AGV_ROUTE_ACCEL = s3cfg.AGV_ROUTE_ACCEL
AGV_ROUTE_DECEL = s3cfg.AGV_ROUTE_DECEL
AGV_ROUTE_HEADING_KP = s3cfg.AGV_ROUTE_HEADING_KP
AGV_ROUTE_MAX_YAW_RATE = s3cfg.AGV_ROUTE_MAX_YAW_RATE
AGV_ROUTE_ARRIVE_TOL = s3cfg.AGV_ROUTE_ARRIVE_TOL
AGV_ROUTE_HEADING_TOL = s3cfg.AGV_ROUTE_HEADING_TOL
AGV_ROUTE_STOP_VEL_TOL = s3cfg.AGV_ROUTE_STOP_VEL_TOL
AGV_ROUTE_SETTLE_STEPS = s3cfg.AGV_ROUTE_SETTLE_STEPS
AGV_ROUTE_SPEED_WINDOW_TOL = s3cfg.AGV_ROUTE_SPEED_WINDOW_TOL
AGV_ROUTE_BLOCK_TIMEOUT = s3cfg.AGV_ROUTE_BLOCK_TIMEOUT
AGV_ROUTE_BLOCK_DISPLACEMENT = s3cfg.AGV_ROUTE_BLOCK_DISPLACEMENT
AGV_ROUTE_SLIP_TOL = s3cfg.AGV_ROUTE_SLIP_TOL
AGV_ROUTE_RETRY_LIMIT = 0
# 最长空载路线 (A→E 约 8.75 m + 两次转向) 约 95 s; 计入一次
# AGV_BLOCK_CLEAR_AFTER_S 阻塞清除和停稳, 冻结 180 s 单路线预算.
# 该值由 AGVRouteController4 显式传给每段直道控制器.
AGV_ROUTE_TIMEOUT = 180.0
AGV_BLOCK_CLEAR_AFTER_S = s3cfg.AGV_BLOCK_CLEAR_AFTER_S
AGV_BLOCK_OBSTACLE_SIZE = s3cfg.AGV_BLOCK_OBSTACLE_SIZE
AGV_BLOCK_OBSTACLE_ALIAS = "Fault_Stage4_AGV_Obstacle"
# 障碍注入点由协调器按当前载货路线的直道中点计算; 配置只保留避让余量.
AGV_BLOCK_OBSTACLE_CLEARANCE = 0.05

# 原地转向参数 (空载调机使用; 载货路线 B→A / D→E 均为单段直道).
AGV_TURN_GAIN = 2.5                 # 1/s, 航向误差 → 角速度
AGV_TURN_MAX_RATE = 0.40            # rad/s, 低于阶段一 AGV_MAX_YAW_RATE
AGV_TURN_STOP_TOL = 0.02            # rad, 停止阈值
AGV_TURN_SETTLE_STEPS = 5
AGV_TURN_TIMEOUT = 20.0             # s, 单次转向
AGV_TURN_BLOCK_TIMEOUT = 3.0        # s, 已下发角速度但航向不变
AGV_TURN_BLOCK_YAW = 0.02           # rad, 窗口内最小转角
AGV_TURN_MIN_RATE = 0.06            # rad/s, 克服静摩擦的最小指令

# 直道横向纠偏: 转向后车体可能偏离 Lane 中心 ~2–4 cm, 阶段三控制器只
# 修正航向, 不修正横向误差. 阶段四在直道行驶中按前视距离叠加一个很小
# 的航向偏置, 接近目标 0.10 m 内恢复原航向再做停靠/航向验收.
AGV_LANE_LOOKAHEAD = 0.50           # m
AGV_LANE_MAX_HEADING_OFFSET = 0.20  # rad

# 通道扫掠矩形余量 (布局静态筛选).
AGV_ROUTE_CLEARANCE = s3cfg.AGV_ROUTE_CLEARANCE
AGV_FOOTPRINT_AT_DOCK = s3cfg.AGV_FOOTPRINT_AT_DOCK
AGV_ROUTE_HALF_WIDTH = s3cfg.AGV_ROUTE_HALF_WIDTH

# ═══════════════════════════════════════════════════════════════
# 带速、放置与停带
# ═══════════════════════════════════════════════════════════════

LINE_SPEED = base.CONVEYOR_SPEED                # 0.20 m/s
LINE_ACCEL = base.CONVEYOR_ACCEL                # 2.0 m/s^2
LINE_STOP_TIMEOUT = 3.0                         # 放料前等待带面停止 (s)
LINE_STOP_VEL_TOL = 0.005                       # m/s
LINE_STOP_CONFIRM_STEPS = 2

# 取料区域 (只能由传感器命中触发停带): 停止区上游 0.20 m 到下游 0.03 m,
# 横向 ±0.04 m; 与阶段一步骤 1.1 B 组冻结口径一致.
PICK_REGION_UPSTREAM = 0.20
PICK_REGION_DOWNSTREAM = 0.03
PICK_REGION_LATERAL = 0.04
PICK_REGION_Z_TOL = 0.02

# 放置位置容差
MATERIAL_PLACE_TOL = base.MATERIAL_PLACE_TOL    # 0.03 m
AGV_TRAY_XY_TOL = base.AGV_TRAY_XY_TOL
AGV_TRAY_Z_TOL = base.AGV_TRAY_Z_TOL

# ═══════════════════════════════════════════════════════════════
# 有限批次、来源生成与背压
# ═══════════════════════════════════════════════════════════════

SOURCE_SPAWN_START_S = 0.0
SOURCE_SPAWN_INTERVAL_S = 0.5       # 同一来源两次生成的最小间隔
SOURCE_MAX_IN_FLIGHT = 1            # 每条入口线一次只放一件

# 场景批次: 每种原料的有限数量. 阶段四不运行无限供料.
# staggered_batch (06-17 §4.1-6) 用 2/1/2 让 A/C 固定流、B→A 返工流和
# D→E 装配流在不同区域交错, 生成 2 个 FINAL 和 1 个未配对 SEMI_CE.
SCENARIO_BATCH = {
    "full_flow": {"RAW_A": 1, "RAW_B": 1, "RAW_D": 1},
    "no_pair": {"RAW_A": 1, "RAW_B": 0, "RAW_D": 1},
    "agv_priority": {"RAW_A": 1, "RAW_B": 1, "RAW_D": 1},
    "agv_blocked": {"RAW_A": 1, "RAW_B": 1, "RAW_D": 1},
    "conveyor_fault": {"RAW_A": 1, "RAW_B": 0, "RAW_D": 1},
    "staggered_batch": {"RAW_A": 2, "RAW_B": 1, "RAW_D": 2},
}

# 背压: 下游缓冲/交接/线占用时, 上游任务等待; 不丢弃 UID.
BACKPRESSURE_REASONS = {
    "handoff_ac": "A→C 交接台占用",
    "line_ce": "C→E 传送带占用",
    "buffer_e_c": "E 岛 C 线缓冲占用",
    "buffer_e_d": "E 岛 D 线缓冲占用",
    "dock_A": "dock A 占用",
    "dock_B": "dock B 占用",
    "dock_D": "dock D 占用",
    "dock_E": "dock E 占用",
    "agv": "AGV 载台占用",
}
BACKPRESSURE_MAX_WAIT_S = TASK_TIMEOUT

# ═══════════════════════════════════════════════════════════════
# 场景与故障注入
# ═══════════════════════════════════════════════════════════════

SCENARIO_FULL_FLOW = "full_flow"
SCENARIO_NO_PAIR = "no_pair"
SCENARIO_AGV_PRIORITY = "agv_priority"
SCENARIO_AGV_BLOCKED = "agv_blocked"
SCENARIO_CONVEYOR_FAULT = "conveyor_fault"
SCENARIO_STAGGERED = "staggered_batch"

FLOW_SCENARIOS = (
    SCENARIO_FULL_FLOW,
    SCENARIO_NO_PAIR,
    SCENARIO_AGV_PRIORITY,
    SCENARIO_AGV_BLOCKED,
    SCENARIO_CONVEYOR_FAULT,
    SCENARIO_STAGGERED,
)
# 旧阶段标签兼容别名; 新代码使用 FLOW_SCENARIOS.
STAGE4_SCENARIOS = FLOW_SCENARIOS

FAULT_NONE = "none"
FAULT_AGV_BLOCKED = "agv_blocked"
FAULT_CONVEYOR_STOP = "conveyor_stop"
FLOW_FAULT_CHOICES = (FAULT_NONE, FAULT_AGV_BLOCKED, FAULT_CONVEYOR_STOP)
# 旧阶段标签兼容别名; 新代码使用 FLOW_FAULT_CHOICES.
STAGE4_FAULT_CHOICES = FLOW_FAULT_CHOICES

SCENARIO_FAULT = {
    SCENARIO_FULL_FLOW: FAULT_NONE,
    SCENARIO_NO_PAIR: FAULT_NONE,
    SCENARIO_AGV_PRIORITY: FAULT_NONE,
    SCENARIO_AGV_BLOCKED: FAULT_AGV_BLOCKED,
    SCENARIO_CONVEYOR_FAULT: FAULT_CONVEYOR_STOP,
    SCENARIO_STAGGERED: FAULT_NONE,
}

# 传送带故障: 在 C 第一次放置完成后的第一个观测步停带并保持零速.
CONVEYOR_FAULT_LINE = "line_ce"
CONVEYOR_FAULT_AFTER_TASK = TASK_KIND_C
CONVEYOR_FAULT_SETTLE_STEPS = 20

# 锁存后继续推进的步数 (沿用阶段三口径).
SAFETY_STOP_SETTLE_STEPS = s3cfg.SAFETY_STOP_SETTLE_STEPS

# 运行上限
DEFAULT_MAX_SIM_TIME = 1200.0

# ═══════════════════════════════════════════════════════════════
# 可观测性
# ═══════════════════════════════════════════════════════════════

METRICS_WARMUP_S = 0.0              # 有限批次不做预热剔除, 记录即可
METRICS_WINDOW = "from_first_spawn_to_last_final"
EVENT_FIELDS = ("sim_time", "kind", "task_id", "uid", "item_type",
                "source", "destination", "device", "evidence_id")
EVIDENCE_TRACE_LIMIT = 2000
# 交错批次判据: 至少两个不同工位/AGV 任务在时间线上同时处于 RUNNING.
STAGGERED_MIN_CONCURRENT_TASKS = 2

DEFAULT_LOG_FILE = "flexible_factory.log"
