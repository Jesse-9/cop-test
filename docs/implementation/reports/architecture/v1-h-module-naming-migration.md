---
title: H 模块命名与阶段标签迁移实施报告
type: report
status: review
created: 2026-11-27
updated: 2026-11-27
scope: 运行代码、manifest、运行快照、场景 profile、活动文档和测试中的模块命名
related:
  - ../../archive-plans/architecture/h-module-naming-migration.md
  - ../../../../PROJECT_ENGINEERING_REFERENCE.md
---

# H 模块命名与阶段标签迁移实施报告

本报告记录
[H 模块命名与阶段标签迁移规划](../../archive-plans/architecture/h-module-naming-migration.md)
H0–H5 的实施结果。目标是在不改变场景拓扑、运行语义、CLI/API 契约、
`config_digest()` 和受保护工件可读性的前提下，把阶段编号从模块和类名中
移出，改用稳定的 `H-<name>` 模块 ID 和业务职责名。

结论：H0–H4 已实施；H5 的兼容别名保留，删除条件见 §7。全量纯测试
`uv run pytest -q -rs` 为 **856 passed / 8 skipped**；8 个 skip 均为需要
`FLEXIBLE_FACTORY_SIM=1` 与 CoppeliaSim 4.10（ZMQ 23000）的 focused
实机用例。本轮未改控制器动作、tick 顺序、场景对象、碰撞判据、订单 DAG
或场景工件，因此**未执行** CoppeliaSim 实机验收，也不宣称实机行为变化。

## 1. H0：命名清单与冻结边界

### 1.1 基线与不变量

- 分支 `feat/run-recording`；工作区已有未提交的运行录像/应用边界改动，
  本轮未覆盖或回退任何用户改动。
- `config_digest()` 实施前后均为
  `c132340c0cdbbbfcb8ebf10a0f42a73d260d14d2aa267801c676e8ba30a5ae9d`；
  `layout_digest()` 为
  `ed7759fddfc55eb546fd29363cea003898236cac6a85b32f2cf9717b72afddef`。
- 未修改 `docs/scene_artifacts/`、`docs/path_library/`、`current.json`
  或任何受保护工件。
- 以下值冻结，不随类名迁移：
  - `spec.CONTROLLER_ID` / `spec.COORDINATOR_ID` / `spec.RUNNER_ID`；
  - `config_motion.MOTION_CONTROLLER_ID` /
    `config_dual.STATION_CONTROLLER_ID` 等历史契约字符串；
  - Alembic revision 文件名与内容、数据库 `record_version`；
  - 工件 `source_phase`、历史工件路径和 `provenance.source_artifact_id`；
  - CoppeliaSim 对象 alias（如 `Stage3_PickZone`、
    `Fault_Stage4_AGV_Obstacle`）；
  - `PARENT_PHASE = "stage3"` 等历史溯源值。

### 1.2 核心类映射

| 当前/规范名 | 兼容别名 | 所属 H 模块 | 说明 |
|---|---|---|---|
| `RunCoordinator` | `Stage4Coordinator` | `H-application` | 唯一运行编排和 `sim.step()` owner |
| `OperationTask` | `Stage4Task` | `H-domain` | 工序执行任务；生命周期由 `OperationRuntime` 管理 |
| `BaseUnitController` | `Stage1UnitController` | `H-simulation` | 最小执行器生命周期和公共接口 |
| `MotionUnitController` | `Stage2UnitController` | `H-simulation` | 运动、抓取和接触能力 |
| `StationUnitController` | `Stage3UnitController` | `H-simulation` | 工位、托盘和站间行为 |
| `FlowUnitController` | `Stage4UnitController` | `H-simulation` | 五岛生产流执行行为 |
| `MotionTaskState` | `Stage2TaskState` | `H-simulation` | 运动层状态 |
| `MotionSafety` | `Stage2Safety` | `H-simulation` | 运动安全观察与判定 |

### 1.3 场景/布局/执行类的派生映射

规划只列核心类；本轮按同一规则补全了同族阶段名。目标名由职责和现有
调用面确定，均有兼容别名：

| 规范名 | 兼容别名 | 说明 |
|---|---|---|
| `BaseScene` | `Stage1Scene` | 基础场景解析与句柄缓存 |
| `StationScene` / `StationUnit` / `StationSceneError` | `Stage3Scene` / `Stage3Unit` / `Stage3SceneError` | 双站场景 |
| `FlowScene` / `FlowUnit` / `FlowSceneError` | `Stage4Scene` / `Stage4Unit` / `Stage4SceneError` | 五岛场景 |
| `StationLayout` | `Stage3Layout` | `L2_MIRROR` 布局 |
| `FlowLayout` / `FlowUnitSpec` / `FlowUnitView` | `Stage4Layout` / `UnitSpec4` / `UnitView4` | `L5_UFLOW` 布局 |
| `MotionSuctionController` / `MotionAttachResult` / `MotionReleaseResult` | `Stage2SuctionController` / `Stage2AttachResult` / `Stage2ReleaseResult` | 运动层吸附 |
| `FlowRuntime` / `FlowRuntimeBuildError` / `StationRuntimeBuildError` | `Stage4Runtime` / `RuntimeBuildError` / `Stage3RuntimeBuildError` | 会话运行时 |
| `SessionRuntime` / `SessionArmRuntime` | `Stage3Runtime` / `Stage3ArmRuntime` | 双站层与五岛层共享的单臂会话容器 |
| `build_flow_scene` / `adopt_flow_scene` / `adopt_station_scene` / `build_station_runtime` | `build_stage4_scene` / `adopt_stage4_scene` / `adopt_stage3_scene` / `build_stage3_runtime` | 场景/runtime 入口 |

