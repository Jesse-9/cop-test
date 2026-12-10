---
title: 当前项目结构与模块边界
type: reference
status: current
created: 2026-11-28
updated: 2026-11-30
scope: H-cli、H-api、H-application、H-domain、H-simulation、H-persistence、H-artifacts、H-scenarios、H-frontend
---

# 当前项目结构与模块边界

本文是代码结构的当前总览。它回答“方案实施后是否已经模块化拆分”：

> 项目已经完成单仓库内按职责拆分、稳定 H 模块命名和主要依赖方向收敛；仍然是一个 Python 发行项目加一个前端 workspace，不是多个独立发布包，也没有把运行核心拆成微服务。

模块化的判定以当前代码、导入边界测试和已完成实施报告为准：

- H 模块 ID 是稳定的逻辑边界，定义在 [`src/flexible_factory/modules.py`](../../../../src/flexible_factory/modules.py)；
- Python 导入名仍使用合法的 `flexible_factory.*`，`H-<name>` 不作为 Python 包名；
- `H-scenarios` 归属 `scenarios/` 和 `docs/scene_artifacts/` 等场景数据，不是独立 Python 包；
- `H-frontend` 是独立 React/TypeScript/Vite 工程；
- 运行时仍由一个应用编排层协调一个仿真 worker，`sim.step()` 仍只有一个控制责任人。

## 1. 顶层结构

```text
cop-test/
├─ src/flexible_factory/          Python 产品包
│  ├─ cli.py                      H-cli：命令入口
│  ├─ api/                        H-api：本地 HTTP 传输适配器
│  ├─ application/                H-application：用例、编排、运行边界
│  ├─ domain/                     H-domain：纯领域模型和策略
│  ├─ simulation/                 H-simulation：CoppeliaSim 适配和执行
│  ├─ persistence/                H-persistence：SQLite/SQLAlchemy/Alembic
│  ├─ artifacts/                  H-artifacts：场景工件仓库与迁移
│  ├─ spec.py / modules.py        产品契约、版本和 H 模块登记
│  └─ util.py                     低层无业务工具
├─ scenarios/                     H-scenarios：声明式场景 JSON
├─ docs/scene_artifacts/           H-scenarios：受保护场景包、manifest、current 指针
├─ frontend/                       H-frontend：订单工作台
├─ tests/                          契约、边界、领域、仿真和端到端测试
├─ tools/                          运维、Neo4j、数据库查看和性能工具
└─ docs/                           规划、报告、参考和验收证据
```

`src/flexible_factory` 由 `pyproject.toml` 作为一个发行项目安装。当前没有必要为每个 H 模块建立独立项目：模块之间共享领域对象、运行契约和同一仿真进程；拆成多个项目会增加版本同步、安装和本地调试成本，当前没有对应收益证据。

## 2. 模块登记与依赖图

```mermaid
flowchart LR
    CLI[H-cli\nflexible_factory.cli] --> APP[H-application\nuse cases / orchestration]
    API[H-api\nHTTP adapter] --> APP
    FE[H-frontend\nReact/Vite] -->|/api| API
    APP --> DOMAIN[H-domain\npure rules / models]
    APP --> SIM[H-simulation\nCoppeliaSim / executors]
    APP --> PERSIST[H-persistence\nDB repositories]
    APP --> ART[H-artifacts\nscene store]
    SCEN[H-scenarios\nJSON + manifest + projection] --> APP
    SCEN --> DOMAIN
    SIM --> DOMAIN
    PERSIST --> DOMAIN
    ART --> SPEC[product contracts]
    SIM --> SPEC
    DOMAIN --> SPEC
```

允许的主要方向是：

```text
H-cli / H-api / H-frontend
              ↓
        H-application
          ↓   ↓   ↓   ↓
 H-domain H-simulation H-persistence H-artifacts
```

其中 `H-frontend` 通过 HTTP 调用 `H-api`，不导入 Python；`H-scenarios` 是数据和应用层场景适配的逻辑归属，不直接创建仿真对象。

## 3. 模块职责、入口和上下游

