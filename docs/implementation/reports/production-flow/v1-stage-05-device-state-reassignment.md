---
title: 阶段 5 设备状态与未启动工序改派实施报告 — WP2/WP3
type: report
status: review
created: 2026-12-08
updated: 2026-12-08
scope: v1 UFLOW / 业务阶段 5 / 设备状态 / 未启动工序改派 / 纯逻辑 + focused AGV 工序
related:
  - ../../plans/production-flow/v1-stage-05-remaining-work.md
  - ../production-flow/v1-stage-05-finite-recovery.md
  - ../../archive-plans/production-flow/v1-stage-05-finite-recovery-implementation.md
  - ../../../wiki/06-工业案例/柔性车间/当前规划/06-23-混线生产阶段5调度优化与设备状态.md
  - ../../evidence/production-flow/v1_stage5_device_state_reassignment_20261208.json
---

# 阶段 5 设备状态与未启动工序改派实施报告 — WP2/WP3

本报告记录
[阶段 5 剩余工作](../../plans/production-flow/v1-stage-05-remaining-work.md)
WP2（有证据来源的设备状态）和 WP3（只对尚未启动的工序局部改派）的实现结果。
WP0/WP1 见[阶段 5 基线与调度观测报告](v1-stage-05-finite-recovery.md)，
完整原始方案见
[阶段 5 完整方案（归档）](../../archive-plans/production-flow/v1-stage-05-finite-recovery-implementation.md)。

结论：**WP2 和 WP3 已完成领域/应用层实现并通过纯测试；WP3 的 focused
仿真已通过一个 AGV 工序及其物料提交验证（初始选 `cart_2`，故障后撤销并
改派 `agv_1`，agv_1 完成 A→D 空载调机和 D→E 载货路线，`transport_DE`
DONE，无冻结/中止）；既有 single `full_flow` 对照通过（1 FINAL、父 UID
`[1,3]`、11 条派工决策、0 次重派、无安全锁存），正常固定映射未变。
WP6（规则调度代价）因缺少已登记的业务目标和固定样本对照仍未实施。**
不能把本报告解释为真实设备故障、完整载荷转移或阶段 5 全部业务用例已验收。

## 1. 实现范围

| 工作包 | 状态 | 交付 |
|---|---|---|
| WP2 设备状态 | 已实施（纯逻辑） | `DeviceState`/`DeviceStateRegistry`、候选状态筛选、协调器状态接线与事件 |
| WP3 未启动工序改派 | 已实施（纯逻辑 + focused AGV 工序） | `OperationRuntime.revoke_selection()`、`TaskQueue.withdraw()`、协调器撤销/重选与 `SCHEDULE_REASSIGN` 事件 |
| WP6 规则调度代价 | 未实施 | 仅保留在活动规划；不改变现有排序 |

本轮没有新增 CLI/API 参数、场景文件字段或受保护工件；设备状态由
`RunCoordinator.set_device_state()` 这一程序化输入写入，供测试和后续 focused
harness 使用。`simulation/config.py` 的冻结常量、场景 `config_digest` 和
订单 DAG digest 均未改变。

## 2. WP2：有证据来源的设备状态

### 2.1 领域模型

`src/flexible_factory/domain/scheduling.py` 新增：

| 对象 | 语义 |
|---|---|
| `DEVICE_STATE_AVAILABLE/FAULTED/OFFLINE` | 设备可接单状态；**不包含 BUSY** |
| `DEVICE_STATE_SOURCES` | 可信来源集合：`static_catalog`、`fault_injection`、`operator` |
| `DeviceState` | 设备、状态、来源、观测仿真时间、可选 `valid_until`、原因和证据；`check()` 返回阻断原因 |
| `DeviceStateRegistry` | 状态唯一可变持有者；按仿真时间单调更新，拒绝倒序证据和 BUSY |
| `SchedulingSnapshot.device_states` | 调度只读投影；缺失条目视为未知 |
| `SchedulingSnapshot.device_state_error()` | 返回 `DEVICE_STATE_UNKNOWN/EXPIRED/SOURCE_UNTRUSTED/FAULTED/OFFLINE` 等可追踪原因 |

