# cop-test 工程参考（v1）

本文件记录 v1 产品的工程约束、模块职责和仿真实测陷阱。项目状态见
[README.md](README.md)，运行命令见
[docs/wiki/98-ProjectUsage/USAGE.md](docs/wiki/98-ProjectUsage/USAGE.md)，
实施与验收见 [v1 产品实施报告](docs/implementation/reports/product/v1-product-implementation.md)。

当前目录结构、H 模块映射、API 入口和完整依赖图见
[当前项目结构与模块边界](docs/implementation/reference/architecture/project-structure.md)。

## 1. 产品边界

- 产品：`flexible-factory` 1.0.0；Python 包 `flexible_factory`；唯一入口
  `flexible-factory`。
- 模块标识：`H-cli`/`H-api`/`H-application`/`H-domain`/`H-simulation`/
  `H-persistence`/`H-artifacts`/`H-scenarios`/`H-frontend`，映射与命名
  版本见 `src/flexible_factory/modules.py`（`MODULE_NAMING_VERSION`）。
  Python 导入仍使用合法包名，`H-<name>` 只作为文档、manifest、运行快照
  和日志中的稳定 ID；不得把连字符写进导入名。
- 场景：五岛 `L5_UFLOW`（A–E、S1/S2 仓库、四条物流线、共享 pioneer p3dx
  AGV、E 岛双输入缓冲与配对输出）。
- 用户运行模式：`full_flow`。其他 scenario 仅用于内部回归/诊断。
- 实验场景 profile：`assembly_mvp`，在 `L5_UFLOW` 底图上追加两个无机械臂
  的独立装配岛；工件必须写入显式实验 artifact root，不改变 v1 基线。
  MVP 只做逻辑齐套/账本装配，不代表真实抓取或轴孔/螺纹装配能力。
- 运行期不导入旧 `stage1`–`stage4`、`stage1_1` 或 `reference`；旧实现已移除。
- 统一故障自动恢复未实现；安全锁存不得自动清除。

## 2. 目录与依赖方向

```text
src/flexible_factory/
  spec.py            产品/契约/schema/模块命名版本、模型路径
  modules.py         H 模块 ID、模块元数据与规范化函数
  domain/            rules, materials, tasks, resources, metrics,
                     process_model, default_process, operation_runtime,
                     scheduling, orders, order_validation, order_compiler,
                     failures, assembly_mvp（纯 Python）
  simulation/        config, scene, layout, physics, conveyor, pioneer,
                     ur5_ik, material_manager, agv, runtime,
                     runtime_common, unit_controller, device_binding,
                     assembly_mvp_scene（MVP 静态岛/槽位扩展）
    motion/          contact, collisions, path_planning（兼容导出）,
                     plan_types, plan_checks, plan_search, plan_postprocess,
                     path_library, path_reuse, trajectory, safety, shadow,
                     suction, conveyor_safety, branch, diagnostics, metrics
    execution/       base（执行契约）, arm（ArmExecutor）, agv（AgvExecutor）
  artifacts/         store（manifest/仓库/校验）, migration
  persistence/       SQLAlchemy 2.x ORM、SQLite Engine/Session、Alembic 迁移、
                     catalog seed 导入/发布/只读仓储、知识图谱导入/语义映射
                     审查清单、运行记录、版本化订单仓储
  application/       lifecycle, coordinator, run, batch, catalog, knowledge,
                     report, orders (service/worker), order_runner, planner,
                     recording（运行录像旁路）, ports（运行记录端口 DTO）,
                     run_snapshot（协调器状态 → 不可变快照）,
                     acceptance（验收只读投影）, scenario（场景 JSON 加载/预检）,
                     catalog_projection（场景设备目录投影）
  api/               本地订单 HTTP adapter（仅传输层）
  cli.py             唯一命令入口
frontend/            独立 React/TypeScript 订单工作台 (阶段 5);
                     只消费 /api，不访问 CoppeliaSim
  tools/neo4j/       本地 Neo4j Compose 与官方 dump 载入脚本
  tools/neo4j_export.py 只读导出 Neo4j 图为知识导入 JSON
  tools/db_dashboard.py 从 SQLite 生成自包含 HTML 仪表盘
  tools/measure_startup_stages.py 启动阶段耗时测量（复用 run 启动路径, 不执行场景）
```

依赖方向：`cli → application → domain / simulation / artifacts / persistence`。
`persistence` 只导入 `domain`、`util` 与 SQLAlchemy/Alembic，不导入
`simulation`、`application` 或 `cli`；`domain` 不导入 SQLAlchemy、SQLite 或
persistence。ORM 对象不越过 persistence 边界，仓储返回领域数据类。
`application/ports` 只定义普通 DTO 与 Protocol，不导入 persistence 或
simulation；`persistence.runs` 只在 `TYPE_CHECKING` 下引用端口 DTO，运行期
仍满足上述边界。
阶段 0-1 工艺目录的边界：

- `domain/process_model.py` 保存静态 `RecipeSpec`/`OperationTemplate`/
  `RouteVariant`/`OrderEntry`/`ProcessCatalog`；不持有 UID、句柄或时间。
- `domain/default_process.py` 是唯一默认工艺来源；修改 recipe/operation/
  route/设备能力时递增 `PROCESS_MODEL_VERSION`。
- `domain/operation_runtime.py` 的 `OperationInstance` 是任务生命周期字段的
  唯一存储；`domain/tasks.py` 的 `OperationTask` 旧字段是只读/受控投影
  （`Stage4Task` 是迁移期兼容别名，不复制实现）。
  阶段 3 起该模块还持有 `RecipeRunContext`、`OperationGraph` 与
  `OperationRuntime`：按入口固定 route variant 实例化工序链、维护前驱/后继
  索引、给出 ready 集合，并在物料账本提交成功后 `commit_success`。任务队列
  只承接已 ready 的实例，依赖未满足的实例留在图中。
- `application/coordinator.py` 从目录读取任务字段；`_spawn_source()` 建图、
  `_dispatch_ready()` 调用 `domain/scheduling.py` 的纯策略为 ready 实例
  选择候选设备（记录候选、拒绝/等待原因与策略版本），再由
  `_poll_unit()` / `_start_transport()` 全量申请资源并启动执行；
  `_commit_operation()` 是唯一成功边界，模板 `successors` 不再驱动后继。
  逻辑合流 `kit_join` 不创建 `OperationTask`，由 `_check_join` 在两条输入工序
  都提交后建节点并调用 `MaterialRegistry.commit_join()`。