| H 模块 | Python/目录落点 | 负责什么 | 主要入口/API | 上游调用方 | 下游依赖 |
|---|---|---|---|---|---|
| `H-cli` | `flexible_factory.cli` | 统一命令解析、参数映射、退出码和 JSON 输出 | `main()`；`scenario validate/run`、`order *`、`api serve`、`catalog *` | 用户、脚本、CI | `H-application`、少量 `H-artifacts`/错误映射 |
| `H-api` | `flexible_factory.api.server` | 本地 HTTP 传输适配；把请求映射到应用服务 | `/api/orders`、preview、版本、run/status/events、health | `H-frontend`、本地客户端 | `H-application`、领域错误和持久化查询 |
| `H-application` | `flexible_factory.application` | 用例编排、生命周期、订单、场景预检、运行协调、报告和端口 DTO | `OrderService`、`run_scenario_v1()`、`RunCoordinator`、`load_scenario_file()`、`validate_scenario()`、`project_catalog()` | `H-cli`、`H-api` | `H-domain`、`H-simulation`、`H-persistence`、`H-artifacts` |
| `H-domain` | `flexible_factory.domain` | 纯 Python 领域状态、订单/工艺模型、编译、调度策略、失败分类、profile 能力 | `ProcessCatalog`、`OrderSpec`、`OrderDagCompiler`、`OperationRuntime`、`default_catalog()`、`DispatchDecision` | `H-application`、`H-simulation`、`H-persistence` | `spec.py`、标准库；不依赖 DB/仿真 |
| `H-simulation` | `flexible_factory.simulation` | CoppeliaSim 连接、场景/布局、设备绑定、执行器、运动规划和 tick | `RunCoordinator` 装配所需 `FlowScene`、`ArmExecutor`、`AgvExecutor`、`binding_for()` | `H-application` | `H-domain`、`spec.py`、ZeroMQ/CoppeliaSim |
| `H-persistence` | `flexible_factory.persistence` | SQLite schema、Alembic、目录/订单/运行记录/知识图谱仓储 | `CatalogRepository`、`OrderRepository`、`RunRecorder`、`create_engine()` | `H-application`、离线工具 | `H-domain`、SQLAlchemy/Alembic/SQLite |
| `H-artifacts` | `flexible_factory.artifacts` | 场景工件查找、manifest 校验、迁移和保护规则 | `ArtifactStore`、`migrate_artifact()`、工件校验 API | `H-application`、CLI | `spec.py`、文件系统 |
| `H-scenarios` | `scenarios/`、`docs/scene_artifacts/`、`application/scenario.py` | 场景 JSON、manifest、场景目录投影和设备增删声明 | `ScenarioSpec`、`ScenarioValidation`、`ScenarioCatalogProjection`、`scenario validate/run` | 用户/CLI、订单运行 | `H-domain`、`H-artifacts`、`H-application`；物理绑定由 `H-simulation` 提供 |
| `H-frontend` | `frontend/` | 订单编辑、preview、版本和运行状态工作台 | React 页面、`/api` client、Vite dev server | 用户浏览器 | `H-api` |

## 4. 依赖边界和禁止依赖

### H-domain

- 只能保存业务值、规则和状态转移；不导入 SQLAlchemy、SQLite、CoppeliaSim 或 persistence。
- `ProcessCatalog`、`OrderSpec`、`OperationGraph` 和 `OperationRuntime` 是领域状态所有者。
- `domain/scheduling.py` 只接收快照并返回可序列化决策，不申请资源、不改运行状态；设备可接单状态由快照中的 `DeviceState` 提供，`DeviceStateRegistry` 只保存来源/时间/证据，不保存 BUSY，也不访问仿真句柄。

### H-persistence

- 只依赖领域数据、低层工具和数据库库；不导入 `application`、`simulation` 或 `cli`。
- ORM 对象不越过边界；应用层收到领域数据类、DTO 或端口结果。
- 静态目录、订单版本、运行记录、知识图谱分区独立；运行记录不在 `sim.step()` 热路径逐条写库。
- `knowledge_mapping` 只从已发布知识生成语义映射审查清单，不生成 catalog release，也不修改知识抽取状态。

### 物料、谱系与持久化的所有权