状态筛选插入候选评估第 2 步：未知、证据过期、来源不可信、故障和停用都
不得接单并显式记录原因。`busy_devices` 仍由协调器从活动 execution 和资源
owner 派生，不写入 registry，避免形成第二份可变忙状态。

### 2.2 协调器接线

- 启动时为目录内全部设备写入 `AVAILABLE` 基线，来源 `static_catalog`，
  语义是“未登记故障”，不是健康遥测；调用方注入的 registry 中已有状态不被覆盖。
- `RunCoordinator.set_device_state(device_id, state, source=..., reason=...,
  sim_time=..., valid_until=..., evidence=...)` 写入状态并发出
  `DEVICE_STATE` 事件；未知设备、BUSY、倒序或早于观测时间的 `valid_until` 拒绝。
- `_poll_unit()` 在启动前复核设备状态，故障/未知设备不启动任务并记录等待；
  `_poll_agv()` 在无活动航线时跳过不可接单车辆。
- 决策记录 `snapshot_summary` 增加设备状态数量；`summary()["scheduler"]`
  输出状态历史、可信来源和策略版本；`acceptance()` 输出
  `device_state_policy_version`。
- `NOT_MODELED_DIMENSIONS` 由 `device_health` 调整为
  `device_health_detail`，表示可接单状态已建模，但磨损/温度等细粒度健康
  仍未建模；`tool_payload` 和 `pose_envelope` 保持未建模。

### 2.3 策略版本

| 版本 | 值 | 说明 |
|---|---|---|
| `SCHEDULER_POLICY_VERSION` | `v1_scheduler_20261208` | 候选筛选增加设备状态 |
| `DEVICE_STATE_POLICY_VERSION` | `v1_device_state_20261208` | 状态取值、来源、过期和证据字段 |
| `REASSIGNMENT_POLICY_VERSION` | `v1_reassignment_20261208` | 撤销/重选条件和事件语义 |

三个版本均只出现在快照、事件、报告和代码常量中，不进入场景工件
`config_digest`。

## 3. WP3：只对尚未启动的工序局部改派

### 3.1 领域生命周期

`OperationRuntime.revoke_selection()` 只在以下条件全部满足时撤销：

- 实例处于 `PENDING`/`WAITING`，未启动、无 `started_sim_time`；
- `attempts == 0`，无 `execution_id` 证据，无已登记资源；
- 已选定设备仍在 recipe 候选中；
- 模板候选集合和前驱集合未变化。

撤销不改物料账本、不增加 attempt，把实例退回 `PENDING` 并清空
`selected_device_id`/`dispatched`/`waiting_since`；证据中追加
`revocations`（旧设备、状态、资源 owner、原因、策略版本）。已选择设备后
重复撤销是幂等的，不会重复写证据；`RUNNING` 工序明确拒绝。

`TaskQueue.withdraw()` 只撤下 `PENDING/WAITING` 的队列投影，并记录
`withdrawals`；运行时实例仍是唯一状态所有者。

### 3.2 协调器撤销与重选

`_dispatch_ready()` 在每次派工前执行 `_revoke_unavailable_selections()`：

1. 找出已选设备但状态不可接单、尚未启动的实例；
2. 应用层复核：队列投影存在且为 PENDING/WAITING、没有控制器/活动航线、
   资源表无本任务 owner、物料仍在模板输入区域且类型匹配；
3. 不满足条件时发出一次 `SCHEDULE_REASSIGN_REFUSED`，保留选择和任务，
   不冻结、不改写终态；
4. 满足条件时撤销选择、撤下任务投影和为旧车辆创建且未启动的空载调机，
   记录待重派；
