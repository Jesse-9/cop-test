"""config_motion.py — v1 运动层: 物理约束与运动规划配置.

本模块只保存**v1 运动层新增**参数. v1 基础层参数 (布局、模型、带速、步长、
TCP 安装、质量/摩擦) 仍来自 :mod:`flexible_factory.simulation.config_base`,
运动层不得复制或改写, 以保证父层配置摘要不变（见工程参考）.

数值来源与状态:
  - 4.10 实机探针 (2026-10-21，历史测量资料已清理): 碰撞查询返回形态、
    collection 语义、self-collision indicator 无效结论;
  - 当前场景实测: 吸盘 Body 包围盒 0.047159 x 0.047159 x 0.05 m, 杯口半径
    由该实测导出;
  - 标注 ``待实测冻结`` 的参数是候选值, 首次完整验收后必须在报告中记录实测
    结果; 未标记者为已由 4.10 探针或几何测量确认.
"""

from __future__ import annotations

import math

from . import config_base as base

# ═══════════════════════════════════════════════════════════════
# 契约与控制器标识
# ═══════════════════════════════════════════════════════════════

# 规范名称: 运动层 (H-simulation 的 motion profile) 的稳定契约与版本.
# 这些常量是 config_digest 的排除项 (见 simulation/contract.py); 旧名
# STAGE2_* 保留用于历史工件和测试兼容.
MOTION_CONTRACT_VERSION = "stage2_contract_20261028_v4"
# 冻结的工件/诊断契约 ID: 有意保留历史类名, 新代码用类名
# MotionUnitController, 但该字符串参与历史记录兼容.
MOTION_CONTROLLER_ID = "stage2.unit_controller.Stage2UnitController"
MOTION_RUNNER_ID = "stage2.run.run_loaded_scene_stage2"
MOTION_PHASE = "stage2"

# 旧阶段标签兼容别名; 新代码使用上面的规范名.
STAGE2_CONTRACT_VERSION = MOTION_CONTRACT_VERSION
STAGE2_CONTROLLER_ID = MOTION_CONTROLLER_ID
STAGE2_RUNNER_ID = MOTION_RUNNER_ID
STAGE2_PHASE = MOTION_PHASE

# 会话资源别名前缀: 不允许出现在保存后的 .ttt 工件中 (06-09 §8.4)
SESSION_RESOURCE_PREFIX = "Shadow_"

# 影子臂 (派生场景对象/会话资源; 不持久化到工件)
SHADOW_ARM_ALIAS = "Shadow_UR5_01"
SHADOW_PAD_ALIAS = "Shadow_SuctionPad_01"
SHADOW_TCP_ALIAS = "Shadow_TCP_01"
SHADOW_LOAD_ALIAS = "Shadow_Load_01"
FK_POS_TOL = 1e-4                           # 真实/影子 FK 位置容差 (m)
FK_ANG_TOL = 1e-3                           # 真实/影子 FK 姿态容差 (rad)

# ═══════════════════════════════════════════════════════════════
# 物料外表面接触 (06-09 §2)
# ═══════════════════════════════════════════════════════════════

# 杯口投影半径由吸盘 Body 实测包围盒 XY 半宽导出; 启动时重新测量并校验.
CUP_RADIUS_DESIGN = 0.047159 / 2.0          # 0.0235795 m (2026-10-21 实测)
CUP_RADIUS_TOL = 0.001                      # 实测/设计一致性容差 (m)

CONTACT_FACE_TOLERANCE = 0.001              # 面内边界数值容差 (m)
CONTACT_MAX_GAP = 0.005                     # TCP 高于顶面的最大间隙 (m)
CONTACT_MIN_SIGNED_DISTANCE = -0.0015       # 允许下探的数值误差预算 (m)
CONTACT_MAX_LATERAL = 0.020                 # TCP 投影距顶面中心上限 (m)
CONTACT_MAX_NORMAL_ANGLE = 0.12             # 工具探测方向与 -n 夹角上限 (rad)
# 杯口完整覆盖判据独立于传感器/逻辑吸附: |offset| + cup_radius <= half_extent
CONTACT_REQUIRE_CUP_COVERAGE = True

