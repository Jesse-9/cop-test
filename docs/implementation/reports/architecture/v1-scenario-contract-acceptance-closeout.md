---
title: 场景契约与扩展验收收尾实施报告
type: report
status: review
created: 2026-11-27
updated: 2026-11-27
scope: H-scenarios、H-simulation、H-application 的扩展场景验收
related:
  - ../../archive-plans/architecture/scenario-contract-acceptance-closeout.md
  - ../../../../PROJECT_ENGINEERING_REFERENCE.md
  - v1-h-module-naming-migration.md
---

# 场景契约与扩展验收收尾实施报告

本报告记录
[场景契约与扩展验收收尾规划](../../archive-plans/architecture/scenario-contract-acceptance-closeout.md)
第 1–4 步的实施结果。目标是在不修改 `RunCoordinator` 主循环、不复制
`sim.step()` owner、不新增数据库字段的前提下，核对已有设备增删能力并只
补真实缺口。

结论：默认场景、增加已注册 AGV 实例（`cart_2`）、删除非关键设备
（`cart_2`，显式策略）和删除关键能力设备（`agv_1` + `cart_2`、`arm_A`）
四条纯逻辑路径已有 focused 覆盖；新增设备删除预检、绑定校验和
`RunSnapshot.devices` 投影。全量纯测试 `uv run pytest -q -rs` 为
**866 passed / 8 skipped**；8 个 skip 均为需要 `FLEXIBLE_FACTORY_SIM=1`
与 CoppeliaSim 4.10（ZMQ 23000）的 focused 实机用例。本轮**未执行**
CoppeliaSim 实机验收，不宣称扩展场景已实机通过。

## 1. 现状核对

### 1.1 基线

- 分支 `feat/run-recording`；工作区已有未提交改动，本轮未覆盖或回退。
- 规划建议的 focused 基线（module naming、import boundary、artifact store、
  contract validation、scene profile、run snapshot、acceptance projection）
  实施前 **72 passed**。
- `config_digest()` / `layout_digest()` 仍为
  `c132340c…ae9d` / `ed7759fd…ddef`，与 v005 受保护工件一致。
- 未修改 `docs/scene_artifacts/`、`current.json`、数据库 schema 或迁移。

### 1.2 已覆盖的能力

| 场景 | 现有证据 | 结论 |
|---|---|---|
| 默认场景 | `tests/test_v1_scenario_extension_acceptance.py`、`test_v1_device_binding.py`、`test_v1_process_model.py`、`test_v1_run_snapshot.py` | 目录、绑定、调度、快照和验收投影通过 |
| 增加已注册 AGV 实例 `cart_2` | `default_catalog()` 的两个 `kind="agv"` 设备；`_cart2_binding()`；`transport_DE` 候选；双车订单测试 | 已支持；无需新控制器或主循环改动 |
| 删除非关键设备 `cart_2`（目录只删设备） | 严格 `ProcessCatalog.validate()` 报告 `未知设备: 'cart_2'`；`validate_bindings()` 报告 orphan；`scene_binding_records()` 抛 `CatalogIntegrityError` | **真实缺口**：缺少显式删除策略 |
| 删除关键能力设备（全部 AGV 或 `arm_A`） | `ProcessCatalog.validate_report()` 报告 `缺少可用候选设备` / `缺少候选设备` | 已能在启动前失败，信息带 recipe/operation |
| 运行快照设备覆盖 | `OperationSnapshot.selected_device_id`、资源事件和 `summary` 间接包含设备 | **真实缺口**：`RunSnapshot` 无显式设备目录投影 |

## 2. 只补真实缺口

### 2.1 目录预检（H-domain）

`domain/process_model.py`：

- `ProcessCatalog.validate()` / `validate_report()` 增加
  `optional_missing_devices=()`；
- 只在显式传入时，已删除的候选设备不再报 `未知设备`；
- 每个工序仍必须至少保留一个可用候选，否则报
  `缺少可用候选设备 (candidates=[...])`；
- 可选删除会生成 `operation:<id>:optional_devices_missing` 检查项，保留
  删除证据；
- 默认空集合与生产目录的严格语义完全一致。

`simulation/device_binding.py`：

- `validate_bindings(catalog, removed_device_ids=())`；
- 已删除设备的静态绑定不再作为 orphan 报错，记入 `ignored_bindings`；
- 若“已删除”设备仍在目录中，报 `删除设备 ... 仍存在于目录中`；
- `arm_instances_complete` 从期望集合中排除显式删除的臂；
- 资源、区域和别名闭合只统计仍活动的绑定，已删除设备不再替其它设备
  “占用”资源或区域；
- 返回 `removed_device_ids` / `ignored_bindings` /
  `removed_devices_absent`，默认空集合仍严格。

`application/catalog.py`：

- `scene_binding_records(..., removed_device_ids=())` 跳过已删除设备的
  静态绑定，目录 seed 不再产生悬空记录；
- 新增 `validate_scenario_catalog(catalog, removed_device_ids=())`：
  合并目录和绑定预检，输出 `policy_version`、`removed_device_ids`、
  `catalog`、`bindings`、`errors`；不修改目录、不启动仿真。