- `domain/scheduling.py` 只消费 `SchedulingSnapshot` 并输出可序列化
  `DispatchDecision`；不导入 simulation/application、不申请资源、不改工序
  状态。`SCHEDULER_POLICY_VERSION` 在 `spec.py`，不进入
  `simulation/config.py` 的冻结配置摘要。阶段 5 WP2 起，快照还携带
  `DeviceState`（`AVAILABLE/FAULTED/OFFLINE`）：只有来源可信、未过期且为
  `AVAILABLE` 的设备可接单，未知/过期/来源不明/故障/停用都写入候选拒绝
  原因；`BUSY` 仍由 `busy_devices` 从活动 execution/资源 owner 派生，
  `DeviceStateRegistry` 拒绝写入。启动基线由协调器以
  `source=static_catalog` 写入“未登记故障”，不是健康遥测。
  `DEVICE_STATE_POLICY_VERSION` 同样只在 `spec.py`。调用方注入 registry 时
  必须自行提供需要的基线状态；缺失条目保持未知并阻止派工，不会被自动补齐。
- 阶段 5 WP3 的未启动工序改派：`OperationRuntime.revoke_selection()` 只允许
  `PENDING/WAITING`、无启动时间/execution ID/attempt/已登记资源的实例，
  撤销后回到 `PENDING` 并记录旧设备、状态证据和资源 owner；`RUNNING` 工序
  明确拒绝。协调器在 `_dispatch_ready()` 前撤销所选设备已不可接单的选择，
  撤下 `TaskQueue` 投影（`withdraw()`，只允许 PENDING/WAITING）和未启动的
  空载调机，再按 recipe 全集重选。固定车辆在首次筛选前已不可接单时，直接
  用 recipe 全集选择备选，事件标记 `revoke_result=NO_PRIOR_SELECTION`；
  固定车辆可用时仍只保留固定分工候选。`SCHEDULE_REASSIGN` 事件记录旧/新设备、
  故障证据、撤销结果、资源 owner 和重派原因；找不到候选时保持可观察等待，
  不自动标成功/失败、不增加 attempt、不改物料账本。改派后的运输任务和
  下游臂-车交互按实例实际车辆（而非固定分工）解析；固定分工仍决定首次
  选择。`REASSIGNMENT_POLICY_VERSION` 在 `spec.py`。WP3 focused
  仿真已通过一个 AGV 工序（cart_2 故障后改派 agv_1 完成 A→D/D→E 并提交
  transport_DE），既有 single `full_flow` 对照通过（1 FINAL、11 条决策、
  0 次重派、无锁存）；真实故障注入和完整载荷转移仍未执行，不能把单段
  focused 或默认 full_flow 结果当作完整实机验收。
- `application/batch.py` 是运行边界的有限批次输入：显式 `batch` 映射或
  命名 `profile` 只改变本次运行的 `RAW_A/RAW_B/RAW_D` 数量，不改变
  scenario、固定 route variant、设备候选或物料提交；不写入场景工件、
  manifest 或 `config_digest`。未知键、负数、非整数、布尔值在创建任务前
  以 `BatchError` 拒绝；非默认 profile 只允许用于 `full_flow`。
  `BATCH_INPUT_VERSION` 在 `spec.py`。
- recipe-backed `OperationTask` 的生命周期字段只能经 `OperationRuntime` 窄接口
  （`claim_instance`/`select_device`/`revoke_selection`/`mark_waiting`/
  `mark_blocked`/`mark_resumed`/`mark_started`/`commit_success`/
  `mark_failed` 等）更新；`TaskQueue` 只服务非配方任务（空载调机/兼容路径），
  直接赋值会抛 `TaskError`。