# ═══════════════════════════════════════════════════════════════
# 碰撞查询与安全裕量 (06-09 §3)
# ═══════════════════════════════════════════════════════════════

# checkDistance 的 threshold 是"仅在更近时返回"; 0 表示不设阈值.
COLLISION_MARGIN = 0.005                    # 规划近距阈值 (m) — 待实测冻结
COLLISION_NEAR_MARGIN = 0.010               # 远距预警阈值 (m) — 待实测冻结
# 最终接触/放置构型不套用全工作区统一阈值 (06-09 §3)
CONTACT_PHASES = frozenset({"CONTACT", "PLACE"})

# 显式自碰撞非相邻连杆对: (1,3)..(1,7),(2,4).. ; 下标 1 基.
UR5_LINK_COUNT = 7
UR5_SELF_PAIR_MIN_GAP = 2                   # |i-j| >= 2 才检查
# 吸盘 Body 与这些连杆的接触视为安装接触 (pad 挂在 link7/连接件上)
PAD_ALLOWED_LINK_INDICES = frozenset({6, 7})

# 规划采样 (候选值, 见 06-09 §4.5)
JOINT_SAMPLE_MAX_DELTA = math.radians(2.0)  # rad
SCREEN_SAMPLE_MAX_DELTA = math.radians(8.0) # 候选粗筛步长; 最终计划按 2° 复核
CARTESIAN_SAMPLE_MAX_DELTA = 0.002          # m; collision 采样细分阈值
# 法向接近段的笛卡尔 IK 步长: 先用粗分段求解, 再对关节插值做 FK 偏差
# 复核 (06-09 §5.4). 2 mm 逐点 IK 在 4.10 实机约 100 ms/点, 不作为默认.
CARTESIAN_IK_STEP = 0.010                   # m
CARTESIAN_PATH_POS_TOL = 0.005              # m; 关节插值相对直线偏差
CARTESIAN_PATH_ANG_TOL = 0.020              # rad
CARTESIAN_VERIFY_SAMPLES = 5
LINK_MOTION_MAX_DELTA = 0.025               # m; 关键连杆单采样位移上限
SEGMENT_MAX_SAMPLES = 250                   # 单段采样上限
SEGMENT_MAX_SUBDIVISION = 6
# 自碰撞是 4.10 中较慢的显式连杆对查询 (~2 ms/对); 采样时按步长间隔检查,
# 工作区碰撞每个样本都检查 (更高风险), 端点和细分点必查.
SELF_CHECK_STRIDE = 4

# ═══════════════════════════════════════════════════════════════
# 多解 IK 与局部规划 (06-09 §5)
# ═══════════════════════════════════════════════════════════════

IK_MAX_SEEDS = 12
IK_MAX_CANDIDATES = 6
IK_DEDUPE_TOL = 0.05                        # rad
IK_CONTINUITY_WEIGHT = 1.0                  # 与当前 q 的关节距离权重
IK_WRIST_PENALTY_WEIGHT = 0.05              # |wrap(q6)| 的小权重, 不强制趋零

# 多解 seed 集合: 2026-10-21 历史实机探针在
# 当前原布局上对 pick/station/agv 均找到安全分支; 只用于自由关节段,
# 法向接近段仍以上一解为 seed 连续求解.
IK_SEED_VARIANTS = (
    (0.0, 0.0, -math.pi / 2, 0.0, math.pi / 2, 0.0),
    (0.0, 0.0, math.pi / 2, 0.0, math.pi / 2, 0.0),
    (0.0, -0.8, -1.2, 0.0, math.pi / 2, 0.0),
    (0.0, -0.8, 1.2, 0.0, math.pi / 2, 0.0),
    (0.0, 0.8, -1.2, 0.0, math.pi / 2, 0.0),
    (0.0, 0.8, 1.2, 0.0, math.pi / 2, 0.0),
    (0.0, 0.0, -math.pi / 2, 0.0, -math.pi / 2, 0.0),
    (0.0, 0.0, math.pi / 2, 0.0, -math.pi / 2, 0.0),
    (0.0, -0.8, -1.2, 0.0, -math.pi / 2, 0.0),
    (0.0, 0.8, 1.2, 0.0, -math.pi / 2, 0.0),
    (0.0, -0.8, 1.2, 0.0, -math.pi / 2, 0.0),
    (0.0, 0.8, -1.2, 0.0, -math.pi / 2, 0.0),
    (0.0, -1.5, -0.5, -2.0, 1.57, -1.5),
    (0.0, 1.5, -0.5, 2.0, 1.57, 1.5),
    (0.0, 0.0, -2.5, -1.57, 1.57, 0.0),
    (0.0, 0.0, 2.5, 1.57, 1.57, 0.0),
)

