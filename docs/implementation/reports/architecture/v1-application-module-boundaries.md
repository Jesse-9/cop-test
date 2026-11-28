---
title: 应用编排模块边界整理实施报告 — 运行快照端口与验收只读投影
type: report
status: review
created: 2026-11-27
updated: 2026-11-27
scope: src/flexible_factory/application 与 persistence 运行记录边界
---

# 应用编排模块边界整理实施报告

本报告记录
[应用编排模块边界整理规划](../../archive-plans/architecture/application-module-boundaries.md)
WP0–WP4 的实施结果。目标是在不改变唯一 CLI、单一仿真 worker、
`Stage4Coordinator.step()` 唯一 tick owner、数据库 schema 和公开 CLI/API 契约的
前提下，迁移一个运行记录职责和一个验收只读职责，并按证据收紧跨层导入。

结论：WP0–WP3 已实施，WP4 复核结论为“其余大模块暂不拆分”。运行快照 DTO、
应用层 mapper、`RunRecorderPort` 接口形状和四个验收纯函数已落地；
`RunRecorder` 只消费 `RunSnapshot`，不再读取协调器私有字段。全量纯测试
`uv run pytest -q -rs` 为 **843 passed / 8 skipped**；8 个 skip 均为需要
`FLEXIBLE_FACTORY_SIM=1` 与 CoppeliaSim 4.10（ZMQ 23000）的 focused 实机用例。
本轮未改控制器、场景对象、tick 顺序、碰撞判据、订单 DAG 或场景工件，因此
**未执行** CoppeliaSim 验收，也不宣称实机行为变化。

## 1. WP0：冻结现状与职责/状态所有权盘点

### 1.1 基线

- 分支 `feat/run-recording`，基线提交 `45c6dee`；工作区当时只有未跟踪的
  `.codex/`，未覆盖或回退任何用户改动。
- 当前 v1 工件指针为 `docs/scene_artifacts/v1/current.json` →
  `v1/L5_UFLOW/v005_20261117_110924`（manifest digest
  `dad067e45ead119936351034ca21b27954cbb1f37676bbd6fecbf95741ab4861`）；
  本轮未修改任何场景工件或 `current.json`。
- 未修改 `docs/scene_artifacts/`、`docs/path_library/`、场景工件或
  `config_digest()`/`layout_digest()` 的输入。
- 实施前聚焦基线命令与结果：

  ```bash
  uv run pytest -q tests/test_v1_import_boundary.py tests/test_v1_run_records.py \
    tests/test_v1_coordinator_dag.py tests/test_v1_coordinator_executors.py \
    tests/test_v1_coordinator_process.py tests/test_v1_coordinator_scheduler.py \
    tests/test_v1_order_failure_isolation.py tests/test_v1_order_runner_units.py \
    tests/test_v1_order_execution.py tests/test_v1_order_persistence.py \
    tests/test_v1_assembly_mvp.py tests/test_v1_db_dashboard.py \
    tests/test_v1_stage5_baseline.py
  # 101 passed
  ```

### 1.2 coordinator 职责与状态所有权

| 职责组 | 主要方法 | 状态所有者 | 主要测试 |
|---|---|---|---|
| 来源与 UID 创建 | `_poll_sources`、`_poll_order_sources`、`_spawn_source` | coordinator `_next_uid`；`MaterialRegistry`；`simulation.MaterialManager` 物理句柄 | `test_v1_coordinator_dag`、`test_v1_coordinator_process`、`test_v1_order_foundation` |
| ready 派工 | `_dispatch_ready`、`_scheduling_snapshot`、`_operation_view`、`_device_views` | `OperationRuntime`（claim/select）；`domain.scheduling` 只算决策 | `test_v1_coordinator_scheduler`、`test_v1_scheduling` |
| arm 执行 | `_poll_unit`、`_start_unit_task`、`_verify_unit_task`、`_commit_unit_result` | `ArmExecutor` 执行句柄；`OperationRuntime` 生命周期 | `test_v1_coordinator_executors`、`test_v1_execution_arm`、`test_v1_stage2_arm_sim` |
| AGV/路线 | `_poll_agv`、`_agv_move_requests`、`_start_transport`、`_launch_route`、`_advance_route`、`_after_route` | `AgvExecutor` + `VehicleRuntime`；`ResourceTable`；`OperationRuntime` | `test_v1_coordinator_executors`、`test_v1_execution_agv`、`test_v1_stage2_agv_sim`、`test_v1_stage4_scheduler_sim` |
| 提交与 join | `_commit_operation`、`_check_join`、`_check_order_joins`、`_execute_order_join` | `MaterialRegistry` 物料账本；`OperationRuntime` 提交 | `test_v1_coordinator_dag`、`test_v1_domain_materials`、`test_v1_order_failure_isolation` |
| 失败/freeze | `_handle_unit_failure`、`_apply_node_failure`、`_global_failure`、`_freeze`、`_timeout_check` | `domain.failures` 分类；coordinator 冻结/中止状态 | `test_v1_order_failure_isolation`、`test_v1_coordinator_executors` |
| 汇总/验收 | `summary`、`acceptance`、`_scheduler_acceptance`、`_priority_acceptance`、`_no_preemption`、`_max_concurrent_tasks` | 只读投影；coordinator 事件/决策/路线历史 | `test_v1_coordinator_dag`、`test_v1_coordinator_scheduler`、`test_v1_stage4_scheduler_sim`、`test_v1_acceptance_projection` |
| 运行记录 | `RunRecorder.start`、`RunRecorder.finish`、`_write_children` | persistence 事务；运行记录表 | `test_v1_run_records`、`test_v1_run_snapshot`、`test_v1_order_persistence`、`test_v1_assembly_mvp` |