- 自建订单 DAG（阶段 1–10）：
  - `domain/orders.py` 只保存声明式 `OrderSpec`/节点/边/投料/目标，严格拒绝
    未知字段、代码字段和运行时句柄；`canonical_json()`/`dag_digest()` 是
    版本不可变性和运行关联的稳定摘要。
  - `domain/order_validation.py` 只做订单层结构校验（ID、边、端口供给、
    多前驱 AND/join、环、入口与目标可达）；目录规则仍由 `ProcessCatalog`
    负责。诊断使用稳定 code + node/edge/port/input 定位。
  - `domain/order_compiler.py` 按订单输入数量确定性分配物料 UID，生成
    `OperationInstance`（`instance_id = run_id:node_id:uid`，join 使用输入
    UID 元组；`task_id` 含 `node_id`）；不伪造 `selected_route`，不导入
    CoppeliaSim/application/persistence。
  - 订单模式与 recipe 模式共用 `OperationGraph`/`OperationRuntime` 的
    ready/commit 生命周期。`OperationGraph(order=...)` 使用端口绑定校验，
    recipe/route 校验只保留给旧入口。
  - `domain/failures.py` 是保守 allowlist：首版只有 `NODE_PRECHECK_REJECTED`
    在物理动作前、物料/账本可核实、资源已释放时可标记 NODE；安全锁存、
    仿真基础设施、共享资源、未知异常和未准入 executor 失败一律 GLOBAL。
    纯逻辑测试通过不等于授权真实 NODE 错误，仍需 focused CoppeliaSim 证据。
  - 局部失败只阻断依赖后继，独立分支继续；`progress_state()` 区分
    `RUNNING/SUCCEEDED/PARTIAL_FAILED/FAILED/ABORTED`，收敛前可把不可达
    BLOCKED 标为 `CANCELLED`。
  - `application/orders.py` 是订单定义、预览、版本、启动/停止/查询的唯一
    应用服务；`OrderSimulationWorker` 独占 runner 线程，HTTP handler 不持有
    sim/scene/controller/handle。订单运行只绑定不可变版本、目录版本和具体
    artifact ID。
  - `persistence/order_models.py`/`orders.py` 与静态目录 release 分表；
    `order_version` 由数据库触发器禁止 UPDATE；读取时重新校验 spec 身份和
    digest。运行终态/节点快照只在 worker 完成时批量写库。
  - `application/planner.py` 是阶段 4 的确定性 planner：只把已登记
    `RouteVariant` 作为 route macro、已登记且位于 `RUNTIME_JOIN_HANDLERS`
    的 `join_handler_id` 作为 join
    macro；从目标反向展开，按 `max_candidates/max_depth/max_nodes` 截断，
    先满足可达/投料/编译，再按路线偏好、工序数和稳定签名选择。planner 不
    写 ORM/资源/仿真，不静默修补编译失败；`ORDER_PLANNER_POLICY_VERSION`
    在 `spec.py`，草稿由 `OrderService.plan_and_save()` 保存为普通不可变订单
    版本，planner 输入/explain/候选数写入 `order_version` 的 planner 元数据列。
    阶段 8 起 planner 还接受 `transport_fleet`/静态 `fleet_assumptions`/
    `strict_fleet`/可选 `fleet_eta_ranking`：用 `domain/fleet_policy.py`
    的固定分工评估路线、降权候选并在 explain 输出 `fleet_context`，但
    `OrderSpec`/DAG digest 不变，实际派车仍由运行期 coordinator 决定。
  - `api/server.py` 只是本地传输适配器，默认绑定 `127.0.0.1`；首期没有
    认证/TLS，不得直接暴露到非本机网络。
  - `frontend/` 是独立 React/TypeScript/Vite workspace，只通过 `/api` 读写
    订单草稿、preview、版本和运行快照；不导入 Python runtime，不持有
    sim/scene/controller/handle，不生成运行时 UID 或物料账本。浏览器本地
    检查只改善编辑体验，服务端 preview/validator 是权威；保存总是创建新的
    不可变版本。运行页只读轮询状态/事件并发送 stop 请求，不推断安全/成功。
    开发由 Vite `/api` 代理到本机订单 API；跨源部署必须使用同源反向代理或
    显式 CORS allowlist，不能用通配来源。
  - 阶段 6 实机验收（2026-11-08）：在 `v1/L5_UFLOW/v001_20261103_004317`
    上完成手工/planner UI 订单（各 1 个 `FINAL`，父 UID `[1,2]`）、
    `NODE_PRECHECK_REJECTED` 局部拒绝和真实安全锁存 GLOBAL `ABORTED`；
    证据在 `docs/implementation/evidence/order-orchestration/v1_order_dag_phase6_acceptance_20261108.json`，
    报告见 `docs/implementation/reports/order-orchestration/v1-order-dag-phase-06-simulation-acceptance.md`。
    `OrderRunnerConfig.catalog_source` 记录实际目录来源；`api serve` 的
    `--sim-host/--sim-port` 只供 worker 连接 ZMQ，与 HTTP `--host/--port` 分离。
    验收只准入 `NODE_PRECHECK_REJECTED`；真实 Arm/AGV 运动错误、连接断开和
    未验证故障仍按 GLOBAL，不能据 UI 成功推断任意 DAG/设备可行。
  - 阶段 7 把车队模式作为订单运行配置：`transport_fleet`（`single` 缺省/
    `dual`）在创建 run 前校验并冻结到 `OrderRunCommand`，写入
    `order_run.transport_fleet`/`fleet_policy_version` 和运行报告；**不写入**
    订单 spec 或 DAG digest。dual 固定分工为 `agv_1` 负责壳体 B→A 物流、
    `cart_2` 负责支架 D→E 物流；运输工序的调度候选按分工收窄，
    `selected_device_id`、执行器 device、事件、资源 owner 和报告使用同一
    车辆。dual 启动前要求工件 manifest 含 `Cart2`/`Cart2_Tray`。路线资源仍
    按全部 dock + 直道全有或全无锁定，任意两条路线互斥，不得宣传并行提速；
    `cart_2` 是运动学执行器，不是物理轮式控制。CoppeliaSim 限定验收
    （`v005`）已通过 single 回归、dual 手工订单、dual planner 订单和真实 UI
    双车启动；路线并行与 planner UI 启动未验证，见阶段 7 报告。
  - 阶段 9 增加 `domain/scene_profile.py`：profile 能力来自工件 manifest
    的 `extra.v1.scene_profile`（旧工件回落到 `assembly_mvp` 扩展块/
    `material_model.extension_types`，最后为 `full_flow`），未知 profile、
    未知物料或 full_flow 工件声明 MVP 扩展类型在解析边界拒绝。`/api/templates`
    与 `/api/orders/preview` 接受可选 `artifact_id`，返回/过滤
    `scene_profile`、`profile_source`、目标/入口物料、区域、模板和设备实例
    （`devices`）；
    `OrderService.start()/run_sync()` 在创建 run 前按工件 profile 校验订单
    模板/目标/投料，跨 profile 订单以 422 拒绝且不写运行记录；校验通过的
    profile 写入 `OrderRunCommand`、运行报告和运行结果摘要。未配置
    manifest loader 时目录返回显式 `profile_source=unbound`，不代表任何
    工件可运行。planner 新增 `scene_profile` 输入，只把登记在
    `DIRECT_INPUT_JOIN_HANDLERS` 的 MVP join 端口转为订单直接投料，不实现
    通用直接输入 join 语言；`ORDER_PLANNER_POLICY_VERSION` 升至
    `v1_planner_20261121b`；`SCENE_PROFILE_VERSION` 自 2026-11-27 起为
    `v1_scene_profile_20261127`（profile 增加只读 `devices` 设备实例投影）。
    2026-11-21 实机验收：`v005` 上 full_flow 直达（手工 UI）与绕行
    （planner UI）各 1 个 `FINAL`，MVP 工件 `v002_20261121_152334` 上压缩机
    （手工 UI）/法兰（planner UI）各 1 个装配体，父子 UID 均 `[1,2]`；
    full_flow 两例使用 `dual`（本次 single 在 E 臂 AGV 托盘对位出现既有
    `GOAL_CONFIG_INVALID`）；MVP 订单在 `v005` 上启动返回 422 且不建 run。
    证据见 `docs/implementation/evidence/order-orchestration/v1_order_dag_phase9_scene_profile_20261121_153000.json`。
  - 阶段 10 增加 `domain/order_variants.py`：从已登记路线、路线前缀、
    FINAL 合流和 MVP 直接来料派生 15 个内置 `OrderVariant`（7 个完整路线、
    8 个工序前缀/运输变体），按 `production/intermediate/transit` 和
    `real_run/planner_test/compiler_only` 分类；确定性 materializer 只支持
    线性分支 + 可选 join + 直接来料 join，显式端口绑定，不使用任意
    recipe/DAG 搜索，生成结果仍走现有 validator/compiler。`OrderService`
    新增 `order_variants()` 和 `create_order_from_variant()`：订单保存为
    `source=manual`，`note="variant:<id>"`，不写 planner 元数据、不自动
    启动、不新增表/列/`OrderSource`；`GET /api/order-variants` 与
    `POST /api/order-variants/{id}/orders` 已接入，OrdersPage 展示机械臂/
    运输/差异/层级/验证/车队提示。`ORDER_VARIANT_VERSION=v1_order_variants_20261122`；
    `ORDER_CONTRACT_VERSION`/DAG digest/compiler/validator/`PROCESS_MODEL_VERSION`
    不变。生产变体复用阶段 7/9 实机证据，前缀/运输变体只标 compiler-only；
    车队仍由启动对话框选择，只有 `final_alt_kit` + v005 + `dual` 同时使用
    `agv_1`/`cart_2` 载货。测试见 `tests/test_v1_order_variants.py`。