| 数据 | 权威所有者 | 持久化形态 | 说明 |
|---|---|---|---|
| 物料类型、区域规则、UID 父子关系和合流约束 | `H-domain` 的 `MaterialRegistry` / `domain.materials` | 通过 `RunSnapshot.materials`、`genealogy` 作为运行记录写入 | 规则和状态转移必须先在领域层成立，数据库不反向决定业务状态 |
| 仿真中的物理物料状态 | `H-simulation` 的 `MaterialManager` | 不直接写数据库；随运行快照或事件摘要记录 | 只管理 `SPAWNED` 到 `RELEASED` 等物理生命周期，以 UID 与领域谱系关联 |
| 静态物料类型目录 | `H-persistence` 的 `MaterialTypeRecord` | 目录 seed / SQLite 表 | 这是可查询的静态参考数据，不是运行期物料账本 |
| 谱系和运行事件 | `H-application.run_snapshot` 组装，`H-persistence` 记录 | `RunRecorder` 批量写入运行记录 | 快照是持久化边界，避免 persistence 依赖 coordinator 的可变内部对象 |

因此，物料和谱系没有把全部逻辑直接塞进 persistence：数据库保存可重建、可审计的记录，`H-domain` 保持可测试的业务不变量，`H-simulation` 保持物理句柄和状态机隔离。需要查询或回放时走快照/记录端口，不从数据库对象反向驱动正在运行的协调器。

### H-application

- 允许装配 simulation/persistence/artifacts，因为它是用例边界；不把 ORM、CoppeliaSim handle 或线程对象暴露给 API/前端。
- `application/ports` 和 `run_snapshot.py` 只使用普通 DTO/Protocol，不反向依赖 persistence 或 simulation。
- `RunCoordinator` 仍是唯一运行时编排者和 `sim.step()` owner；不要新增第二个 runner 或第二个 worker。

### H-simulation

- 负责物理对象、alias、controller、executor、资源申请和仿真时间推进。
- 不负责解析场景 JSON、不写订单数据库、不决定 HTTP 响应。
- 设备 ID 只有在 `device_binding.py`、manifest alias 和 executor/adapter 均具备时，才能被场景投影的 `devices.add` 激活。

### H-api/H-cli/H-frontend

- 都是适配层：参数、协议和展示可以转换，业务规则必须下沉到 application/domain。
- API 默认只绑定 loopback；frontend 不直接访问 CoppeliaSim，也不生成运行时 UID 或物料账本。

## 5. 场景输入的实际链路

```mermaid
sequenceDiagram
    participant U as 用户/CLI
    participant J as scenarios/*.json
    participant A as H-artifacts
    participant P as manifest/profile
    participant C as H-application projection
    participant O as H-domain order compiler
    participant R as OrderService/RunCoordinator
    participant S as H-simulation

    U->>J: scenario validate/run
    J->>C: ScenarioSpec
    C->>A: 查找 artifact_id
    A-->>P: manifest + scene capabilities
    C->>C: baseline + devices.add/remove
    C-->>O: 投影 ProcessCatalog
    O-->>C: 编译/候选校验
    C-->>R: ScenarioRunContext + active_device_ids
    R->>S: 装配场景、绑定活动设备
    S-->>R: 运行快照/事件/设备视图
```

### scenario JSON、manifest 和目录投影分别由谁产生

| 对象 | 产生者 | 产生时机 | 作用 |
|---|---|---|---|
| 场景 JSON | 场景开发者/用户或场景工具 | 运行前提交一个声明式场景输入 | 选择 artifact、profile、订单、车队、路径复用和设备 add/remove |
| `manifest.json` | `H-artifacts` 的工件构建/迁移流程 | 创建或迁移场景工件时 | 描述真实工件的 schema、alias、模型、布局、profile 能力和 digest；不是运行时场景参数 |
| 场景目录投影 | `H-application.catalog_projection` | `scenario validate` 和 `scenario run` 预检阶段 | 从完整静态目录构造本次运行的只读活动目录；逻辑删除设备，不删除工件或数据库事实 |
| 运行快照 | `H-application.run_snapshot` | 运行结束或记录边界 | 记录本次活动设备、工序、物料、谱系、资源事件和运行事件 |