`sim.step()` 在 v1 协调器路径中仍只有两处：`Stage4Coordinator.step()` 与
`Stage4Coordinator._settle_step()`。执行适配器、新增端口、mapper 和验收函数均
不调用 `sim.step()`；`test_v1_execution_boundary.py` 继续约束适配器。

### 1.3 迁移单元选择

按“单一状态所有者、只读、无需复制生命周期状态”的门槛，本轮选择：

1. **运行记录投影**：把 `RunRecorder._write_children()` 读取的协调器字段迁移到
   应用层 mapper，persistence 只消费不可变快照；
2. **验收只读投影**：把四个无状态验收判定从 coordinator 移入
   `application.acceptance`，状态仍由 `OperationRuntime`/`TaskQueue`/
   `ResourceTable`/`MaterialRegistry` 唯一拥有。

未选择来源计划、AGV 派车请求和 `summary()` 整体提取：它们分别需要 UID 写入、
可变任务对象或大量协调器字段，触及规划的停止条件。

## 2. WP1：运行快照 DTO、应用 mapper 与记录端口

### 2.1 新增模块

| 文件 | 职责 |
|---|---|
| `src/flexible_factory/application/ports/__init__.py` | 端口/DTO 统一导出，不导入 persistence 或 simulation |
| `src/flexible_factory/application/ports/run_recorder.py` | `MaterialSnapshot`、`OperationSnapshot`、`GenealogyEdge`、`ResourceEventSnapshot`、`RunEventSnapshot`、`RunSnapshot`、`RunRecorderPort`、结果 TypedDict 和 `RUN_SNAPSHOT_VERSION` |
| `src/flexible_factory/application/run_snapshot.py` | 从协调器最终状态组装快照；谱系边归属解析；`finish_run_record()` 统一保持“写库失败不抛出”语义 |

`RUN_SNAPSHOT_VERSION = "v1_run_snapshot_20261127"` 钉住快照字段契约；它不写入
数据库，数据库 schema 仍由 Alembic revision 管理，`RUN_RECORD_VERSION` 保持
`v1_run_records_20261105` 不变。修改快照字段、事件顺序或谱系语义时必须递增快照
版本并在报告记录。

### 2.2 边界与不变式

- 快照只含普通冻结数据：无 SQLAlchemy session、CoppeliaSim handle、协调器引用；
  证据字典和事件 detail 在构造时复制。
- 事件顺序沿用运行期对象顺序：协调器事件在前、物料事件在后；
  `RUN_START`/`RUN_END` 仍由记录适配器在写入时追加并做稳定排序。
- 谱系边工序归属沿用旧实现：优先模板等于 `recipe.join_operation_id` 且输出包含
  子 UID 的实例，否则回退到首个输出该 UID 的实例。
- `material_instance`、`operation_instance`、`operation_instance_input/output`、
  `material_genealogy`、`resource_event`、`run_event` 的列、事务边界和查询 API
  不变；`CANCELLED → BLOCKED + evidence.cancelled_state` 仍由 persistence schema
  映射负责。
- `RunRecorder.finish(snapshot, summary)` 在快照 `run_id` 非空且与 recorder 不一致
  时拒绝写入并只标记运行 FAILED，避免把一次运行事实写到另一条运行记录。
- mapper 抛错时 `finish_run_record()` 仍调用 `recorder.finish(None, summary,
  error=...)`，运行记录不会停留在 `RUNNING`。