- `simulation/contract.py` 在 manifest `task_flow` 记录 process model 版本、
  recipe 和路线摘要；旧工件缺少这些字段时按存在才校验处理。


- `domain` 只导入 `domain.rules` 和 `spec`，不导入 CoppeliaSim、文件系统
  实现或 CLI。
- `simulation` 不导入 `application` 或 `cli`。
- `artifacts` 负责 manifest/工件；场景对象校验由 `simulation.contract`
  提供。
- `simulation/unit_controller_base.py` → `unit_controller_motion.py` →
  `unit_controller.py` 保留已验收的继承链
  （`BaseUnitController` → `MotionUnitController` → `StationUnitController`
  → `FlowUnitController`）；双站/五岛实现同处 `unit_controller.py`，
  `unit_controller_dual.py` 只是旧导入路径兼容层。旧类名
  `Stage1UnitController`/`Stage2UnitController`/`Stage3UnitController`/
  `Stage4UnitController` 是同一实现的别名，不复制实现。组合化重构未实施，
  不得声称已完成。
- `simulation/runtime_common.py` 只承担单臂会话构建与共享容器；
  `runtime.py` 保留 `build_station_runtime()` / `build_v1_runtime()`
  两个入口及各自场景级障碍策略（`build_stage3_runtime` 是旧名别名）。
  启动摘要字段与顺序是诊断/验收接口，重排或改名需按契约变更处理。
- `simulation/motion/path_planning.py` 是 `plan_types` / `plan_checks` /
  `plan_search` / `plan_postprocess` 的兼容导出层；拆分不得改变检查顺序、
  容差、预算或规划算法。`PlanBudget` 在同一规划内缓存完全相同的
  `ConfigurationChecker.check()` 结果（键含构型、上下文语义和检查选项），
  规划结束即禁用；执行期不得复用规划碰撞结果。`MotionPlan.work` 只记录
  IK/碰撞/净距查询计数与耗时，不参与安全判定。
- `simulation/motion/path_library.py` 只做固定动作关节路径的精确键匹配与
  JSON 存取（记录版本 `v1_path_record_20261128`，旧版
  `v1_path_record_20261121` 可读不可写）；`path_reuse.py` 提供
  可选 `PLAN_ONLY` / `CACHE_ONLY` / `CACHE_THEN_PLAN` 策略
  （`v1_path_reuse_20261128`），五臂均接入 `APPROACHING`、`LIFTING`、
  `TRANSFERRING`、`PLACING`、`RETREATING` 五个最终执行阶段；阶段标识格式
  为 `<STATE>:<variant>`，变体进入精确键。影子规划/lookahead 不读写路径库。
  在线规划成功后只挂起记录，控制器完成阶段复核后调用
  `PathReusePolicy.commit(plan)` 原子写回；失败/被丢弃候选不落库。
  `run`、`order start` 和 `api serve` 均支持 `--path-reuse` /
  `--path-library-root`；订单运行通过 `OrderRunCommand.path_reuse_mode`
  和 `OrderRunnerConfig.path_library_root` 构造策略并传给 coordinator，
  运行 summary 记录 `path_reuse` 统计（含 `by_phase`）。默认
  `CACHE_THEN_PLAN`（CLI/API/订单/场景文件），显式 `off` 关闭；启用时通过
  `docs/path_library/` 精确匹配，A/C/E 为固定汇，B/D 为 AGV 实测托盘汇、
  托盘变化时回退在线规划。运行报告按臂/阶段记录
  `lookup/replay/fallback/planner_calls`、写入/复核拒绝计数和墙钟。
  2026-11-29 dual `full_flow` 对照：第二次 49 次查找中 15 次回放，规划墙钟
  321.1→265.8 s，但总仿真时间 285.7→292.2 s 未降；`APPROACHING`/`LIFTING`
  因实测位姿/起点变化全部回退，命中率不外推。
  `tools/compare_path_reuse_runs.py` 只读运行报告，输出按阶段/按状态对比；
  不连接仿真。
  不新增 `config*.py` 常量，不改 `config_digest()`/`layout_digest()`；
  记录不得保存 CoppeliaSim 句柄或旧 context，回放不得取消执行期联锁。
- `application/recording.py` 是运行录像的唯一边路（版本
  `v1_recording_20261124`）：只使用 worker 持有的 `sim`，在启动点校验和
  `start_stepping()` 之后创建临时 vision sensor，按固定仿真时间抽帧，
  由 `imageio-ffmpeg` 编码为 MP4；输出 `var/recordings/<run_id>.mp4` 与
  同名 `.json`。相机不写入场景工件，录制失败只标记
  `failed`/`partial`，不得改变运行结果、退出码或运行记录。`run`、
  `order start`、`api serve` 共用 `--record*`，前端启动开关经 API 启动
  body 的 `record` 透传；`GET /api/runs/{run_id}/video` 支持 Range。
  录像不参与 `config_digest()`/`layout_digest()`，不写入订单版本/DAG。
- `simulation/device_handle_map.py` 已按“无生产消费者”删除；别名唯一性
  仍由场景解析与 `contract.py` 校验，不引入第二套句柄表。
- `unit_controller_motion.ConveyorPickContext` 是运动层与 UFLOW 层共享的
  输送带取料参数；停带/稳定测量只在 `motion/conveyor_safety.py` 实现，
  控制器覆盖层不得复制测量算法或放宽容差。
- `simulation/execution/` 是执行适配层：只包装
  `FlowUnitController` 与 `AGVRouteController4`，不导入 `application`/
  `cli`、不调用 `sim.step()`；唯一 stepping owner 仍是
  `RunCoordinator.step()`。`simulation/device_binding.py` 只存
  device_id → alias/资源/区域的静态映射，不存句柄、不写 manifest；
  `alias_roles` 与 `aliases` 一一对应，供 `persistence.scene_binding` 使用。
- 扩展场景的设备增删预检走 `application.catalog.validate_scenario_catalog`：
  显式传入 `removed_device_ids`；已删除设备的静态绑定被忽略，但目录中仍
  存在同名设备会报错；每个仍被工序引用的设备必须有至少一个可用候选，否则
  在启动前报告 `缺少可用候选设备`。预检不修改 `RunCoordinator`、资源锁或
  `sim.step()` 所有权。
