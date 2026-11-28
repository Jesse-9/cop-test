---
title: H 模块命名与阶段标签迁移规划
type: plan
status: implemented
created: 2026-11-27
updated: 2026-11-27
scope: 当前运行代码、场景工件、测试和文档中的模块命名
related:
  - ../../plans/architecture/scenario-extension-boundaries.md
  - ../../../../PROJECT_ENGINEERING_REFERENCE.md
  - ../../reports/architecture/v1-h-module-naming-migration.md
---

# H 模块命名与阶段标签迁移规划（已实施）

> 状态：H0–H4 已实施，H5 保留兼容别名；实施事实、版本边界、验证结果和
> 别名删除条件见
> [实施报告](../../reports/architecture/v1-h-module-naming-migration.md)。
> 本文件只供历史追溯，不再作为活动规划维护。

## 目标

去掉运行代码和当前协作文档中依赖 `Stage1`、`Stage2`、`Stage3`、`Stage4` 的职责命名，
改用稳定的业务职责名称，并为模块提供统一的 `H-<name>` 人类可读标识。

这次迁移不把历史阶段记录抹掉。已经写入场景工件、运行证据、数据库或迁移记录的
`stage4` 等值必须继续可读；新代码和新文档不再把阶段编号当作模块边界。

## 重要约束

`H-<name>` 适合作为文档、模块目录、工件 manifest 和日志中的显示 ID，但连字符不能
出现在 Python 导入标识符中。因此采用两套对应名称：

| 用途 | 规范形式 | 示例 |
|---|---|---|
| 人类可读模块 ID | `H-<name>` | `H-application` |
| Python 包/模块 | 现有合法 snake_case 名称 | `flexible_factory.application` |
| Python 类 | 业务职责名 | `RunCoordinator` |
| 配置/字段名 | `snake_case` | `module_id: h-application` |
| 文件目录 | 现有 Python 包名或 `h_<name>` 数据目录 | `application/`、`scenarios/` |

不建议把 Python 包改成 `H-application`，因为这不是合法导入名，也会给 setuptools、
测试、类型检查和 IDE 引入无效复杂度。

## 目标模块命名

```text
H-cli          -> flexible_factory.cli
H-api          -> flexible_factory.api
H-application  -> flexible_factory.application
H-domain       -> flexible_factory.domain
H-simulation   -> flexible_factory.simulation
H-persistence  -> flexible_factory.persistence
H-artifacts    -> flexible_factory.artifacts
H-scenarios    -> scenarios/ 与场景工件目录
H-frontend     -> frontend/
```

依赖方向保持：

```mermaid
flowchart TD
    CLI[H-cli]
    API[H-api]
    APP[H-application]
    DOMAIN[H-domain]
    SIM[H-simulation]
    PERSIST[H-persistence]
    ART[H-artifacts]
    SCENE[H-scenarios]
    UI[H-frontend]

    CLI --> APP
    API --> APP
    UI --> API
    APP --> DOMAIN
    APP --> SIM
    APP --> PERSIST
    APP --> ART
    SCENE --> APP
    SIM --> DOMAIN
    PERSIST --> DOMAIN
```

`H-` 是模块识别前缀，不代表运行时层级，也不允许用它绕过依赖方向。

## 核心类和状态命名映射

先按职责命名，避免把旧阶段编号直接换成另一个编号：

| 当前名称 | 目标名称 | 所属模块 | 说明 |
|---|---|---|---|
| `Stage4Coordinator` | `RunCoordinator` | `H-application` | 唯一拥有运行编排和仿真步进顺序的协调器 |
| `Stage4Task` | `OperationTask` | `H-domain` | 工序执行任务；生命周期由 `OperationRuntime` 管理 |
| `Stage1UnitController` | `BaseUnitController` | `H-simulation` | 最小执行器生命周期和公共接口 |
| `Stage2UnitController` | `MotionUnitController` | `H-simulation` | 运动、抓取和接触相关能力 |
| `Stage3UnitController` | `StationUnitController` | `H-simulation` | 工位、托盘和站间行为 |
| `Stage4UnitController` | `FlowUnitController` | `H-simulation` | 当前生产流执行行为 |
| `Stage2TaskState` | `MotionTaskState` | `H-simulation` | 运动层状态，不用阶段编号表达 |
| `Stage2Safety` | `MotionSafety` | `H-simulation` | 运动安全观察与判定 |
| `Stage4Coordinator.step()` | `RunCoordinator.step()` | `H-application` | 保持唯一 step owner 的语义 |

以上目标名是规划名。实际改名时应以现有公开调用面和测试证据为准；若某个类同时承担
多个职责，应先拆职责，再改名。

## 兼容策略

迁移期间保留旧名的兼容别名，但新代码不得继续引用旧名：

```python
class RunCoordinator:
    ...


# Temporary compatibility alias; remove after all callers migrate.
Stage4Coordinator = RunCoordinator
```

兼容别名必须满足：

- 只放在原模块的兼容出口，不复制实现；
- 新测试优先使用目标名；
- 旧别名标记迁移期限和删除条件；
- 不在新的业务逻辑、日志或文档中产生 `Stage4` 名称。

不允许同时维护两份控制器、两份 coordinator 或两套状态机。