PRE_APPROACH_CLEARANCE = base.ARM_APPROACH_CLEARANCE   # 0.15 m
PRE_APPROACH_HEIGHT_VARIANTS = (0.15, 0.20, 0.25)      # 局部候选
LATERAL_OFFSET_VARIANTS = (0.0, 0.06, -0.06, 0.12, -0.12)  # m, 沿置物台/AGV 横向
TOOL_YAW_VARIANTS = (0.0, math.radians(15), math.radians(-15),
                     math.radians(30), math.radians(-30))
PLAN_MAX_CANDIDATES = 16
PLAN_MAX_TOTAL_SAMPLES = 6000
PLAN_WALL_BUDGET_S = 60.0                   # 实测最坏约 30 s; 冻结 60 s 余量
PLAN_MAX_WAYPOINT_CANDIDATES = 6            # 每个自由目标的候选分支上限
PLAN_MAX_DFS_NODES = 48                     # 局部回溯节点上限
# 下一自由目标一步前瞻: 只用于候选排序, 不替代逐段碰撞检查.
PLAN_LOOKAHEAD_WEIGHT = 0.5                 # 前瞻关节距离权重
PLAN_LOOKAHEAD_FAIL_PENALTY = 10.0          # 前瞻无解惩罚

# 带载转运共享绝对高度 H_transfer (06-15): LIFTING 的终点与 TRANSFERRING 的
# 终点 pre_place 都由该常量生成, 两者恒同高; 水平段保持该高度和工具姿态;
# PLACING 再从 pre_place 沿放置面法向下探. 0.65 m 由沿途最高障碍 + 材料
# 高度 + 最小净空推导 (载荷底面离传送带面 0.10 m); 旧 0.80 m 是高位中转
# 路径的继承值, 在固定高度水平段下过高且接近 UR5 外沿.
# 旧 rise/transit 路径点、偏移和变体开关已移除, 不再保留第二套转运语义.
TRANSFER_CLEARANCE_MIN = 0.03               # m, 载荷底面与设备顶面最小净空
TRANSFER_HEIGHT_MIN = (
    max(base.CONVEYOR_SURFACE_Z,
        base.STATION_TOP_Z,
        base.AGV_TRAY_TOP_Z + base.AGV_WALL_HEIGHT)
    + base.MATERIAL_SIZE[2]
    + TRANSFER_CLEARANCE_MIN
)                                           # 0.58 m
TRANSFER_HEIGHT = 0.65                      # m, H_transfer (LIFTING=pre_place)
if TRANSFER_HEIGHT < TRANSFER_HEIGHT_MIN:
    raise ValueError(
        f"TRANSFER_HEIGHT={TRANSFER_HEIGHT:.3f} m < 最小净空高度 "
        f"{TRANSFER_HEIGHT_MIN:.3f} m")

# 水平直线被自身运动学奇异/腕部分支拒绝时, 允许一个固定高度的横向绕行点:
# 仍是两段笛卡尔水平段, 保持 H_transfer 与工具姿态, 走同一 IK、碰撞/净空
# 与分支复核. 这不是关节路径回退, 只在 direct 水平段失败后按顺序尝试.
TRANSFER_HORIZONTAL_DETOUR_OFFSETS = (0.30, -0.30)   # m, 中点沿法向偏移
# 绕行段比单一直线长, 冷启动时逐点净空指标 + 最终 2° 复核可能超过默认
# 60 s 墙钟预算; 转运/下探使用独立预算, 只放宽时间, 不减少任何检查.
TRANSFER_PLAN_WALL_BUDGET_S = 150.0         # s

