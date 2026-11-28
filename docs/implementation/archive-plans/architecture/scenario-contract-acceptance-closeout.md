---
title: 场景契约与扩展验收收尾规划
type: plan
status: implemented
created: 2026-11-27
updated: 2026-11-27
scope: H-scenarios、H-simulation、H-application 的扩展场景验收
related:
  - ../../plans/architecture/scenario-extension-boundaries.md
  - ../../reports/architecture/v1-h-module-naming-migration.md
  - ../../reports/architecture/v1-scenario-contract-acceptance-closeout.md
---

# 场景契约与扩展验收收尾规划（已实施）

> 状态：四步已实施；默认场景、已注册 AGV 实例、非关键设备删除和关键能力
> 删除均有纯逻辑测试和预检报告。实施事实、版本边界、未实施边界和回滚点见
> [实施报告](../../reports/architecture/v1-scenario-contract-acceptance-closeout.md)。
> 本文件只供历史追溯，不再作为活动规划维护。

## 目的

H1-H3 的模块 ID、职责类名和配置命名已经完成。现有实施报告也记录了 manifest
2.1、契约模块元数据、场景 profile、`RunSnapshot` 和验收投影的实现。本规划只处理
剩余的**场景扩展可用性核对和验收收口**，不重复实施已经存在的能力。

归档命名迁移报告中的历史 H4 是命名迁移工作包；本文件不重新定义一个命名 H4。

## 已有能力，先复用证据

| 能力 | 现有落点 | 处理方式 |
|---|---|---|
| 模块 ID、职责命名、导入边界 | `src/flexible_factory/modules.py`、`tests/test_v1_module_naming.py`、`tests/test_v1_import_boundary.py` | 直接复用测试结果 |
| manifest 2.1 与 2.0 兼容读取 | `src/flexible_factory/artifacts/store.py`、`tests/test_v1_artifact_store.py` | 只补缺失场景，不重复加字段 |
| 场景 profile 与契约校验 | `src/flexible_factory/domain/scene_profile.py`、`src/flexible_factory/simulation/contract.py`、`tests/test_v1_scene_profile.py`、`tests/test_v1_contract_validation.py` | 核对设备增删边界 |
| 运行快照与验收投影 | `src/flexible_factory/application/run_snapshot.py`、`src/flexible_factory/application/acceptance.py`、`tests/test_v1_run_snapshot.py`、`tests/test_v1_acceptance_projection.py` | 只补扩展场景断言 |

## 只做四步

### 1. 核对现状

运行已有 focused 测试，确认默认场景、旧工件读取、快照序列化和验收投影均通过。
同时检查当前实现是否已经覆盖以下两个场景：

- 增加一个**已注册设备类型**的设备实例；
- 删除一个设备实例，并能区分“仍可运行”和“缺少关键能力而应拒绝启动”。

如果现有实现已经覆盖，记录证据即可，不再新增抽象层。

### 2. 只补真实缺口

仅当第 1 步发现失败时，按责任边界补最小改动：

- manifest 或旧工件读取失败：修改 `H-artifacts` 读取/校验；
- alias、能力、区域、端口或资源引用未被发现：修改 `H-simulation`/`H-domain` 启动前校验；
- 快照或验收缺少设备、资源、物料、谱系或事件顺序：修改 `H-application` 的 DTO/投影；
- 已有设备类型无法表达：提交 H-simulation adapter 任务，不把新控制器实现混入本规划。

每个缺口必须同时增加一个 focused 测试和一条报告证据。

### 3. 完成三条验收路径

固定以下最小矩阵：

| 路径 | 预期 |
|---|---|
| 默认场景 | 与 H1-H3 基线一致，摘要和事件顺序无非预期变化 |
| 增加已有设备实例 | 启动成功，设备、资源、物料、谱系和事件验收通过 |
| 删除设备实例 | 非关键设备删除后可运行；关键能力缺失时在启动前给出明确诊断 |

场景负责人只提交 profile、订单、fixture 和验收测试；核心负责人负责新设备类型、
物理行为和 adapter。

### 4. 收口或重新立项

满足退出条件后：

1. 在架构报告中记录三条路径的测试和仿真结果；
2. 将本规划移到 `archive-plans/`，从活动规划索引移除；
3. 如果仍需要新增设备类型、调度策略、数据库字段或主循环改造，另立专项规划。

## 依赖关系

```mermaid
flowchart LR
    S[场景 profile / 设备实例]
    V[启动前拓扑与能力校验]
    R[统一 runner]
    Q[RunSnapshot / 验收投影]
    P[持久化读取端口]

    S --> V --> R --> Q --> P
```

场景层只声明输入；校验层拒绝无效拓扑；应用层保持唯一 coordinator 和
`sim.step()` 所有权；持久化只消费快照或端口 DTO。

## 建议执行命令

```powershell
uv run pytest -q tests/test_v1_module_naming.py tests/test_v1_import_boundary.py
uv run pytest -q tests/test_v1_artifact_store.py tests/test_v1_contract_validation.py tests/test_v1_scene_profile.py
uv run pytest -q tests/test_v1_run_snapshot.py tests/test_v1_acceptance_projection.py
```

具备 CoppeliaSim 4.10 和 ZMQ 环境后，再执行默认场景和至少一个扩展设备场景的 focused
实机验收。没有实机环境时，只报告纯逻辑和契约测试结果。

## 退出条件

- 默认场景回归通过，`config_digest` 和 `layout_digest` 无非预期变化；
- 旧 schema 工件和旧运行记录仍可读取；
- 增加已有设备实例的场景通过；
- 删除非关键设备的场景通过；删除关键能力设备时能在启动前失败并说明原因；
- 快照和验收投影覆盖设备、资源、物料、谱系和事件顺序；
- 场景负责人可以只修改 profile、订单、fixture 和验收测试完成扩展；
- 未引入第二个 coordinator、第二个 `sim.step()` owner 或新的状态机。

## 不在本规划内

- 删除历史兼容别名或改写历史工件；
- 新设备类型的完整控制器和物理行为；
- 重写 `RunCoordinator` 主循环；
- 改变物料、谱系、资源锁或失败语义；
- 将当前仓库拆成多个发行项目。