5. 该实例因带撤销证据而使用 recipe 全集候选重新筛选；固定分工仍决定
   首次选择，只有已撤销的实例才允许已验收备选进入筛选；
6. 选中新设备后发出 `SCHEDULE_REASSIGN`，记录旧/新设备、故障证据、
   `revoke_result=REVOKED`、资源 owner、旧任务 ID、attempt 数、延后原因
   和 `REASSIGNMENT_POLICY_VERSION`；
7. 找不到候选时保持 `PENDING` 和可观察等待，不自动标成功/失败；重复
   tick 不会重复撤销或重复 claim。

若固定车辆在**首次筛选前**已不可接单（例如启动时 `cart_2` 就是
`FAULTED`），没有旧选择和队列投影可撤销。协调器此时直接使用 recipe 全集
候选，由状态筛选拒绝固定车辆并选择已验收备选；`SCHEDULE_REASSIGN` 的
`revoke_result` 标记为 `NO_PRIOR_SELECTION`，`old_device_id` 记录固定车辆，
`withdrawn_task_id` 和 `resource_owner` 为空，不增加 attempt、不改物料账本。
固定车辆可用时仍只保留固定分工候选，正常映射不变。

`SCHEDULE_REASSIGN` 事件与 WP1 `recompute_order_metrics()` 的重派统计
（`reassignment_count`/`reassignment_reasons`）直接对接。

### 3.3 执行车辆一致性

改派后的运输任务在以下位置按**任务实际车辆**解析，而不是固定分工：
`_task_vehicle_id()`、资源 owner、`_poll_agv()` 请求过滤、`_start_transport()`
车辆一致性校验、臂-车托盘校验和放置点计算。下游臂工序若其前驱运输已
改派，则使用前驱实际选定的车辆。正常路径仍回退固定分工，不改变 single/
dual 的首次选择。

## 4. Focused 仿真验证

执行日期：2026-12-08。CoppeliaSim 4.10.0.0，当前 `v1/L5_UFLOW/v005_20261117_110924`，
dual 车队。focused 入口：
`tests/test_v1_stage5_reassignment_sim.py`（需要 `FLEXIBLE_FACTORY_SIM=1`）。

场景与步骤：

1. 把 `cart_2` 移到停车位（不参与本次物理移动），避免它停在 dock D 阻挡
   `agv_1`；
2. 直接实例化支架路线，把 `PART_DE` 物料放在 `agv_1` 托盘，逻辑提交 D 工序
   （不执行 D 臂取放）；
3. 首次派工按 dual 固定分工选中 `cart_2`；
4. 注入 `cart_2=FAULTED`（来源 `fault_injection`，带原因和证据）；
5. 重新派工：撤销未启动选择、撤下队列投影、重选 `agv_1`；
6. 由协调器步进，直到 `transport_DE` 提交或冻结/超时。

结果：

| 指标 | 值 |
|---|---|
| 初始选择 | `cart_2` |
| 改派事件 | 1 条 `SCHEDULE_REASSIGN`，`cart_2 → agv_1`，`reason=DEVICE_STATE_FAULTED` |
| 撤销时 attempts | 0 |
| 运输工序终态 | `DONE`，`attempts=1`，`selected_device_id=agv_1`，提交于 84.65 s |
| 步数 / 墙钟 / 仿真时间 | 1694 / 106.6 s / 84.7 s |
| 空载调机 | `agv_1` A→D，`stop_error=0.019600 m`，61.45 s |
| 载货路线 | `agv_1` D→E，`stop_error=0.019683 m`，`material_slip=0.007295 m`，23.15 s |
| 冻结 / 中止 | 无 / 无 |

未覆盖：D 臂取放、E 臂卸载与 `FINAL` 合流未执行；载荷由测试直接放在
`agv_1` 托盘，不使用瞬移改账本；`cart_2` 被移开后处于停车位，不代表真实
故障现场的载荷/阻挡状态。本次 focused 走“先选 `cart_2`、再故障、撤销重选”
路径；首次筛选前固定车辆已不可用的直接回退只由纯测试覆盖。该结果只证明
“未启动运输撤销并改派后，目标车辆可完成单段载货路线和物料提交”，不是
完整业务用例验收。