### 2.2 场景 profile 设备投影（H-scenarios）

`domain/scene_profile.py`：

- 新增 `SceneDeviceCapability`，`SceneCapabilities.devices` 只列出被
  当前 profile 允许工序引用的设备实例；
- `as_dict()` 增加 `devices`，字段为 `device_id`/`device_type`/
  `capabilities`/`resources`/`default_line_id`/`physical`；
- `full_flow` 不列出 MVP 专用 `logic_MVP`，`assembly_mvp` 列出；
- `SCENE_PROFILE_VERSION` 升到 `v1_scene_profile_20261127`。

### 2.3 运行快照设备投影（H-application）

`application/ports/run_recorder.py` / `application/run_snapshot.py`：

- 新增不可变 `DeviceSnapshot`；
- `RunSnapshot.devices` 由 `coordinator.catalog.devices` 只读投影；
- `RUN_SNAPSHOT_VERSION` 升到 `v1_run_snapshot_20261127c`；
- 不新增数据库表或列；`persistence.runs` 继续只消费现有 DTO 字段。

## 3. 三条验收路径

| 路径 | 测试 | 结果 |
|---|---|---|
| 默认场景 | `validate_scenario_catalog(default_catalog())`、冻结摘要、既有 focused 测试 | 通过；`config_digest`/`layout_digest` 无非预期变化 |
| 增加已有设备实例 | `cart_2` 目录/能力/绑定/工序候选/profile 设备列表 | 通过；未新增控制器或主循环 |
| 删除非关键设备 | `cart_2` + `removed_device_ids={"cart_2"}` | 目录/绑定预检通过；strict 模式仍拒绝未声明删除 |
| 删除关键能力设备 | 删除 `agv_1`+`cart_2` 或 `arm_A` | 预检失败，报告 `缺少可用候选设备` 并定位 recipe/operation |
| 快照/验收投影 | `RunSnapshot.devices`、工序 `selected_device_id`、资源/物料/谱系/事件 | 设备目录、资源、物料、谱系和事件顺序均有只读投影 |

## 4. 版本

| 版本 | 值 | 说明 |
|---|---|---|
| `SCENARIO_EXTENSION_POLICY_VERSION` | `v1_scenario_extension_20261127` | 设备增删预检语义 |
| `SCENE_PROFILE_VERSION` | `v1_scene_profile_20261127` | profile 增加只读 `devices` |
| `RUN_SNAPSHOT_VERSION` | `v1_run_snapshot_20261127c` | 快照增加 `devices` |
| `SCHEMA_VERSION` / `SCENE_CONTRACT_VERSION` | `2.1` / `v1_contract_20261103` | 不变；无工件/契约字段变化 |
| `PRODUCT_VERSION` | `1.0.0` | 不变；无 CLI/入口/运行模式变化 |
| `config_digest()` / `layout_digest()` | 冻结值 | 不变 |

## 5. 验证

| 命令 | 结果 |
|---|---|
| 规划 focused 基线 | 72 passed |
| `tests/test_v1_scenario_extension_acceptance.py` | 9 passed |
| 相关目录/绑定/调度/快照/profile 测试 | 111 passed |
| `uv run pytest -q -rs`（全量） | **866 passed / 8 skipped** |

本轮验证是纯逻辑/契约/快照测试；没有发生控制器动作、tick 顺序、场景对象、
数据库 schema 或工件摘要变更，因此未执行也无法据此宣称 CoppeliaSim 实机
扩展场景通过。

## 6. 未实施边界

- **新设备实例的物理绑定注册**：当前 `device_bindings()` 是静态表；给一个
  全新设备 ID（例如 `agv_2`）增加实例仍需要核心提供 `DeviceBinding`、
  场景对象 alias 和执行适配器。该能力超出本收尾规划，留给
  [扩展场景与设备拓扑边界](../../archive-plans/architecture/scenario-extension-boundaries.md)。
- **`ScenarioSpec` / `SceneProfile.devices` 写入入口**：目前 profile 只读
  投影目录设备；场景负责人还不能通过配置文件新增实例或声明删除列表。
- **CLI/HTTP 删除设备策略**：`validate_scenario_catalog` 是库级预检入口；
  尚未接入 `flexible-factory run` 或 API 启动 body。
- **运行记录持久化设备表**：`RunSnapshot.devices` 已在应用层 DTO 中，但
  未新增数据库表/列；Q1–Q4 查询语义不变。
- **CoppeliaSim 实机验收**：未执行；实机扩展场景仍需按正式 evidence 流程
  记录。

## 7. 回滚点

1. 移除 `optional_missing_devices` / `removed_device_ids` 参数和
   `validate_scenario_catalog`；
2. 恢复 `SceneCapabilities` 不含 `devices`、`SCENE_PROFILE_VERSION` 旧值；
3. 移除 `DeviceSnapshot`/`RunSnapshot.devices` 并恢复
   `RUN_SNAPSHOT_VERSION = v1_run_snapshot_20261127b`；
4. 删除新增测试与文档更新。

回滚不涉及场景工件、数据库迁移或公开 CLI/API；回滚后应重跑聚焦目录/绑定/
快照/scene profile 测试。