`runtime_common.SessionRuntime` / `SessionArmRuntime` 是双站层与五岛层共享的
会话容器；改名只表达共享的会话生命周期，不改变字段和销毁顺序。

## 2. H1：H 模块 ID 与元数据

新增 `src/flexible_factory/modules.py`（纯常量/纯函数，不导入
CoppeliaSim、文件系统实现或 CLI）：

- `H_MODULES` / `H_MODULE_IDS`：9 个稳定模块
  （`h-cli`、`h-api`、`h-application`、`h-domain`、`h-simulation`、
  `h-persistence`、`h-artifacts`、`h-scenarios`、`h-frontend`）；
- `ModuleIdentity`：`module_id` / `module_name` / `package` /
  `legacy_phase`；
- `normalize_module_id` / `module_id_for` / `module_name_for` /
  `legacy_phase_for` / `module_metadata` / `module_catalog`；
- `MODULE_NAMING_VERSION = "v1_module_naming_20261127"` 在 `spec.py` 定义，
  `modules.py` 引用；阶段标签不会反向映射到唯一模块（`stage4` 有歧义，
  读取端只把它当历史值）。

元数据落点：

| 输出 | 字段 |
|---|---|
| 场景 manifest | 顶层 `module`（`h-scenarios`，含 `legacy_phase`）和 `module_ids` |
| 契约 `extra.v1` | `module`、`module_ids`；`controller.module_id`、`coordinator_module_id`、`runner_module_id`、`execution_profile` |
| 运行快照 | `module_id`、`module_name`、`legacy_phase`、`module_naming_version` |
| 场景 profile | `SceneCapabilities.as_dict()["module"]` |
| 协调器/控制器/runtime 摘要 | `module` 元数据 |
| API `/health` | `module`（`h-api`）和 `module_ids` |

读取端兼容：旧 manifest 缺少 `module`/`module_ids` 时跳过模块校验；
`SCENE_CONTRACT_VERSION` 不变，旧工件的契约和摘要校验继续通过。

## 3. H2：类名与接口迁移

- 核心类按 §1.2 改名；场景/布局/执行类按 §1.3 改名。
- 所有旧名都在**原定义模块**末尾以 `Old = New` 形式保留，未复制实现。
- `unit_controller_dual.py` 和 `runtime_dual.py` 继续只做 re-export，
  同时导出规范名与旧名。
- `stage4_layout` / `stage3_layout` 字段在 `FlowScene` / `StationScene`
  上保留同名只读 property，新代码使用 `flow_layout` / `station_layout`。
- 错误码改为职责名：`RUN_COORDINATOR`、`OPERATION_TASK`、
  `MATERIAL_FLOW`、`PROCESS_MODEL`、`FLOW_UNIT`、`FLOW_SCENE`、
  `STATION_SCENE`、`FLOW_RUNTIME`、`STATION_RUNTIME`、`RUN_FROZEN`；
  日志前缀 `[STAGE4 ...]` / `[STAGE3]` 改为 `[FLOW ...]` / `[STATION]`。
- 新增 AST 契约测试：`src/flexible_factory` 中除定义模块的别名赋值和
  兼容 shim 导入外，不得再出现旧类名/旧入口名。

## 4. H3：配置名与执行器命名

- `simulation/config.py` 新增规范名 `FLOW_*`，旧 `STAGE4_*` 为等值别名：
  `FLOW_CONTRACT_VERSION`、`FLOW_CONTROLLER_ID`、`RUN_COORDINATOR_ID`、
  `FLOW_RUNNER_ID`、`FLOW_EXECUTION_PROFILE`、`FLOW_SCENE_BUILDER_VERSION`、
  `FLOW_TASK_FLOW_VERSION`、`FLOW_RESOURCE_POLICY_VERSION`、
  `FLOW_AGV_ROUTE_VERSION`、`FLOW_MATERIAL_MODEL_VERSION`、
  `FLOW_METRICS_VERSION`、`FLOW_LAYOUT_NAME`、`FLOW_SCENARIOS`、
  `FLOW_FAULT_CHOICES`。
- `config_motion.py` 新增 `MOTION_*`，`config_dual.py` 新增 `STATION_*`，
  旧 `STAGE2_*` / `STAGE3_*` 保留为等值别名。
- 规范别名全部加入 `simulation/contract.py::_MODULE_NAMING_EXCLUDE`，
  从 `config_summary()` / `config_digest()` 排除；旧名保留在摘要中，因此
  冻结摘要不变。新增规范常量时不得跳过该排除项。