- `scenarios/<scenario_id>.json` 是声明式场景输入（`SCENARIO_SPEC_VERSION`）；
  `path_reuse` 省略时默认 `CACHE_THEN_PLAN`，显式 `off` 关闭；
  `application/scenario.py` 严格解析并由 `application/catalog_projection.py`
  生成不可变投影目录（baseline + add - remove，候选过滤），CLI 为
  `scenario validate` / `scenario run`。`devices.add` 只接受已登记且已绑定、
  且 alias 存在于工件 manifest 的实例；新设备 ID 由 `H-simulation` 另行实现
  绑定/adapter，场景文件不伪造物理对象。投影目录贯穿订单编译器、runner、
  `RunCoordinator` 和 `RunSnapshot.devices`；不新增第二 runner 或数据库 schema。
  `OrderRunCommand` 与运行 summary 用 `scenario_context` 记录 scenario_id、
  active/added/removed 设备 ID 和策略版本；普通订单运行保持 `None`。
  2026-11-28 实机：dual `full_flow` 与 `devices.remove: ["cart_2"]` 的
  bracket-only 场景通过；single `full_flow` 仍在 E 臂 AGV 托盘
  `APPROACHING` 处失败（既有 single-fleet E 臂托盘限制，不是场景投影回归）。
- `application/catalog.py` 是 persistence 与领域/场景来源的唯一适配层：
  默认 `full_flow` 仍读代码内默认目录；`run --catalog-source db` 只有数据库
  目录与当前代码目录逐字段等价时才切换，否则拒绝启动。
- `persistence/` 采用 SQLAlchemy 2.x ORM + Alembic；revision
  `0001_catalog_core` 是静态目录，`0002_knowledge_graph` 是知识图谱表和
  来源追溯，`0003_run_records` 是运行快照/事件，`0004_order_catalog_metadata`
  增加订单编排所需端口/allowlist/场景字段，`0005_orders` 增加版本化订单与
  订单运行关联，`0006_order_planner_metadata` 增加 planner 输入/explain/
  候选数元数据，`0007_order_run_fleet` 增加运行车队模式/策略版本（历史行
  回填 `single`）。数据库默认路径 `var/catalog/catalog.db`（`.gitignore`），
  不得写入场景工件目录；连接级 `PRAGMA foreign_keys=ON` 失败即拒绝运行。
- 知识图谱导入只消费 `tools/neo4j_export.py` 的 JSON：原始 `fmpmm.dump`
  由官方 `neo4j-admin` 载入/迁移，项目不解析二进制 dump。`knowledge import`
  只创建 staging；未映射标签/谓词、端点缺失或 canonical ID 冲突会阻止
  `knowledge publish`，不得绕过报告直接改状态。`knowledge mapping` 只从
  已发布抽取生成人工语义映射审查清单（Operation/Action/Parameter/
  Capability、AFTER、INCLUDES、INSTALLED_ON 全部 unresolved），不生成或
  发布 catalog release。
- 运行记录只允许在 `RunRecorder.start` 与 `RunRecorder.finish` 两个边界写库；
  `sim.step()` 热路径不得执行同步 SQL。`finish` 只消费
  `application.run_snapshot.build_run_snapshot()` 组装的不可变 `RunSnapshot`
  （`RUN_SNAPSHOT_VERSION`，含设备目录、工序、物料、谱系、资源事件和运行
  事件），不得重新读取协调器私有字段；快照 `run_id` 非空
  时必须与 recorder 一致。写库失败只在运行报告中标记 `run_record.ok=false`，
  不回滚仿真、不自动重放；失败/中止运行也写终态。
- `application/coordinator.py` 仍是多岛编排整体，唯一拥有 `sim.step()`、资源
  申请、提交/冻结和状态收敛；业务规则已抽到 `domain`，验收判定中的调度决策、
  优先级、无抢占和并发峰值已移到只读 `application/acceptance.py`，
  `summary()`、场景验收分支、来源生成和 AGV 派车请求仍保留在协调器。
  `SimulationGateway`/`bootstrap`/`application.use_cases` 等进一步拆分未实施，
  见[边界整理报告](docs/implementation/reports/architecture/v1-application-module-boundaries.md)。

### 2.1 模块命名约定

v1 使用三层命名，避免把阶段编号当作模块边界：

| 用途 | 规范形式 | 示例 |
|---|---|---|
| 人类可读模块 ID | `H-<name>` | `H-simulation` |
| Python 包/模块 | 合法 snake_case | `flexible_factory.simulation` |
| Python 类 | 业务职责名 | `RunCoordinator` |
| 配置/字段名 | snake_case | `module_id: h-simulation` |
| 历史阶段标签 | 只读兼容值 | `stage4`、`STAGE4_*` |

| H 模块 ID | Python 包/入口 |
|---|---|
| `H-cli` | `flexible_factory.cli` |
| `H-api` | `flexible_factory.api` |
| `H-application` | `flexible_factory.application` |
| `H-domain` | `flexible_factory.domain` |
| `H-simulation` | `flexible_factory.simulation` |
| `H-persistence` | `flexible_factory.persistence` |
| `H-artifacts` | `flexible_factory.artifacts` |
| `H-scenarios` | `scenarios/` 概念目录与 `docs/scene_artifacts/` 场景工件 |
| `H-frontend` | `frontend/` |

v1 保留迁移时的文件族后缀，但类名已改为职责名：

| 文件族 | 现行语义 |
|---|---|
| `config_base` / `layout_base` / `scene_base` / `unit_controller_base` | 基础层：A/B 单站闭环；`scene_base` 提供只读校验上下文和 adopt alias 索引缓存 |
| `config_motion` / `motion/*` / `unit_controller_motion` | 运动层：碰撞、规划、轨迹、安全、吸附；碰撞集合构建含只读发现缓存 |
| `config_dual` / `layout_dual` / `scene_dual` | 双站层：`L2_MIRROR` 双工位 |
| `runtime_common` | 双站层与 UFLOW 层共用的单臂会话运行时（影子臂、碰撞集合、规划器、锁存与启动摘要）；不按工位枚举；`DiscoveryCache` 只在一次停止态构建内复用发现结果；影子根快速销毁 |
| `config` / `layout` / `scene` / `unit_controller` / `runtime` / `coordinator` | UFLOW 层：五岛 `L5_UFLOW`（`runtime.py` 同时含 `build_station_runtime`；v1 builder 支持订单工位子集） |
| `assembly_mvp_scene` | `assembly_mvp` profile 的静态岛面/槽位/装配位/输出位扩展；不进入 `config`/`layout` digest |