`devices.add` 不是动态创建 CoppeliaSim 对象。它只能激活已经登记、绑定、且在目标 manifest 中有 alias 的设备实例；新物理设备仍需先在 `H-simulation` 和场景工件中完成绑定。

## 6. 典型运行路径

### 默认 CLI 场景

```text
flexible-factory scenario validate
  → H-cli 解析参数
  → H-application.load/validate_scenario
  → H-artifacts 读取 manifest
  → H-application.catalog_projection 投影目录
  → H-domain 订单编译和 profile/候选校验

flexible-factory scenario run
  → 重复同一预检
  → H-application.OrderService.run_sync
  → H-simulation 场景/执行器/RunCoordinator
  → H-application.run_snapshot
  → H-persistence 批量运行记录（若启用）
```

### 前端订单路径

```text
H-frontend → HTTP /api → H-api → H-application.orders
           → H-domain validator/compiler
           → H-persistence order version
           → H-application worker → H-simulation
```

API handler 不持有仿真连接；前端不绕过 API。订单版本、目录版本和 artifact ID 在启动时绑定并保持不可变。

## 7. 当前已拆分与仍保留的聚合

### 已完成

- H 模块 ID、manifest/contract/module metadata 和旧阶段名称兼容别名已统一。
- application ports、运行快照、验收只读投影已从 persistence/coordinator 责任中收敛出来。
- 场景 JSON、场景预检、目录投影、逻辑删除和稳定 `ScenarioError.code` 已接入 CLI 和订单 runner。
- 仿真运动规划已拆出 motion 子模块；执行契约已拆出 `simulation/execution/`；控制器已有 base/motion/station/flow 层次。
- import boundary 测试约束 domain/persistence/application ports/API 的关键边界。

### 有意保留的聚合

- `application/coordinator.py` 仍集中 tick 顺序、资源申请、提交、冻结和状态收敛；拆开会复制可变状态。
- `application/lifecycle.py` 仍集中工件生命周期、运行锁和启动准入。
- `application/orders.py` 仍集中订单服务和 worker 边界，避免 API 直接操作运行对象。
- `domain/operation_runtime.py` 仍是工序实例生命周期唯一状态所有者。
- `simulation/scene.py`、`unit_controller*.py` 仍把句柄/alias/控制器层次保留在仿真边界内。

这些文件可以继续优化，但当前没有足够的测试隔离、循环依赖或状态所有权问题证明需要再次拆包；不应以“模块数量”作为完成标准。

## 8. 是否需要拆成多个项目

当前建议保持：

```text
一个 Python 项目（H-cli/H-api/H-application/H-domain/H-simulation/H-persistence/H-artifacts）
+ 一个 frontend workspace（H-frontend）
+ 一个场景数据目录（H-scenarios）
```

只有出现以下具体需求时，才考虑拆成独立项目：

1. `H-domain` 需要被多个产品独立发布并拥有独立版本节奏；
2. `H-persistence` 或 `H-simulation` 需要在不同运行环境独立部署；
3. 团队权限、发布流水线或依赖冲突已经无法在单仓库解决；
4. 有稳定的跨项目 API/事件契约和对应集成测试。

在这些条件出现前，推荐用当前包边界、import boundary 测试、端口 DTO 和目录投影保持解耦。这样扩展场景的同学可以主要在 `H-scenarios`、`application/scenario.py` 和工件/manifest 约束内工作，只有新增真实设备时才进入 `H-simulation`。

## 9. 相关权威文档

- 工程约束和运行陷阱：[`PROJECT_ENGINEERING_REFERENCE.md`](../../../../PROJECT_ENGINEERING_REFERENCE.md)
- 当前实施资料索引：[`docs/implementation/README.md`](../../README.md)
- 应用边界实施报告：[`v1-application-module-boundaries.md`](../../reports/architecture/v1-application-module-boundaries.md)
- 场景输入与 CLI 实施报告：[`v1-scenario-input-cli.md`](../../reports/architecture/v1-scenario-input-cli.md)
- 仿真模块清单：[`simulation-module-inventory.md`](../simulation/simulation-module-inventory.md)
- H 模块登记：[`src/flexible_factory/modules.py`](../../../../src/flexible_factory/modules.py)