## 5. 既有 `full_flow` 对照

执行日期：2026-12-08。CoppeliaSim 4.10.0.0，当前 `v1/L5_UFLOW/v005_20261117_110924`，
single 车队，既有入口：
`FLEXIBLE_FACTORY_SIM=1 python -m pytest -q tests/test_v1_stage4_scheduler_sim.py -s`。
结果 **1 passed in 1315.81 s（21:55）**，运行证据：
`docs/implementation/runs/v1_stage4_full_flow_20261208_100916.json`（Git 忽略）。

| 指标 | 结果 |
|---|---|
| 步数 / 墙钟 / 仿真时间 | 6721 / 1245.1 s / 336.05 s |
| 完成 / 冻结 / 中止 | `finished=true` / 无 / 无 |
| FINAL 数 / 父 UID | 1 / `[1, 3]` |
| `unpaired_semi_ce` / `loaded_routes` | 1 / 2 |
| `graph_complete` / `tasks_done` | true / true |
| `route_ok` / `scheduler_ok` | true / true |
| 资源释放 / 安全锁存 | true / 无 |
| 派工决策 | 11，全部 `v1_scheduler_20261208` |
| `SCHEDULE_REASSIGN` / 拒绝 | 0 / 0 |
| `not_modeled` | `device_health_detail`、`tool_payload`、`pose_envelope` |

该对照确认：设备状态筛选默认全部可用时，不改变既有固定映射、决策数量、
FINAL 父子关系和互锁；没有触发任何重派。它不覆盖故障改派路径本身（由
第 4 节 focused 仿真覆盖），也不覆盖真实设备故障或完整载荷转移。

## 6. 测试与验证

执行日期：2026-12-08。纯测试未启动 CoppeliaSim；focused 仿真见第 4 节。

| 命令 | 结果 |
|---|---|
| `python -m pytest -q tests/test_v1_scheduling.py tests/test_v1_operation_runtime.py tests/test_v1_coordinator_scheduler.py tests/test_v1_stage5_baseline.py` | **59 passed** |
| `python -m pytest -q` | **958 passed, 10 skipped** |
| `FLEXIBLE_FACTORY_SIM=1 python -m pytest -q tests/test_v1_stage5_reassignment_sim.py -s` | **1 passed in 178.31 s**（focused 仿真，见第 4 节） |
| `FLEXIBLE_FACTORY_SIM=1 python -m pytest -q tests/test_v1_stage4_scheduler_sim.py -s` | **1 passed in 1315.81 s**（既有 `full_flow` 对照，见第 5 节） |

10 个跳过项是纯测试环境中需要 `FLEXIBLE_FACTORY_SIM=1` 的
CoppeliaSim/ZMQ 用例（含本轮新增 focused 入口）；本轮没有把它们计为
纯测试通过，focused 与 full_flow 结果单独记录。

新增/更新用例覆盖：

| 文件 | 覆盖 |
|---|---|
| `tests/test_v1_scheduling.py` | 可接单→故障→可接单、未知/过期/来源不明阻止派工、BUSY 不写入状态、状态证据倒序拒绝、故障固定车辆回退到 recipe 备选、候选设备 dock 条件 |
| `tests/test_v1_operation_runtime.py` | 合法撤销、幂等、启动后拒绝、已登记资源拒绝、候选变化拒绝、撤销后重新 claim/select |
| `tests/test_v1_coordinator_scheduler.py` | 协调器状态故障→恢复、双车 transport_DE 撤销/重选、首次筛选前固定车辆不可用的直接回退、`SCHEDULE_REASSIGN` 字段与指标、无可行备选可观察等待、资源占用拒绝、RUNNING 不改派、正常 dual 仍选 cart_2、未知设备拒绝 |
| `tests/test_v1_stage5_baseline.py` | 故障状态（而非 `bound=False` 静态代理）下 recipe 全候选选择 agv_1；归档基线重算不变 |
| `tests/test_v1_stage5_reassignment_sim.py` | focused 仿真：dual 首次选 cart_2、故障撤销、agv_1 完成 A→D/D→E 与运输提交；默认 skip |
| `tests/test_v1_stage4_scheduler_sim.py` | 适配 `not_modeled` 新字段；既有 single full_flow 对照通过 |