- `persistence.runs` 仅在 `TYPE_CHECKING` 下引用端口 DTO；运行期导入边界仍满足
  “persistence 不导入 application”。`RunRecorder` 以结构化方式满足
  `RunRecorderPort`，因为现有包结构允许 `application → persistence`，不允许反向
  运行时依赖。
- 数据库表、Q1–Q4 查询语义和写库失败语义沿用
  [运行记录实施报告](../data-platform/v1-run-record-persistence.md)；本轮只改变
  应用层到 persistence 的输入形状，不改变记录事实和查询结果。

### 2.3 调用方调整

- `application/run.py`、`application/order_runner.py` 改为
  `finish_run_record(...)`；`run_scenario_v1` 的 `run_recorder` 参数标注为
  `RunRecorderPort`。
- 测试中的记录夹具改用 `build_run_snapshot(...)`：
  `test_v1_run_records.py`、`test_v1_order_persistence.py`、
  `test_v1_assembly_mvp.py`。`test_v1_db_dashboard.py` 的空快照路径保持兼容。

## 3. WP2：验收只读投影

新增 `src/flexible_factory/application/acceptance.py`：

| 函数 | 输入 | 输出 | 原 coordinator 方法 |
|---|---|---|---|
| `scheduler_acceptance(decisions, instances, executor_kind_of, waits=0)` | 调度决策、工序实例、模板执行类别解析 | `(ok, detail)` | `_scheduler_acceptance` |
| `priority_acceptance(decisions)` | 运输派工决策 | `(ok, rows)` | `_priority_acceptance` |
| `no_preemption(events, route_history)` | 运行事件、AGV 路线历史 | `bool` | `_no_preemption` |
| `max_concurrent_tasks(tasks, now)` | 任务时间线、当前仿真时间 | `int` | `_max_concurrent_tasks` |

协调器保留同名私有方法和 `acceptance()` 场景分支，只做显式参数/返回值委托；
`decisions`、`waits`、事件和路线历史仍是协调器持有的唯一数据。模板查找仍由
`Stage4Coordinator._template()` 唯一决定，`_executor_kind()` 只暴露只读类别，
避免在验收模块复制订单/配方查找规则。

以下内容明确保留在 coordinator，不满足抽取门槛：

- `summary()` 需要读取工序、任务、资源、物料、车队、事件、指标等大量运行期
  字段，整体外移会形成代理层或第二份状态；按规划停止条件不提取。
- `acceptance()` 的场景分支（`full_flow`/`staggered`/AGV/传送带故障等）仍直接
  使用队列、账本、注入记录和冻结状态，保留原位。
- `_agv_move_requests()` 返回需要继续驱动状态迁移的实际 `Stage4Task`；
  外移需要可变任务视图和回映射，未发现足够的维护收益。
- `_poll_sources()`/`_spawn_source()` 持有 UID 计数器和物理生成动作，不能在不
  复制状态的前提下拆出。

## 4. WP3：应用层跨层依赖复核

逐项判断 `application` 对 `simulation`、`persistence` 的导入：

| 路径 | 判定 | 处理 |
|---|---|---|
| `application/run.py`、`order_runner.py`、`lifecycle.py`、`coordinator.py` 的 simulation 装配 | 用例装配所需依赖 | 保留 |
| `application/catalog.py` 的 `simulation.device_binding` | 静态设备绑定是目录 seed 的数据来源 | 保留 |
| `application/report.py`、`orders.py`、`catalog.py`、`knowledge.py` 的 persistence | 用例仓储/只读查询装配 | 保留 |
| `application/orders.py` 从 `simulation.transport_fleet` 读取 `FLEET_MODES`/`normalize_fleet_mode`/`FLEET_POLICY_VERSION` | 为读取领域策略常量/校验造成的实现泄漏 | 改为从 `domain.fleet_policy` 导入 |
| `application/coordinator.py` 从 `simulation.transport_fleet` 读取 `FleetConfig` | 同上 | 拆为 `domain.fleet_policy.FleetConfig` + simulation 运行时类型 |
| `application/run.py` 的 `FleetConfig` | 同上 | 改为 `domain.fleet_policy` |
| `api/server.py` `_health` 的 `FLEET_MODES`/`FLEET_POLICY_VERSION` | 传输层读取领域策略常量 | 改为 `domain.fleet_policy` |
| `api/server.py` `_health` 的 `PATH_REUSE_MODES` | 延迟、异常兜底的部署解耦读取 | 保留；改为 application 导出会把仿真依赖提前到健康检查路径 |
| `api/server.py` 顶层导入 `application.orders`、domain/persistence 错误 | 用例调用与错误映射 | 保留 |