- 控制器继承链改为
  `BaseUnitController → MotionUnitController → StationUnitController →
  FlowUnitController`，行为与覆盖点不变。
- `simulation/device_binding.py` 的 `DeviceBinding`/`SupportBinding` 增加
  `module_id`（`h-simulation`）和 `device_type` 规范别名；`as_dict()` 同时
  输出旧 `kind`，持久化列和目录 seed 不变。
- `simulation/execution/base.py` 的 `ExecutionReport.as_dict()` 增加
  `module_id`，执行证据可追溯所属 H 模块。
- 老配置键的只读兼容：旧 `STAGE*` 名称仍可直接导入；新代码和测试优先
  使用规范名。

## 5. H4：场景、契约与验收

- `artifacts/store.py`：
  - `SCHEMA_VERSION` 升到 `2.1`，`SUPPORTED_SCHEMA_VERSIONS = {"2.0", "2.1"}`；
  - 新 manifest 写 `module` / `module_ids`；2.1 manifest 缺少 `module`
    判失败，2.0 旧 manifest 继续接受；
  - `_TOP_FIELDS` 不变，避免旧工件因新增必填字段失败。
- `simulation/contract.py`：
  - `extra.v1` 增加 `module`、`module_ids` 和 controller 模块 ID；
  - `execution_profile` 与旧 `phase` 并存；
  - 校验只对存在的增量字段做一致性检查，旧工件不因缺字段失败。
- `domain/scene_profile.py`：能力清单 `as_dict()` 带 `h-scenarios` 模块
  元数据；profile 判定逻辑不变。
- 场景工件、`current.json` 和受保护文件未改写；旧工件通过新读取器验证。
- 场景构建/校验检查键由 `stage4_*`/`stage3_*` 改为 `flow_*`/`station_*`；
  `build_report` 新键为 `flow`/`station`，运行快照同时保留
  `build_report_stage4` 旧键一个发布周期。
- 协调器 `acceptance()` 输出 `module` 元数据（`h-application`）；
  验收语义（设备、资源、物料、谱系、事件顺序）未变。

## 6. H5：文档与清理

已更新：

- `PROJECT_ENGINEERING_REFERENCE.md`：模块 ID 表、类名映射、兼容规则和
  §2.2 版本边界；
- `docs/implementation/reference/simulation/simulation-module-inventory.md`；
- `docs/scene_artifacts/README.md`：说明新 manifest schema 2.1 与旧 2.0
  读取兼容；
- `docs/implementation/archive-plans/simulation/simulation-code-optimization-remaining.md`：
  模块重命名标记为已实施，只保留性能剩余工作；
- 学习导读 01/02/03/05/08 和柔性车间当前业务/领域/规划文档中的类名；
- `CHANGELOG.md`；
- 本报告与规划归档索引。

未改写：`archive-plans/`、`reports/` 历史报告、`evidence/`、`runs/`、
`docs/scene_artifacts/`、Alembic revision 和历史运行证据中的阶段词；
这些是历史事实，按规划保留可复现性。

## 7. 兼容别名删除条件

满足以下全部条件后才删除旧名：

1. `tests/test_v1_module_naming.py` 的 AST 检查不再需要 `IMPORT_SHIMS`
   例外；
2. 所有生产导入、测试和 CLI 使用规范名；
3. `unit_controller_dual.py` / `runtime_dual.py` 的旧导入路径无人使用；
4. 至少一个完整 `full_flow` 场景和一个扩展设备场景通过实机回归；
5. 文档索引和协作指南不再把 `Stage*` 当作现行类名；
6. 删除时保留冻结契约 ID、对象 alias、`source_phase` 和历史工件路径。

## 8. 验证

| 命令 | 结果 |
|---|---|
| `uv run pytest -q tests/test_v1_module_naming.py` | 12 passed |
| 聚焦回归（controller/runtime/safety/snapshot/artifact/import/metrics/layout） | 92 passed |
| 广域聚焦回归（scene profile、contract、batch、order、coordinator、executor、motion） | 115 passed / 4 skipped |
| `uv run pytest -q -rs`（全量） | **856 passed / 8 skipped**（skip 均为需要 CoppeliaSim 4.10 + ZMQ 的 focused 实机用例） |

本轮验证是纯逻辑/契约/文档型测试；没有发生控制器动作、tick 顺序、场景
对象或工件摘要变更，因此没有执行也无法据此宣称 CoppeliaSim 实机回归。

## 9. 回滚点

1. 删除 `src/flexible_factory/modules.py`、`tests/test_v1_module_naming.py`
   和 manifest/snapshot/profile/API 的模块字段，恢复 `SCHEMA_VERSION=2.0`；
2. 把类名改回 `Stage*`，删除别名赋值和兼容 shim 导出；
3. 恢复 `config*.py` 的旧常量和 `_MODULE_NAMING_EXCLUDE`；
4. 恢复活动文档中的旧类名。

回滚不涉及场景工件、数据库迁移或冻结契约 ID；回滚后应重跑
`tests/test_v1_module_naming.py`、`tests/test_v1_import_boundary.py`、
工件/运行快照测试和 coordinator focused 测试。