`unit_controller_dual.py`、`runtime_dual.py` 和 `motion/path_planning.py`
只做旧导入路径 re-export，不是独立实现；详细清单见
[仿真模块清单](docs/implementation/reference/simulation/simulation-module-inventory.md)。

迁移期兼容规则：

- 旧类名（`Stage4Coordinator`、`Stage4Task`、`Stage1UnitController` …
  `Stage4UnitController`、`Stage2TaskState`、`Stage2Safety`、`Stage4Scene`
  等）是规范类的别名，不允许复制第二份实现；新测试优先使用规范名。
- `STAGE4_*`/`STAGE3_*`/`STAGE2_*` 配置名是 `FLOW_*`/`STATION_*`/
  `MOTION_*` 的等价别名。规范别名从 `config_digest()` 排除，旧名保留在
  摘要中，因此既有工件的摘要不变。
- 冻结字符串不改名：`spec.CONTROLLER_ID`/`COORDINATOR_ID`、各层
  `*_CONTROLLER_ID`、CoppeliaSim 对象 alias（如 `Stage3_PickZone`、
  `Fault_Stage4_AGV_Obstacle`）、工件 `source_phase`、Alembic revision
  和历史工件路径继续保留阶段词。
- 新代码、新日志、新错误码和新字段使用职责名；删除兼容别名必须满足
  [H 模块命名迁移报告](docs/implementation/reports/architecture/v1-h-module-naming-migration.md)
  的收口条件。

### 2.2 命名迁移的版本边界

| 版本 | 当前值 | 规则 |
|---|---|---|
| `PRODUCT_VERSION` / `pyproject` | `1.0.0` | 本次只改内部命名与增量元数据，入口、运行模式和报告契约未变，不升产品版本 |
| `MODULE_NAMING_VERSION` | `v1_module_naming_20261127` | 只随 `H_MODULE_IDS` 集合、短名、元数据字段或兼容策略变化递增 |
| `SCHEMA_VERSION` | `2.1` | manifest 增加可选 `module`/`module_ids`；读取端继续接受 `2.0` |
| `SCENE_CONTRACT_VERSION` | `v1_contract_20261103` | 不变；模块元数据是增量字段，旧工件继续通过契约与摘要校验 |
| `RUN_SNAPSHOT_VERSION` | `v1_run_snapshot_20261127c` | 快照新增 `devices` 设备目录投影；运行快照字段/事件顺序变化必须递增 |
| `SCENE_PROFILE_VERSION` | `v1_scene_profile_20261127` | profile 能力清单增加只读 `devices` 设备实例投影；不进入工件/DAG digest |
| `SCENARIO_EXTENSION_POLICY_VERSION` | `v1_scenario_extension_20261127` | 设备增删预检语义；只随 `removed_device_ids`/候选可用性规则变化递增 |
| `SCENARIO_SPEC_VERSION` | `v1_scenario_20261128b` | 场景 JSON 字段/默认值/校验语义；`path_reuse` 省略默认 `CACHE_THEN_PLAN`；不写入工件、订单或 DAG digest |
| `config_digest()` | 冻结值 | 规范名从摘要排除，旧 `STAGE*` 名保留；命名迁移不得改变既有工件摘要 |

不新增 `SCENE_CONTRACT_VERSION` 或产品版本，是因为本次没有改变场景拓扑、
运行语义、CLI/API 契约或工件 `config_digest`；提升契约版本会使既有受保护
工件无法通过校验。若要改变 `spec.CONTROLLER_ID`/`COORDINATOR_ID` 等冻结
契约字符串，必须同时新增契约版本、生成新工件并记录迁移报告。

## 3. 时钟与运动控制

- Python 端始终是 clock master：`sim.setStepping(True)` 后每步只
  `sim.step()` 一次，`SIM_STEP = 0.05 s`。
- 五台 UR5 使用内置 `UR5.ttm`，末端为 `suction pad.ttm`，AGV 为
  `pioneer p3dx.ttm`，传送带为 `generic conveyor (belt).ttm`。
- 生产模式只允许 `HYBRID_DYNAMIC`；物理输送不足时沿带切线补偿，有速度上限
  并记录原因。
- 机械臂运动阶段：APPROACHING → ATTACHING → LIFTING → TRANSFERRING →
  PLACING → RELEASING → RETREATING；带载水平段 `H_transfer = 0.65 m`。
- 规划/碰撞/安全容差在 `simulation/config_motion.py` 和
  `simulation/config.py` 中冻结；重构不得放宽。

## 4. 场景命名与句柄

- 对象 alias 必须是扁平下划线形式；禁止把 `/` 传给 `setObjectAlias`。
- 运行时句柄在加载后一次性建立并缓存；每步循环不得重复枚举全场景。
- 固定位置检测使用 proximity sensor；传感器命中只表示物理条件满足。
- 会话资源前缀 `Shadow_`；保存后的工件不得包含影子臂/碰撞集合/载荷副本。

## 5. 物理与物料

- 物料 `MATERIAL_SIZE=(0.10,0.10,0.10)`、`MATERIAL_MASS=0.10`、
  `MATERIAL_FRICTION=0.6`、respondable mask `0xFFFF`。
- 物料中心 = 承载面 + `MATERIAL_HALF_HEIGHT`；吸盘接触面在物料顶面。
- E 岛配对：`SEMI_CE + PART_DE → FINAL`，原子消费，重复父对拒绝；
  缺件不生成 FINAL。
- `assembly_mvp` 扩展：`COMPRESSOR + BASEPLATE → COMPRESSOR_ASSY`、
  `FRONT_FLANGE + REAR_FLANGE → FLANGE_ASSY`，由 `commit_pair` 原子提交；
  订单输入必须显式绑定 `mvp_pair_assembly` 逻辑端口，v1 合流仍要求前置工序。
- MVP 类型只在 manifest `extra.v1.scene_profile=assembly_mvp` 时写入
  `material_model.types`；`domain.rules.ITEM_TYPES` 保持 8 个 v1 冻结类型。
- 区域容量/背压：每条线、交接、缓冲、载台默认 1 个占位；输出区 4；
  MVP 的 4 个来料槽、2 个装配位和 2 个成品位各 1 个占位。

## 6. 资源与安全

- 资源表固定顺序，任务一次性申请完整资源集（全有或全无）；任一忙则不持有
  部分资源。