# ═══════════════════════════════════════════════════════════════
# 轨迹执行 (06-09 §5.6–§5.7)
# ═══════════════════════════════════════════════════════════════

# 流式执行使用较大的关节步长和更高的 jerk 上限: 4.10 实测将 0.075 rad
# 微步与 jerk=10 组合时每步约 0.45 s, 1.4 rad 接近 8 s 超时; 0.20 rad +
# jerk=100 每步约 0.35 s, 且仍受 maxVel/maxAccel 限制.
EXEC_JOINT_VEL = base.ARM_JOINT_TARGET_VEL        # 1.5 rad/s
EXEC_JOINT_ACCEL = base.ARM_JOINT_TARGET_ACCEL    # 6.0 rad/s²
EXEC_JOINT_JERK = 100.0                           # rad/s³ (实测 2026-10-21)
EXEC_MAX_JOINT_STEP = 0.20                        # rad
EXEC_JOINT_TOL = 0.010                      # rad, 到达路径点判据
EXEC_COMMAND_SETTLE_TOL = 0.005             # rad, 上一条命令实际达到的判据
EXEC_TCP_POS_TOL = 0.010                    # m
EXEC_TCP_ANG_TOL = 0.05                     # rad
# 偏差上限必须大于单步最大关节增量 (0.20), 否则每步新命令都会触发假联锁;
# 超出该值视为外部干涉/失步.
EXEC_MAX_DEVIATION = 0.30                   # rad
# 单个路径点执行上限: 大范围中转 (肩部 ~3 rad) 按 0.2 rad/命令约需
# 5-10 s; 阶段一的 8 s 是单段目标, 不适用于流式多路径点.
EXEC_REACH_TIMEOUT = 20.0                   # s

# ═══════════════════════════════════════════════════════════════
# 释放约束 (06-09 §5.8)
# ═══════════════════════════════════════════════════════════════

RELEASE_POSE_CORRECTION_MAX = 0.010         # 允许的释放位姿修正量 (m)
RELEASE_ANGLE_CORRECTION_MAX = 0.05         # rad
RELEASE_SLIP_TOL = 0.010                    # 稳定窗口内 XY 漂移上限 (m)
RELEASE_SETTLE_STEPS = 15                   # 复用阶段一稳定窗口步数

# ═══════════════════════════════════════════════════════════════
# 主动停带、摩擦输送与稳定 (06-09 §10)
# ═══════════════════════════════════════════════════════════════

CONVEYOR_STOP_VEL_TOL = 0.005               # 带速回读上限 (m/s)
CONVEYOR_STOP_POS_TOL = 0.001               # 连续两步 pad 局部位移上限 (m)
CONVEYOR_STOP_CONFIRM_STEPS = 2
CONVEYOR_STOP_TIMEOUT = 3.0                 # s
CONVEYOR_STOP_MAX_LATENCY = 0.20            # 零速命令 → 实测停止上限 (s)
CONVEYOR_STOP_MAX_OVERRUN = 0.030           # 沿带面切线最大越程 (m)
CONVEYOR_STOP_OBSERVE_STEPS = 60            # 等待停止的仿真步上限
CONVEYOR_MATERIAL_STABLE_SPEED = 0.01       # m/s
CONVEYOR_MATERIAL_STABLE_STEPS = 5
CONVEYOR_MATERIAL_SETTLE_TIMEOUT = 3.0      # s
CONVEYOR_MAX_LATERAL_DRIFT = 0.010          # 停带窗口内横向漂移上限 (m)
CONVEYOR_MAX_HEIGHT_DRIFT = 0.010           # 停带窗口内高度漂移上限 (m)