新增运行时导入边界断言（`tests/test_v1_import_boundary.py`）：

- `application.ports` 不导入 persistence、simulation、SQLAlchemy/Alembic/SQLite；
- `application.run_snapshot` 不导入 persistence 或 simulation；
- 导入 `api.server` 不加载 simulation 或 coordinator；
- 导入 `application.orders` 不加载 simulation；
- 原有 domain/simulation/persistence/CLI 边界测试保持不变。

## 5. WP4：剩余大模块复核

| 模块 | 规模（行） | 结论 | 依据 |
|---|---:|---|---|
| `application/lifecycle.py` | 1125 | 暂不拆分 | 工件生命周期、运行锁和启动准入耦合于同一状态机；`prepare_start` 是唯一启动校验点，拆分需新的生命周期契约和实机验收 |
| `application/orders.py` | 1064 | 暂不拆分 | 订单定义、版本、worker、API 服务边界尚未出现重复错误模型；worker 线程本身是运行边界 |
| `domain/operation_runtime.py` | 1327 | 暂不拆分 | 唯一工序实例/依赖状态所有者；拆图与运行时会使生命周期写入出现两个入口 |
| `simulation/scene.py` | 959 | 暂不拆分 | 场景句柄/别名/契约校验与工件布局绑定；拆分不改变职责，反而增加跨模块句柄查询 |
| `simulation/unit_controller*.py` | 921+1363+1034 | 暂不拆分 | 基础/运动/双站/UFLOW 分层已按继承与覆盖点收敛；运动安全、停带测量已有共享模块，继续拆分缺少独立测试隔离证据 |
| `application/coordinator.py` | 2934（本次 −75） | 保持整体编排 | 仍拥有 tick 顺序、资源申请、提交、冻结和状态收敛；只迁移了 WP1/WP2 两个经证据选定的只读职责 |

`application/planner.py` 的候选搜索/校验/后处理拆分已有
[仿真代码优化报告](../simulation/v1-simulation-code-optimization.md)记录，本轮不重复。

## 6. 验证

| 命令 | 结果 |
|---|---|
| 实施前聚焦基线（见 §1.1） | 101 passed |
| `uv run pytest -q tests/test_v1_run_snapshot.py tests/test_v1_acceptance_projection.py tests/test_v1_run_records.py tests/test_v1_import_boundary.py` | 44 passed |
| 广域聚焦回归（coordinator、executor、订单运行、失败隔离、运行记录、assembly_mvp、dashboard、stage5、order_sim） | 124 passed / 4 skipped |
| `uv run pytest -q -rs`（全量） | **843 passed / 8 skipped**（跳过均为 `FLEXIBLE_FACTORY_SIM=1` + CoppeliaSim 4.10 ZMQ 23000 的 focused 实机用例） |

本轮验证是纯逻辑/记录型测试；没有发生控制器、路线、场景对象或 tick 顺序变更，
因此没有执行也无法据此宣称 CoppeliaSim 实机回归。

## 7. 未实施边界与后续

- 规划的 `SimulationGateway`、`CatalogRepository`、`ReportReader`、
  `bootstrap.composition`、`application.use_cases` 和 `ScenarioSpec` 注册入口
  **未实施**。它们是目标方向，不是本规划完成定义的必要条件；现有
  `application → simulation/persistence` 装配和唯一 tick owner 保持清晰。
- 记录适配器保留 `persistence.runs.RunRecorder` 名称，不新增未使用的
  `SqliteRunRecorder` 别名：当前包结构没有独立 `adapters` 层，现有导入和测试
  已稳定；未来把 recorder 移入专用 adapter 包时再按端口命名。
- 若后续出现真实的测试隔离困难、循环导入或职责越界证据，应先补端口契约测试和
  实施报告，再迁移具体适配器；不得以“模块数量”为目标新增空 facade 或服务定位器。
- 数据库 schema、`RUN_RECORD_VERSION`、报告 JSON 字段和 CLI/API 响应均未变化；
  快照版本仅用于应用层契约。

## 8. 回滚点

三个工作包可独立回滚：

1. WP1：删除 `application/ports/`、`application/run_snapshot.py`，恢复
   `RunRecorder.finish` 的协调器参数和 `_write_children` 直接读取；
2. WP2：把 `application/acceptance.py` 的四个函数移回 coordinator 私有方法；
3. WP3：恢复 `application/orders.py`、`coordinator.py`、`run.py`、`api/server.py`
   的车队策略导入。

各回滚点均不涉及场景工件、数据库迁移或公开 CLI/API；回滚后应重跑
`tests/test_v1_import_boundary.py`、运行记录测试和订单/coordinator focused 测试。