- AGV 航线要求全部 dock 空闲；航线持有实际经过的直道资源。
- 臂间互锁区按基座间距导出；相邻臂不同时运动。
- 失败/停止释放普通调度锁；安全锁存由运动层独立持有，不由资源释放清除。
- 安全锁存、航线失败、停带故障后冻结现场，任务不得改写成 DONE。

## 7. v1 工件与生命周期

- 工件根：`docs/scene_artifacts/v1/`；`current.json` 指向当前工件。
- manifest schema `2.0`；`source_phase="v1"`；契约键 `extra.v1`。
- manifest 记录 `schema_version`、`product_version`、场景契约版本、配置/
  布局摘要、场景 SHA-256、来源 provenance、对象 alias、物理/脚本策略。
- `load` 只加载工件，不构建、不清场；`start/run` 先取得运行锁再执行完整
  只读校验；`save/migrate` 失败不更新 current。
- 已验收工件 `protected: true`、文件只读；不得手工修改 manifest 或用 GUI
  覆盖 `scene.ttt`。
- v1 运行期只比较 v1 自身 config/layout 摘要；stage2/3 来源只记在
  `provenance`，不比较其当前摘要。
- `assembly_mvp` 实验工件根为
  `docs/scene_artifacts/experiments/assembly-mvp/`，其 `current.json` 与
  受保护 v1 `current` 指针独立；manifest `extra.v1.scene_profile` 决定
  物料类型/扩展契约的校验分支。默认 `full_flow` 工件不含该字段，按 v1
  8 类型契约校验。

## 8. 实测陷阱（CoppeliaSim 4.10）

- 内置 conveyor 的 `__config__.accel` 默认 0.05 m/s²，停车要数秒；构建期
  改为 2.0，0.2 m/s 下约 0.10 s 停住。
- 必须剥离 UR5/suction pad/pioneer 的 customization/child script，避免
  4.10 启动冻结与外部控制冲突。
- `setObjectParent` 挂父会清掉被挂 shape 的 `static`；UR5 基座挂到 island
  后必须写回 `static=1`。
- alias 中的 `/` 会被 4.10 转成 `_`；`getObject("/path")` 只用于路径查询，
  不作为运行时句柄来源。
- 规划/碰撞查询在仿真停止态与运行态的句柄行为不同；影子对象只在停止态
  创建/销毁。
- 启动点校验上下文（`ValidationContext`）只在一次停止态校验内有效；全场景
  alias 索引和 `scene.verify()` 结果不得跨运行、跨 load 复用，也不得用于
  影子对象创建后的新 alias 查询。
- 运行结束必须 `stopSimulation()` 后销毁影子臂/碰撞集合；保存工件前不得
  残留 `Shadow_*`。

## 9. 测试与证据

- 启动阶段性能计时：`tools/measure_startup_stages.py` 复现 `run` 启动路径，
  在 `start_stepping` 后截断。2026-11-12 两次 `load` 和一次 `--no-load`
  结果见[启动性能优化报告](docs/implementation/reports/simulation/v1-startup-performance-optimization.md)
  与[计时证据](docs/implementation/evidence/simulation/)；这些是性能测量，
  不是功能验收结论。2026-11-29 已补充 `loadScene` 独立计时、布局/工件摘要
  和同机 `load`/`--no-load` A/B，汇总工具
  `tools/compare_startup_timings.py` 只读 JSON、不连接 CoppeliaSim。
- 纯逻辑测试：`python -m pytest -q`（无仿真环境）。目录持久化
  `tests/test_v1_catalog_persistence.py`、知识图谱
  `tests/test_v1_knowledge_graph.py`、语义映射审查
  `tests/test_v1_knowledge_mapping.py`、运行记录
  `tests/test_v1_run_records.py` 和仪表盘 smoke
  `tests/test_v1_db_dashboard.py` 覆盖数据平台边界；2026-11-30 全量纯测试
  940 passed / 9 skipped。见
  [目录实施报告](docs/implementation/reports/data-platform/v1-catalog-persistence.md)、
  [知识图谱报告](docs/implementation/reports/data-platform/v1-knowledge-graph-import.md)、
  [语义映射审查报告](docs/implementation/reports/data-platform/v1-knowledge-mapping-review.md)、
  [运行记录报告](docs/implementation/reports/data-platform/v1-run-record-persistence.md)
  与[仪表盘报告](docs/implementation/reports/data-platform/v1-db-dashboard-simplification.md)。
- 运动规划计时与路径复用：离线
  `tests/test_v1_motion_path_reuse.py`、`tests/test_v1_path_reuse_options.py`
  覆盖精确键、损坏/旧版记录、起点/分支容差、三种模式、多目标回放、
  阶段复核后提交、按臂/按阶段统计、CLI/运行参数和路径库预检；
  `tests/test_v1_motion_transfer_trajectory.py` 覆盖转运变体只提交最终接受
  路径和 lookahead 不读写缓存；`tests/test_v1_arm_executor_path_reuse.py`
  确认 `ArmExecutor` 向非 `PLACING` 阶段控制器注入策略；
  `tests/test_v1_path_library_artifacts.py`
  校验 `docs/path_library` 的实际记录。`MotionPlan.timings` 记录搜索/复核/
  后处理墙钟，并单独记录诊断导出墙钟（不并入前三段）；`MotionPlan.work`
  记录 IK/FK/连杆/碰撞/净距查询计数、命中与耗时，`attempts` 记录候选
  搜索/后处理/复核/诊断耗时、复核次数、恢复原因和分阶段工作量；
  `transfer_variants` 记录每个转运变体的墙钟、水平复核耗时和规划工作量。
  `tests/test_v1_motion_path_planning.py` 覆盖同规划重复构型复用、
  上下文差异不复用、规划后禁用缓存、候选归因和诊断净距复用。focused 仿真（需要 `FLEXIBLE_FACTORY_SIM=1` 和
  CoppeliaSim 4.10）保留 `tests/test_v1_stage2_arm_sim.py -k path_reuse`
  （显式限定 `PLACING` 以保持固定动作回归）和 `-k attribution`
  （在线单任务候选/复核归因）。focused 与 dual `full_flow` 实机对照已完成（第二次 15/49 回放，
  规划墙钟 -55.3 s，总仿真时间未降；single 第二次 attempt 失败保留），
  见[全阶段路径复用报告](docs/implementation/reports/simulation/v1-all-phase-path-reuse.md)；
  P3 5.3 固定 A 臂 `PLACING` 段的规划检查复用已完成（碰撞查询 -47%、
  规划墙钟 -14.1%，采样/容差/联锁未改），见
  [规划检查复用报告](docs/implementation/reports/simulation/v1-simulation-code-optimization-performance.md)；
  P2-0 候选/复核归因与 P2-1 诊断净距复用已完成（固定 A 臂五状态规划墙钟
  48.16→42.75/42.92 s，`TRANSFERRING` 28.08→24.80/24.92 s，路径/复核/
  执行命令未变；dual full_flow `SUCCEEDED`、无安全锁存、最小净距
  0.01465 m），见
  [运动规划归因报告](docs/implementation/reports/simulation/v1-motion-planning-attribution.md)；
  P2-2 静态候选重排与 P2-3 IK 缓存未触发，P2-4 执行/等待与可选 P3
  仍为活动规划。