# HYBRID_DYNAMIC 补偿: 只补"物理输送落后于带速"的差额, 不叠加固定步长.
COMPENSATION_LAG_TOL = 0.002                # 允许的每步落后量 (m)
COMPENSATION_MAX_STEP = base.CONVEYOR_MAX_COMPENSATION_STEP  # 0.01 m
COMPENSATION_MAX_CONSECUTIVE = 20           # 连续补偿步数上限, 超过记故障

# ═══════════════════════════════════════════════════════════════
# 运行期联锁与锁存 (06-09 §7)
# ═══════════════════════════════════════════════════════════════

SAFETY_STOP_CONFIRM_STEPS = 3
SAFETY_STOP_VEL_TOL = 0.010                 # m/s
SAFETY_POSE_DRIFT_TOL = 0.020               # 物料/载荷位姿漂移上限 (m)
SAFETY_TCP_DRIFT_TOL = 0.020                # TCP 偏离计划上限 (m)
SAFETY_LATCH_CODE = "SAFETY_LATCH"

# 运行期联锁验收用的受控障碍 (实验副本, 不进入生产工件)
RUNTIME_HAZARD_FAULT = "runtime_obstacle"
RUNTIME_HAZARD_SIZE = (0.08, 0.08, 0.08)
RUNTIME_HAZARD_ALIAS = "Fault_Runtime_Obstacle"
MOTION_FAULT_CHOICES = tuple(base.FAULT_CHOICES) + (RUNTIME_HAZARD_FAULT,)
# 旧阶段标签兼容别名; 新代码使用 MOTION_FAULT_CHOICES.
STAGE2_FAULT_CHOICES = MOTION_FAULT_CHOICES

# ═══════════════════════════════════════════════════════════════
# 阶段 2.01: 动作与轨迹优化 (06-10)
# ═══════════════════════════════════════════════════════════════

# 版本标识只写入运行证据, 不参与工件 phase 路由 (source_phase 仍为 stage2).
MOTION_OPT_VERSION = "2.01"

# 腕部分支: 用 q[4] (UR5 wrist2, Python 六元组下标 4) 相对奇异边界
# 0/±π 的归一化角判定. 2026-10-21 历史候选实测:
# 工具竖直构型 q[4]≈±π/2, 同分支安全候选 |q4n|≥1.39 rad; 近奇异候选
# 归一化后 0.147 rad, 由 0.30 rad 裕量拒绝. 不改场景关节限位.
WRIST_BRANCH_JOINT = 4
WRIST_BRANCH_MARGIN = 0.30

# 段内固定 q[0] (UR5 joint1/base axis): 仅用于几何上同 XY 的竖直段;
# 水平转运段允许 q[0] 参与, 不默认锁定. 锁定通过临时收窄 simIK 关节区间
# 并恢复原区间实现, 不是关闭场景关节或跳过碰撞检查.
Q0_LOCK_JOINT = 0
Q0_LOCK_IK_TOL = 0.010                      # simIK 区间半宽 (rad)
Q0_LOCK_TOL = 0.02                          # 候选/执行验收允许偏差 (rad)
# 默认锁定段: pick→lift (lift)、pre_place→place (place)、place→retreat.
# 2026-10-21 station/AGV 实测: 锁水平/对角段会迫使腕部跨支或让载荷扫过
# conveyor pad, 因此 TRANSFERRING 不锁 q[0]; 该段仍受腕部分支与逐段碰撞
# 检查约束.
Q0_LOCK_SEGMENTS = frozenset({"lift", "place", "retreat"})
Q0_LOCK_FALLBACK = True                     # 固定轴无解 → 同分支自由 IK

# 水平转运段仍允许 q[0] 参与 (XY 直线/绕行需要基座旋转); 不提供旧 2.02 的
# 路径策略开关; 直线失败时只允许同高度横向绕行段, 不自动改走未验证的关节
# 路径.