全量纯测试同时覆盖既有 `full_flow` dry-run、订单执行、验收投影、指标和
模块边界，证明正常固定映射未被状态筛选改变。

## 7. 未覆盖与边界

- **实机范围有限**：WP3 focused 仿真已执行并通过一个 AGV 工序，single
  `full_flow` 对照也已通过；但设备状态由程序化输入注入，不是真实故障源；
  D/E 臂和完整载荷转移未执行。
- **物理一致性未验收**：`transport_DE` 首次由 `cart_2` 选定时，支架由 D
  工序放到 `cart_2` 托盘；改派 `agv_1` 后，纯逻辑按“物料在 `agv` 区域”
  继续，focused 测试直接把物料放在 `agv_1` 托盘并把 `cart_2` 移到停车位。
  真实托盘归属、`cart_2` 占位对 `agv_1` 停靠的阻挡、载荷转移均未验证。
  首轮不包含执行中设备停用、轮式物理控制或自动载荷转移。
- **状态源范围窄**：只有 `static_catalog`/`fault_injection`/`operator`
  三个可信来源；没有健康遥测、维护数据或过期自动刷新。未知状态默认阻止
  派工，因此正常运行依赖启动基线；不能把基线描述为实时健康。
- **下游臂-车车辆传播**：逻辑上按前驱运输实际车辆解析，但该传播只在
  pure dry-run 中验证，未做 focused IK/碰撞/托盘验收。
- **改派范围**：已选设备的实例只处理尚未启动的；首次筛选前固定车辆不可用
  会直接回退到 recipe 全候选（`NO_PRIOR_SELECTION`）。没有多候选自动重排、
  跨订单学习或全局最优。
- **WP6 未实施**：没有新增规则代价、aging、due time 或设备队列因素；
  现有排序键保持不变。
- **未接入 CLI/API/场景文件**：没有新增用户可见的故障注入参数；后续
  实机验收需由 focused harness 调用 `set_device_state()` 或另立接线方案。
- **未执行项不得计为通过**：本报告证明 WP2/WP3 的领域/应用层行为、回归
  测试、focused AGV 工序改派和默认 single `full_flow` 映射不变；不证明
  完整业务用例、真实设备故障注入或完整载荷转移。

## 8. 证据与文件

正式证据：
[v1_stage5_device_state_reassignment_20261208.json](../../evidence/production-flow/v1_stage5_device_state_reassignment_20261208.json)。

原始运行输出（Git 忽略，供追溯）：
`docs/implementation/runs/v1_stage5_reassignment_focus_20261208_101241.json`（focused）
和 `docs/implementation/runs/v1_stage4_full_flow_20261208_100916.json`（single
`full_flow` 对照）。

主要代码改动：

| 层 | 文件 |
|---|---|
| 领域调度 | `src/flexible_factory/domain/scheduling.py` |
| 工序运行时 | `src/flexible_factory/domain/operation_runtime.py` |
| 任务队列 | `src/flexible_factory/domain/tasks.py` |
| 应用协调 | `src/flexible_factory/application/coordinator.py` |
| 版本常量 | `src/flexible_factory/spec.py` |
| 测试 | `tests/test_v1_scheduling.py`、`tests/test_v1_operation_runtime.py`、`tests/test_v1_coordinator_scheduler.py`、`tests/test_v1_stage5_baseline.py`、`tests/test_v1_stage4_scheduler_sim.py` |