- 订单 DAG 纯逻辑/API 测试（不需要 CoppeliaSim）：
  `tests/test_v1_order_foundation.py`（契约/校验/编译/digest）、
  `tests/test_v1_order_failure_isolation.py`（NODE/GLOBAL 与收敛）、
  `tests/test_v1_order_execution.py`（记录型 coordinator 端到端）、
  `tests/test_v1_order_persistence.py`（不可变版本与运行关联）、
  `tests/test_v1_order_service.py`（service/worker/HTTP API）、
  `tests/test_v1_order_planner.py`（阶段 4 有界 planner、tie-break、
  无解/搜索上限、草稿保存与 API）、
  `tests/test_v1_scene_profile.py`（manifest profile 判定/能力过滤、跨
  profile preview/start 拒绝、目录 HTTP 返回）、
  `tests/test_v1_order_variants.py`（15 个方案派生/物化/数量上限、
  service 创建/版本化/跨 profile、方案 API）。订单夹具见
  `tests/order_fixtures.py`。
  这些结果不能替代真实 CoppeliaSim 订单/故障验收；阶段 6 已执行的部分和
  未覆盖边界见
  [阶段 6 报告](docs/implementation/reports/order-orchestration/v1-order-dag-phase-06-simulation-acceptance.md)。
- 订单 DAG 实机测试（需要 `FLEXIBLE_FACTORY_SIM=1`、CoppeliaSim 4.10 和
  ZMQ 23000）：
  `tests/test_v1_order_sim.py`（手工/planner service 运行、NODE 前置拒绝、
  真实安全锁存 GLOBAL）；未启用时 4 个用例 skip，不能按通过报告。
  阶段 6 的 UI 实机旅程使用 `frontend/e2e/real_acceptance.mjs`（手动运行，
  不在默认 `npm run e2e` 中）。
- 混线装配 MVP 测试：
  `tests/test_v1_assembly_mvp.py`（两份订单 fixture、错误端口/跨产品配对/
  缺件/重复消费、记录型混线序列、场景扩展 alias/坐标/静态属性/几何不重叠）。
  2026-11-14 全量纯逻辑回归 635 passed / 7 skipped；真实 CoppeliaSim
  4.10（独立 23001 进程）上压缩机 → 法兰 → 压缩机三笔订单均
  `SUCCEEDED`、`ok=true`，受保护 v1 工件 `full_flow` 回归
  `all_ok=true`（337.15 s、1 FINAL、0 failure），证据见
  [assembly_mvp 验收证据](docs/implementation/evidence/production-flow/v1_assembly_mvp_acceptance_20261114.json)，
  报告见
  [assembly_mvp 实施报告](docs/implementation/reports/production-flow/v1-neo4j-assembly-mixed-line-mvp.md)。
- 前端测试（需要 Node.js，不需要 CoppeliaSim）：
  `cd frontend && npm ci && npm test`（Vitest：API client 错误映射、
  订单草稿模型、状态映射）；`npm run e2e`（Playwright 三条旅程，首次执行
  `npm run e2e:install`；使用 route mock，不启动仿真）。
  `npm run build` 验证 TypeScript 与生产构建。
- 前端真实 API 冒烟（需要本机订单 API，不需要 CoppeliaSim）：
  `flexible-factory api serve --host 127.0.0.1 --port 8080`，再
  `cd frontend && npm run dev`；可验证模板目录、订单/版本、preview 和
  planner。真实订单启动/故障和刷新恢复见阶段 6 报告；API 的 HTTP 绑定与
  worker 的 `--sim-host/--sim-port` 必须分开。
- 目录数据库验证：`flexible-factory catalog init/import/publish/verify/diff`
  （不需要 CoppeliaSim）；数据库默认 `var/catalog/catalog.db`。
- 运行记录验证：`flexible-factory report runs/run/genealogy/waits/timeline`
  （不需要 CoppeliaSim）；`run` 默认在开始/结束批量写入，`--run-records off`
  可关闭。
- 知识图谱验证：`flexible-factory knowledge import/status/verify/publish`
  和只读 `knowledge mapping`（不需要 CoppeliaSim）；真实 dump 的载入/导出
  需要 Docker Desktop 和 Neo4j；操作步骤见
  [tools/neo4j/README.md](tools/neo4j/README.md)，实测结果以
  [知识图谱实施报告](docs/implementation/reports/data-platform/v1-knowledge-graph-import.md)
  与[语义映射审查报告](docs/implementation/reports/data-platform/v1-knowledge-mapping-review.md)为准。
- 批次输入验证：`python -m pytest -q tests/test_v1_batch_profiles.py`
  （不需要 CoppeliaSim）；`--batch-profile` 实机验收结果、`detour_heavy`
  初版 `0/2/2` 的背压超时边界和证据见
  [混线灵活性实施报告](docs/implementation/reports/production-flow/v1-mixed-production-flexibility-demo.md)。
  非默认 profile 的实机验收不得用纯逻辑结果代替。
- 设备级 focused 验收与阶段 4 `full_flow`（需要运行中的 CoppeliaSim 4.10 +
  ZMQ 23000）：每个文件单独一次进程，

      FLEXIBLE_FACTORY_SIM=1 python -m pytest -q tests/test_v1_stage2_arm_sim.py -s
      FLEXIBLE_FACTORY_SIM=1 python -m pytest -q tests/test_v1_stage2_agv_sim.py -s
      FLEXIBLE_FACTORY_SIM=1 python -m pytest -q tests/test_v1_stage4_scheduler_sim.py -s

  用例由 `tests/stage2_harness.py` 加载当前工件并只调用
  `coordinator.step()`；阶段 4 用例运行完整 `full_flow` 批次，证据写入
  `docs/implementation/runs/`。
- 实机验收：`flexible-factory run --scenario full_flow --time 700`；报告在
  `docs/implementation/runs/`，正式证据摘要复制到
  `docs/implementation/evidence/`。
- 无 CoppeliaSim 时集成测试必须明确标为未执行，不得报告为通过。
