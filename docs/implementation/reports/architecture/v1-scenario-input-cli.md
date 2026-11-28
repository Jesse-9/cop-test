---
title: 场景文件与 scenario CLI 实施报告
type: report
status: review
created: 2026-11-28
updated: 2026-11-28
scope: H-scenarios、H-application、H-simulation 的场景输入与设备投影
related:
  - ../../archive-plans/architecture/scenario-extension-boundaries.md
  - ../../../../PROJECT_ENGINEERING_REFERENCE.md
  - v1-scenario-contract-acceptance-closeout.md
---

# 场景文件与 scenario CLI 实施报告

本报告记录
[扩展场景与设备拓扑边界规划](../../archive-plans/architecture/scenario-extension-boundaries.md)
的最小闭环实施结果：新增声明式场景 JSON、`scenario validate/run` CLI、
`ScenarioCatalogProjection` 目录投影，并复用现有订单 runner。

结论：WP0–WP3 与纯逻辑 WP4 已实施，并完成 2026-11-28 CoppeliaSim 4.10
实机验证。全量纯测试 `uv run pytest -q -rs` 为 **899 passed / 8 skipped**；
实机结果：dual `full_flow` **SUCCEEDED**（`sim=136.3s`，FINAL=1，
`transport_DE→cart_2`），`cart_2` 删除的 bracket-only 场景 **SUCCEEDED**
（`sim=159.15s`，`transport_DE→agv_1`）；single `full_flow` 在 E 臂 AGV 托盘
`APPROACHING` 阶段复现既有 single-fleet E 臂问题（本次 `PATH_COLLISION`），
运行按预期全局失败，不是场景投影接线错误。证据见
[v1_scenario_acceptance_20261128.json](../../evidence/architecture/v1_scenario_acceptance_20261128.json)。

## 1. 场景文件

- 新增 `SCENARIO_SPEC_VERSION = "v1_scenario_20261128"` 于
  [spec.py](../../../../src/flexible_factory/spec.py)；
- 新增 [application/scenario.py](../../../../src/flexible_factory/application/scenario.py)：
  `ScenarioSpec`、严格 JSON loader、`validate_scenario()`；
- 文件位于 `scenarios/<scenario_id>.json`，是数据目录，不是 Python 包；
- 支持字段：`schema_version`、`scenario_id`、`artifact_id`、`scene_profile`、
  `order`、`transport_fleet`、`max_sim_time`、`path_reuse`、`record_video`、
  `devices.add/remove`；
- 未知字段、版本、类型、订单版本、profile/工件不一致均返回稳定
  `ScenarioError.code`；
- 不把 `batch`/`fault` 等 legacy scenario 参数混入订单 DAG 运行。

## 2. 场景目录投影

新增
[application/catalog_projection.py](../../../../src/flexible_factory/application/catalog_projection.py)：

- `ScenarioCatalogProjection` 保存投影目录、活动设备、add/remove 和报告；
- `project_catalog()` 要求显式 `baseline_device_ids`，不会默认使用全集；
- `devices.add` 只接受目录中已登记、`binding_for()` 已绑定、且 binding
  aliases 存在于目标 manifest 的实例；
- `devices.remove` 是本次运行的逻辑删除，不删除工件对象/alias/数据库事实；
- `template_ids` 按 profile 允许模板过滤，避免把 profile 外模板的空候选误判为
  删除错误；
- 源 `ProcessCatalog` 和 `OperationTemplate` 不被修改；原始候选保存在
  `report["original_candidate_devices"]`，投影候选保存在
  `projected_candidate_devices`；
- 同一投影目录贯穿订单编译、`OrderRunCommand`、order runner、
  `RunCoordinator` 和 `RunSnapshot.devices`。

`validate_scenario()` 会把所有不在活动集合中的静态绑定作为忽略项传给
`validate_scenario_catalog()`；`simulation/device_binding.py` 只统计活动绑定的
资源/区域闭合，并记录 `ignored_bindings/ignored_resources/ignored_zones`。

## 3. CLI

[cli.py](../../../../src/flexible_factory/cli.py) 新增：

```text
flexible-factory scenario validate --file ... [--db ...] [--catalog-source code|db] [--artifact-root ...] [--json]
flexible-factory scenario run      --file ... [--db ...] [--catalog-source code|db] --artifact-root ... [现有仿真/录像选项]
```

- `validate` 只读：解析 JSON、工件 manifest、订单版本、目录/绑定预检；
  成功 0，场景契约/语义失败 1；`--json` 输出稳定报告；
- `run` 先做同一预检，再复用 `OrderService.run_sync()` 和现有
  `make_order_runner()`；不新增 `ScenarioRunner`、第二 worker 或第二个
  `sim.step()` owner；
- 场景文件控制 `transport_fleet`、`path_reuse`、`record_video`、
  `max_sim_time`；数据库、工件根、仿真地址、日志、运行锁等沿用现有选项；
- `OrderRunCommand` 增加 `ScenarioRunContext`（scenario_id、active/added/
  removed IDs、policy version），运行 summary 的 `scenario_context` 字段记录该上下文；