# 数值冗余点精简: 只删除段内共线且 FK 偏差在容差内的点;
# 接触/抬升/pre-place/detour/place/retreat 等语义点永不删除.
TRAJECTORY_COMPACTION_ENABLED = True
COMPACTION_TCP_POS_TOL = 0.001              # m
COMPACTION_TCP_ANG_TOL = 0.01               # rad
COMPACTION_SAMPLES = 5

# 逐段指标: 计划与执行均记录 TV/max step/点数/分支/最小距离.
MOTION_METRICS_ENABLED = True

# ═══════════════════════════════════════════════════════════════
# 06-15: 水平带载转运 (不是阶段工作包编号)
# ═══════════════════════════════════════════════════════════════

# 06-15 方案把带载路径固定为 LIFTING → TRANSFERRING → PLACING 三个运动状态:
# LIFTING 抬到 H_transfer, TRANSFERRING 保持高度/姿态水平移动, PLACING 法向
# 下探. 旧的 rise/transit 路径点及其策略/偏移/绕行开关已从配置移除, 因此
# 版本标识改为 transfer_trajectory_version, 只写入运行证据与工件契约,
# 不参与 dispatch. 该标识刻意不使用 2.0x, 避免与阶段工作包编号冲突.
TRANSFER_TRAJECTORY_VERSION = "06-15"

# 8.3.3 有界整段候选选择: 每个笛卡尔采样层保留有限候选, 相邻层只在
# check_segment 通过时连边; beam/dynamic-programming 在整段上选链, 而不是
# 每层取第一个安全解. 默认 greedy 保持 2.01 行为, 由 A/B 决定是否切换.
CARTESIAN_CHAIN_SEARCH_CHOICES = ("greedy", "beam")
CARTESIAN_CHAIN_SEARCH = "greedy"           # 待实测冻结
CARTESIAN_BEAM_WIDTH = 8                    # 每层保留的候选链数 (06-10 §8.5)
CARTESIAN_LAYER_CANDIDATES = 6              # 每层候选上限 (沿用 IK 候选数)
CARTESIAN_CHAIN_MAX_NODES = 512             # 单段整链搜索节点上限

# 8.3.4 分层代价 (首轮实验初值, 不是最终常数):
# J = w_tv·TV_all + w_q0·TV(q[0]) + w_q3·TV(q[3])
#     + w_b·B_all + w_a·A_all
# B_all = Σ|q[k+1]-2q[k]+q[k-1]| (折返/曲率代理);
# A_all = Σ((q[k+1]-2q[k]+q[k-1]) / dt²)² (按采样时间归一化).
# 有限位关节不做 wrap; q[3] 是 UR5 joint4/Wrist 1 (Python 0-based).
CHAIN_COST_WEIGHT_TV = 1.0
CHAIN_COST_WEIGHT_Q0 = 0.5
CHAIN_COST_WEIGHT_Q3 = 0.5
CHAIN_COST_WEIGHT_B = 0.2
CHAIN_COST_WEIGHT_A = 0.2
CHAIN_COST_SAMPLE_DT = 1.0                  # 规划采样单位时间 (s)

# 8.3.5 平滑与时间参数化: 选链之后才处理; 任何改变 q 路径的平滑都必须
# 重新执行全段 FK/分支/载荷/碰撞复核, 失败则恢复原路径. 默认关闭,
# 执行速度/加速度/jerk 峰值与 RMS 默认记录 (只测量, 不改变轨迹).
TRAJECTORY_SMOOTHING_ENABLED = False        # 待实测冻结
TRAJECTORY_SMOOTHING_PASSES = 1
TRAJECTORY_SMOOTHING_WEIGHT = 0.25          # q_i ← (1-2w)q_i + w(q_{i-1}+q_{i+1})
EXECUTION_PROFILE_ENABLED = True

# 8.3.1 可诊断基线: 逐 waypoint 导出 q/TCP/载荷位姿/分支/净空; 执行侧
# 导出实际下发与实测采样 (超出上限时等间隔降采样并标记).
PLAN_TRACE_ENABLED = True
PLAN_TRACE_MAX_POINTS = 400
EXECUTION_TRACE_ENABLED = True
EXECUTION_TRACE_MAX_SAMPLES = 2000