## 阶段标签的处理规则

### 当前代码和新接口

以下内容迁移到职责命名：

- 类名、函数名、枚举名；
- `STAGE4_*`、`STAGE2_*` 等仅表示实现层次的常量；
- 新增日志、错误码、接口字段和模块说明；
- 当前规划和协作文档中的模块关系描述；
- 新测试文件名和测试标题。

示例：

```text
STAGE4_CONTROLLER_ID -> FLOW_CONTROLLER_ID
STAGE4_PHASE         -> FLOW_EXECUTION_PROFILE
STAGE4_COORDINATOR   -> RUN_COORDINATOR_ID
```

### 历史记录和兼容读取

以下内容不做破坏性重写：

- 已发布场景工件的 `source_artifact_id`；
- 已完成运行证据和报告路径；
- 数据库中已有的来源字段；
- Alembic 历史 revision 文件名和 revision 内容；
- 归档规划、历史验收报告和用于复现的旧测试证据。

新字段可以增加规范值：

```json
{
  "module_id": "h-simulation",
  "module_name": "simulation",
  "legacy_phase": "stage4"
}
```

读取端同时接受 `stage4` 和 `h-simulation`，写入端从迁移完成后只写规范字段；旧字段
保留到所有消费者升级完成。

## 迁移步骤

### H0：建立命名清单

1. 扫描 `src/`、`tests/`、活动文档、manifest、配置和报告索引中的阶段标签。
2. 为每个标签记录实际职责、公开调用方、持久化位置和是否属于历史证据。
3. 确认每个目标名只有一个职责和一个权威实现。
4. 冻结本表作为迁移映射，避免合作分支各自改出不同名字。

### H1：先定义模块 ID

1. 在 `spec.py` 或独立的稳定常量模块中定义 `H_MODULE_IDS`。
2. 在场景 manifest、运行快照和诊断输出中增加 `module_id`。
3. 给 `h-simulation`、`h-application`、`h-domain`、`h-persistence` 增加契约测试。
4. 暂时继续输出旧 `legacy_phase`，验证新旧读取兼容。

### H2：改类名和接口名

1. 先改 `RunCoordinator`、`OperationTask` 等核心名称。
2. 在原路径保留兼容别名。
3. 批量迁移生产代码和新测试的导入。
4. 检查类型注解、日志、错误码和序列化字段。
5. 保持唯一 `RunCoordinator.step()` 和唯一 `sim.step()` 所有权。

### H3：改配置和执行器命名

1. 将 `STAGE*_` 常量按职责重命名。
2. 为控制器建立 `BaseUnitController`、`MotionUnitController`、
   `StationUnitController`、`FlowUnitController` 的继承关系。
3. 将执行器注册、设备绑定和能力目录改用 `module_id`/`device_type`。
4. 保留旧配置键的只读兼容解析，禁止新配置继续生成旧键。

### H4：迁移场景和验收体系

1. 新场景目录使用 `H-scenarios` 作为模块标识。
2. 场景 profile 记录设备类型、能力和 `module_id`，不记录阶段编号。
3. 新验收按模块职责检查设备、资源、物料、谱系和事件顺序。
4. 已有工件通过新读取器验证，不直接修改受保护场景文件。

### H5：清理和收口

满足以下条件后才删除兼容别名：

- 所有生产导入已使用目标名；
- 测试和 CLI 不再依赖旧类名；
- 工件、数据库和报告读取兼容已覆盖；
- 至少一个完整场景和一个扩展设备场景通过回归；
- 文档索引和协作指南已改用 `H-<name>`；
- 已记录旧名称到目标名称的迁移说明。

## 合作开发边界

场景负责人使用 `H-scenarios`：

- 增加或删除已有设备类型的实例；
- 增加 profile、订单变体、fixture 和验收测试；
- 通过 `device_type` 和能力声明引用 `H-simulation` 已注册能力。

仿真负责人维护 `H-simulation`：

- CoppeliaSim 对象绑定；
- 控制器、执行器状态和物理行为；
- 新设备类型及其能力注册。

应用负责人维护 `H-application`：

- 场景装载和校验编排；
- 运行用例、快照和端口；
- `RunCoordinator` 的调度和 step 顺序。

领域和持久化负责人分别维护 `H-domain`、`H-persistence` 的规则和数据适配，不由
场景分支直接修改。

## 验收标准

- 新代码和新文档使用职责名，不新增 `Stage4` 等阶段标签。
- `H-<name>` ID 在 manifest、运行快照和模块文档中一致。
- Python 导入仍使用合法的 `flexible_factory.<package>` 名称。
- 旧工件、历史证据和数据库记录仍可读取。
- 兼容别名不包含重复实现。
- 导入边界测试禁止 `domain -> persistence`、`persistence -> application` 等反向依赖。
- 场景、订单、设备能力和运行结果的验收语义不变。

## 结论

采用“`H-<name>` 作为模块 ID、职责名作为 Python 类名、现有包名作为导入名”的三层
命名方案。先引入规范名和兼容层，再迁移代码、配置、场景工件和文档，最后删除旧别名。
这样可以去掉阶段标签对新协作的影响，同时保留已有工件和运行证据的可复现性。