- `RunSnapshot.devices` 来自投影后的 coordinator 目录，因此只包含活动设备。

## 4. 稳定错误码

`ScenarioError` 由 `catalog_projection.py` 定义，`scenario.py` 复用；
覆盖 `SCENARIO_FILE_INVALID`、`SCENARIO_UNKNOWN_FIELD`、
`SCENARIO_VERSION_UNSUPPORTED`、`SCENARIO_ARTIFACT_NOT_FOUND`、
`SCENARIO_ARTIFACT_MISMATCH`、`SCENARIO_ORDER_NOT_FOUND`、
`SCENARIO_DEVICE_NOT_REGISTERED`、`SCENARIO_DEVICE_UNBOUND`、
`SCENARIO_DEVICE_ADD_REMOVE_CONFLICT`、`SCENARIO_DEVICE_REMOVAL_INVALID`、
`SCENARIO_PREFLIGHT_FAILED`。

## 5. 版本

| 版本 | 值 | 说明 |
|---|---|---|
| `SCENARIO_SPEC_VERSION` | `v1_scenario_20261128` | 新增；场景 JSON 字段/默认值/校验语义 |
| `SCENARIO_EXTENSION_POLICY_VERSION` | `v1_scenario_extension_20261127` | 保持；add/remove 预检语义 |
| `RUN_SNAPSHOT_VERSION` | `v1_run_snapshot_20261127c` | 不变；设备投影沿用 `RunSnapshot.devices` |
| `SCHEMA_VERSION` / `SCENE_CONTRACT_VERSION` | `2.1` / `v1_contract_20261103` | 不变 |
| `PRODUCT_VERSION` | `1.0.0` | 不变 |
| `config_digest()` / `layout_digest()` | 冻结值 | 不变 |

## 6. 验证

| 命令 | 结果 |
|---|---|
| `tests/test_v1_catalog_projection.py` | 9 passed |
| `tests/test_v1_scenario.py` | 21 passed |
| `tests/test_v1_scenario_cli.py` | 3 passed |
| 相关订单/绑定/场景/导入回归 | 110 passed |
| `uv run pytest -q -rs`（全量） | **899 passed / 8 skipped** |

纯逻辑覆盖：默认场景、`devices.add` 有效实例、`devices.remove` 非关键设备、
关键设备拒绝、未登记/未绑定 ID 拒绝、dual 删除 `cart_2` 拒绝、profile/订单/
JSON 错误码、CLI `validate` 与 fake runner 的 `run` 投影贯穿。

### 实机验收（CoppeliaSim 4.10 + ZMQ 23000）

| 场景 | 结果 |
|---|---|
| `full_flow` / dual / path_reuse off | **SUCCEEDED**；`sim=136.3s`；FINAL=1；`transport_DE→cart_2`；`scenario_context` 写入订单运行结果 |
| `part_de_bracket` 订单 / single / `devices.remove=["cart_2"]` | **SUCCEEDED**；`sim=159.15s`；`transport_DE→agv_1`；活动设备不含 `cart_2` |
| `full_flow` / single / path_reuse off | **ABORTED**；E 臂 AGV 托盘 `APPROACHING` 报 `PATH_COLLISION`（`link3_visible` vs `Part_0001`）；为既有 single-fleet E 臂托盘问题，非场景投影回归 |

证据：[v1_scenario_acceptance_20261128.json](../../evidence/architecture/v1_scenario_acceptance_20261128.json)。
实机运行报告和原始日志保留在 `var/acceptance/`（Git 忽略），未改写场景工件。

## 7. 未实施边界

- 新设备 ID 的对象 alias、静态绑定、controller/adapter 仍由
  `H-simulation` 实现；当前 v1 对 `agv_2` 等返回明确未绑定/未登记错误。
- HTTP API 场景接口未新增；先复用 CLI/`OrderService` 路径。
- 运行记录设备表、Alembic 迁移和 Q5 设备利用率查询未实施；设备事实只进入
  `RunSnapshot.devices`、订单运行结果和运行记录 `result_json` 的
  `scenario_context`；`production_run` 不新增设备表。
- single `full_flow` 的 E 臂 AGV 托盘问题仍未解决；实机验收使用 dual
  `full_flow` 与 bracket-only `cart_2` 删除场景。该限制属于既有 E 臂托盘
  路径/对位问题，不是 `scenario` 输入或投影层造成的回归。

## 8. 回滚点

1. 删除 `application/scenario.py`、`application/catalog_projection.py` 和
   `scenario` CLI 子命令；
2. 移除 `ScenarioRunContext`、`OrderRunCommand.scenario_context`、服务参数透传和
   runner summary/`production_run.result_json` 的 `scenario_context` 字段；
3. 恢复 `simulation/device_binding.py` 的 ignored claims 统计和
   `SCENARIO_SPEC_VERSION`；
4. 恢复场景/CLI 文档和本报告索引。

回滚不涉及场景工件、数据库迁移或受保护工件。
