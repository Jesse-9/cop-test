---
title: 扩展场景与设备拓扑边界规划
type: plan
status: implemented
created: 2026-11-27
updated: 2026-11-28
scope: 场景定义、设备拓扑、场景文件格式、CLI 与验收闭环
related:
  - ./scenario-contract-acceptance-closeout.md
  - ../../reports/architecture/v1-scenario-contract-acceptance-closeout.md
  - ../../reports/architecture/v1-scenario-input-cli.md
  - ../../reports/architecture/v1-h-module-naming-migration.md
---

# 扩展场景与设备拓扑边界规划（已实施）

> 状态：WP0–WP3 与纯逻辑 WP4 已实施；场景 JSON、目录投影、
> `scenario validate/run`、订单 runner 透传和运行 summary 已落地。CoppeliaSim
> 4.10 实机已完成 dual full_flow 与 cart_2 删除 bracket-only 场景；single
> full_flow 仍受既有 E 臂托盘问题限制。实施事实、版本、测试和未实施边界见
> [场景文件与 scenario CLI 实施报告](../../reports/architecture/v1-scenario-input-cli.md)。
> 本文件只供历史追溯；新设备物理绑定、HTTP API 和设备表仍未实施。

## 目标

允许场景开发同学通过一个**声明式场景文件**组合已有设备实例、选择订单和运行
参数，并在启动前完成能力/绑定/引用校验；不修改 `RunCoordinator` 主循环，不复制
`sim.step()` owner，不新增第二套 runner。

本规划只处理当前可闭环的最小实现：

- 新增场景 JSON 文件格式与版本；
- 新增 `scenario validate` / `scenario run` CLI 子命令；
- 复用现有 `validate_scenario_catalog()`、`SceneCapabilities`、
  `RunSnapshot.devices` 和 `OrderService`；
- 设备增删只支持**已注册且已绑定**的实例；`devices.add` 通过场景目录投影激活
  已注册实例，但不创建物理对象；新设备 ID 的物理绑定/控制器仍是
  `H-simulation` 的后续工作。

已完成的删除预检、profile 设备投影和快照设备投影见
[场景契约收尾报告](../../reports/architecture/v1-scenario-contract-acceptance-closeout.md)。

## 核心判断

| 变化 | 责任边界 | 本规划处理 |
|---|---|---|
| 组合已有设备实例 | 场景文件声明 + 场景目录投影 | ✅ `devices.add`（必须已注册/已绑定） |
| 删除已有设备实例 | 场景文件声明 + 场景目录投影 + 启动前校验 | ✅ `devices.remove`（逻辑删除） |
| 修改设备数量/位置/区域/容量 | 场景配置或工件 | ⏳ 需 `H-simulation` 工件与绑定 |
| 新增设备类型/控制器/状态机 | `H-simulation` 负责人 | ❌ 另立 adapter 工作包 |
| 改变资源锁/任务/物料/谱系语义 | `H-domain`/`H-application` 评审 | ❌ 不在本规划 |
| 新增数据库事实/查询 | `H-persistence` | ❌ 设备表不在闭环内 |
| 新设备实例的物理绑定 | `H-simulation` | ❌ 本规划明确拒绝并给出诊断 |

## 目标路径

```mermaid
flowchart LR
    File[H-scenarios: scenario JSON] --> Loader[H-application: scenario.py]
    Loader --> Projection[H-application: ScenarioCatalogProjection]
    Projection --> Preflight[validate_scenario_catalog]
    Projection --> Run[OrderService / RunCoordinator]
    Run --> Snapshot[RunSnapshot.devices]
    Snapshot --> Report[CLI 输出 / 现有运行记录]
```

场景文件只声明输入；`H-application` 的目录投影层生成本次运行专用的不可变目录视图，
`H-domain` 保持设备/能力/候选规则，`H-application` 负责预检和运行编排，
`H-simulation` 拥有物理绑定/控制器，`H-persistence` 只消费现有端口。

## 场景目录投影层

新增 `application/catalog_projection.py`，作为场景输入与领域目录之间的唯一适配层。
它不导入 CoppeliaSim，不写数据库，也不修改全局 `default_catalog()`。

```python
@dataclass(frozen=True)
class ScenarioCatalogProjection:
    catalog: ProcessCatalog
    active_device_ids: tuple[str, ...]
    added_device_ids: tuple[str, ...]
    removed_device_ids: tuple[str, ...]
    report: Mapping[str, object]


def project_catalog(
    catalog: ProcessCatalog, *,
    added_device_ids: Iterable[str] = (),
    removed_device_ids: Iterable[str] = (),
    baseline_device_ids: Iterable[str] = (),
) -> ScenarioCatalogProjection: ...
```

投影规则固定为：

1. `catalog.devices` 是已登记设备全集。`baseline_device_ids` 必须由场景 profile
   的目录策略显式给出，代表本次场景的逻辑基线；投影函数不得默认取全集。
   manifest 证明物理对象和 alias 存在，但不直接定义逻辑激活状态。
2. `devices.add` 只能从 `catalog.devices` 中选择，并且必须通过
   `binding_for(device_id)`，且绑定所需 alias 必须存在于目标工件 manifest；
   它把实例加入 `active_device_ids`，是幂等的。add 只激活场景逻辑目录，
   不覆盖 `single`/`dual` 车队分配策略，也不保证设备会被本次订单选用。
3. `devices.remove` 只能从已登记实例中选择；它从 `active_device_ids` 移除，属于
   **本次运行的逻辑删除**，不删除工件对象、alias、绑定表或数据库事实。
4. 同一 ID 同时出现在 `add` 和 `remove` 时拒绝；未知 ID 与无静态绑定 ID 分别返回
   稳定错误码。
5. 投影会复制 `ProcessCatalog` 及其 `OperationTemplate.candidate_devices`，候选
   只保留 `active_device_ids`；源目录保持不变。每个模板的原始候选 ID 保存在
   投影报告的 `original_candidate_devices` 中用于诊断，不混入编译/运行目录。
   过滤后候选为空时，目录预检拒绝运行并返回 `缺少可用候选设备`。
6. **同一份投影目录**必须传给订单编译器、`OrderRunCommand`、`order_runner`、
   `RunCoordinator` 和运行快照映射，禁止只在某一层过滤设备。

`devices.add` 的边界是“激活已存在的目录实例”，不是创建新设备。当前 profile 能力
会列出已登记的 `cart_2`，因此若某 profile 的逻辑基线也包含它，`add: ["cart_2"]`
是幂等空操作，不能作为“新增候选”的验收用例。有效用例应选取已注册、已绑定、在
工件中存在但被该 profile 基线排除的设备；当前没有这种默认样例时，测试中构造最小
profile 基线。即使激活成功，`single` 仍不会分配 `cart_2`，只有 `dual` 车队策略会
使用它。

## 场景文件 v1

目录：`scenarios/<scenario_id>.json`，是**数据目录，不是 Python 包**。
版本：`SCENARIO_SPEC_VERSION = "v1_scenario_20261128"`（新增于 `spec.py`）。

```json
{
  "schema_version": "v1_scenario_20261128",
  "scenario_id": "full_flow_with_cart2",
  "artifact_id": "v1/L5_UFLOW/v005_20261117_110924",
  "scene_profile": "full_flow",
  "order": {"order_id": "order-full-flow-001", "version": 1},
  "transport_fleet": "dual",
  "max_sim_time": 1200.0,
  "path_reuse": "off",
  "record_video": false,
  "devices": {"add": ["cart_2"], "remove": []}
}
```

| 字段 | 必填 | 规则 |
|---|---|---|
| `schema_version` | 是 | 必须等于 `SCENARIO_SPEC_VERSION` |
| `scenario_id` | 是 | `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`，与文件名一致 |
| `artifact_id` | 是 | 现有工件 ID；由 CLI/服务解析 manifest |
| `scene_profile` | 是 | 场景文件的期望值；必须与 manifest 判定 profile 一致，manifest 是权威来源 |
| `order.order_id` / `order.version` | 是 | 指向已存在订单版本；本版不支持 variant 自动创建 |
| `transport_fleet` | 否 | `single`/`dual`，默认 `single` |
| `max_sim_time` | 否 | >0，默认 1200 |
| `path_reuse` | 否 | `off` 或现有 `PATH_REUSE_MODES`，默认 `off` |
| `record_video` | 否 | bool，默认 false；控制仿真录像，不控制数据库运行记录 |
| `devices.add` | 否 | 每个 ID 必须在目录且 `binding_for()` 有静态绑定；通过目录投影激活实例 |
| `devices.remove` | 否 | 每个 ID 必须在目录；通过目录投影逻辑删除；与 `add` 冲突即拒绝 |
| 其它字段 | — | 严格拒绝未知字段 |

本版只覆盖订单运行可表达的字段：`batch`/`fault` 等 legacy scenario 参数不在
场景文件中，避免把 `run_scenario_v1` 的批次/故障语义错误地套到订单 DAG 运行。

## 版本与兼容

- 新增 `SCENARIO_SPEC_VERSION = "v1_scenario_20261128"`；字段、默认值或校验语义
  变化时递增，旧文件按版本拒绝或显式兼容，不静默降级。
- `SCENARIO_EXTENSION_POLICY_VERSION` 保持 `v1_scenario_extension_20261127`；
  只有 `devices.add/remove` 或候选可用性语义变化时才递增。
- 不改 `SCHEMA_VERSION`、`SCENE_CONTRACT_VERSION`、`config_digest()`/
  `layout_digest()` 或 `PRODUCT_VERSION`；场景文件是运行输入，不写入工件、
  订单版本或 DAG digest。
- 场景文件不是历史证据格式；首批文件从 v1 开始，不兼容未发布的草图字段。

`devices.add` 只表示“把已登记实例加入本次场景目录投影”，不会创建新的物理对象、
别名或控制器。全新 ID（例如 `agv_2`）在 v1 返回 `SCENARIO_DEVICE_UNBOUND` 或
`SCENARIO_DEVICE_NOT_REGISTERED`，提示先由 `H-simulation` 完成绑定、对象 alias 和
adapter；本规划不伪造可运行性。
`devices.remove` 通过投影后的目录调用 `validate_scenario_catalog()` 检查：每个工序
至少保留一个可用候选；删除关键能力设备时在启动前失败。

## 场景 JSON 与工件 manifest 的生产关系

两者由不同组件、在不同生命周期产生：

| 文件 | 生产者 | 产生时机 | 作用 | 是否可变 |
|---|---|---|---|---|
| `scenarios/<scenario_id>.json` | 场景开发者/场景 PR | 设计或调整一次可运行场景时手工编写并提交 | 声明 artifact、订单版本、profile 期望值、设备投影和运行选项 | 可通过新 PR 修改 |
| 工件 `manifest.json` | `H-scenarios` 工件生命周期；`LifecycleManager.save()` 调用 `build_manifest()` | build 或 migrate 完成校验并执行 `save()`、创建新工件时生成；`load()` 只读取已有 manifest，不产生新文件 | 记录该物理工件的对象 alias、布局、digest、profile 和构建事实 | 工件保存后只读；变更必须生成新工件 |

`scenario validate/run` 的读取顺序是：读取场景 JSON → 解析 `artifact_id` → 读取该
工件的 `manifest.json` → 以 manifest 判定实际 profile/物理能力 → 将 JSON 中的
`scene_profile` 作为一致性断言 → 生成 `ScenarioCatalogProjection` → 预检/运行。
场景 JSON 不写入 manifest，也不改变工件 digest；工件变更时先生成新 manifest，再由
场景开发者更新 JSON 的 `artifact_id`。

## CLI 与参数命名

```text
flexible-factory scenario validate --file scenarios/full_flow_with_cart2.json [--db ...] [--catalog-source code|db] [--json]
flexible-factory scenario run      --file scenarios/full_flow_with_cart2.json [--db ...] [--catalog-source code|db]
```

- `scenario validate`：只读解析文件、工件 manifest、订单版本、目录/绑定预检；
  `--db` 沿用现有 `order`/`catalog` 命令的命名，只用于读取订单版本元数据；不新增
  `--database` 别名；成功退出 0，场景文件/语义预检失败退出 1。
  `--json` 输出 `validate_scenario_catalog` 报告和 `scenario_id`。
- `scenario run`：先执行同一预检，再复用 `OrderService.run_sync(order_id, version,
  ...)` 和现有 runner 启动；不新增第二套 worker、不复制 `sim.step()`。
- 数据库、工件根目录、仿真地址、日志、运行锁和输出目录沿用 `order start`/`run` 的
  现有参数命名；场景文件中的 `transport_fleet`、`path_reuse`、`record_video` 和
  `max_sim_time` 是语义配置，v1 不允许 CLI 重写，避免同一参数两处定义。
- JSON 字段使用领域命名（`artifact_id`、`scene_profile`、`transport_fleet`、
  `max_sim_time`、`path_reuse`、`record_video`）；CLI 只承载文件路径和运行基础设施参数。
- `record_video` 对应现有 `--record` 视频录制开关；它与 `--run-records`（是否写入
  数据库运行记录）无关，场景文件 v1 不配置运行记录持久化。
- `scenario run` 的启动前 `ScenarioError` 返回 2，沿用现有 CLI 的配置/启动前置
  约定；进入运行后沿用 `OrderService` 的结果映射：`SUCCEEDED` 为 0，其它运行
  终态为 1。`scenario validate` 的场景契约或语义失败返回 1。

## 稳定错误码

新增 `ScenarioError`（`code` 为稳定字符串），CLI 只展示 `code + message`，不把
Python 异常类名作为外部契约。v1 错误码如下：

| 错误码 | 触发条件 | 退出码 |
|---|---|---:|
| `SCENARIO_FILE_INVALID` | JSON 不可解析、顶层类型错误、必填字段缺失或类型错误 | validate: 1; run: 2 |
| `SCENARIO_UNKNOWN_FIELD` | 出现未声明字段 | validate: 1; run: 2 |
| `SCENARIO_VERSION_UNSUPPORTED` | `schema_version` 不支持 | validate: 1; run: 2 |
| `SCENARIO_ARTIFACT_NOT_FOUND` | `artifact_id` 无法解析 | validate: 1; run: 2 |
| `SCENARIO_ARTIFACT_MISMATCH` | JSON 的 profile/工件能力与 manifest 不一致 | validate: 1; run: 2 |
| `SCENARIO_ORDER_NOT_FOUND` | 订单或版本不存在 | validate: 1; run: 2 |
| `SCENARIO_DEVICE_NOT_REGISTERED` | `add/remove` 引用了目录中不存在的 ID | validate: 1; run: 2 |
| `SCENARIO_DEVICE_UNBOUND` | 设备没有静态绑定/adapter，或工件缺少所需 alias | validate: 1; run: 2 |
| `SCENARIO_DEVICE_ADD_REMOVE_CONFLICT` | 同一 ID 同时 add 和 remove | validate: 1; run: 2 |
| `SCENARIO_DEVICE_REMOVAL_INVALID` | 删除后工序无可用候选、资源或引用悬空 | validate: 1; run: 2 |
| `SCENARIO_PREFLIGHT_FAILED` | 聚合后的目录、订单或工件预检失败 | validate: 1; run: 2 |

错误码是机器可读契约，退出码按子命令/阶段映射：`validate` 的契约和预检错误为
1；`run` 在创建运行记录、取得运行锁或连接仿真前遇到同类错误为 2。运行启动后，
不把 runner 的业务终态改写成 `ScenarioError`，沿用现有 `OrderService` 结果映射。

## 运行时接线

只做四处最小改动，不新建 `ScenarioRunner`：

1. `application/scenario.py`：`ScenarioSpec` 数据类 + JSON loader + `validate()`；
   只读，不 import simulation 句柄。
2. `application/catalog_projection.py`：实现 `ScenarioCatalogProjection` 和
   `project_catalog()`；源目录不可变，统一处理 add/remove、候选过滤和稳定错误码。
3. `application/orders.py` / `application/order_runner.py`：`OrderRunCommand`
   携带投影目录或投影标识及 add/remove 诊断，`OrderService.start/run_sync` 使用
   同一投影目录；订单 DAG、持久化 schema 和 worker 生命周期不变。
4. `application/coordinator.py`：接受已经投影的 `ProcessCatalog`，不再自行推断
   场景删除；保持唯一 `RunCoordinator.step()` owner。
5. `cli.py`：新增 `scenario` 子命令组，只做参数解析、调用 loader/投影/预检/现有
   `OrderService`，并捕获 `ScenarioError` 输出稳定错误码。

投影后的 `active_device_ids` 是订单编译、候选选择、协调器和快照映射共享的唯一
逻辑设备集合。`devices.add` 只有在 ID 不属于 profile 基线时才改变该集合；车队策略
仍单独决定 `cart_2` 是否实际承运，`dual` 仍要求 `cart_2` 在投影目录和工件中可用。

## 工作包

### WP0 契约冻结

- 在 `spec.py` 增加 `SCENARIO_SPEC_VERSION`；
- 冻结 JSON 字段、错误码、CLI 名称和退出码；
- 新增 `tests/fixtures/scenarios/` 的合法/非法样例；
- 不写代码逻辑，先补文档和 fixture。

### WP1 场景 loader 与预检

- 新增 `application/scenario.py`：严格 JSON、未知字段、必填/类型/范围校验；
- 解析 `artifact_id`/`scene_profile`/订单版本，调用
  `validate_scenario_catalog()`；
- `devices.add` 用 `binding_for()` 验证已注册实例；
- 测试：合法文件、未知字段、版本不匹配、订单不存在、删除关键设备、添加未登记
  `agv_2`、已登记但无绑定/工件 alias 的设备、`add`/`remove` 冲突。

### WP2 `scenario validate` CLI

- `cli.py` 新增 `scenario validate`；
- 默认人类可读摘要，`--json` 输出稳定报告；
- 测试：退出码、错误码、报告字段、无 CoppeliaSim 依赖。

### WP3 `scenario run` 最小闭环

- `devices.add/remove` 先生成唯一 `ScenarioCatalogProjection`，再透传投影目录到
  `OrderService`/order runner/`RunCoordinator`；
- 只支持已有订单版本，不自动创建订单/variant；
- 测试：用 profile 基线排除 `cart_2` 的 fixture，验证 `add` 将其加入活动目录；
  再验证 single 不分配它、dual 按现有策略分配，并用 fake runner 检查投影目录贯穿；
- 测试：`cart_2` 删除后 single 场景通过预检并能进入现有 runner（fake/纯逻辑）；
- 测试：关键设备删除、`dual` 删除 `cart_2`、新设备 ID 均在启动前拒绝；
- 不新增 `ScenarioRunner`、第二个 `sim.step()` 或新 worker。

### WP4 验收与报告

- 纯逻辑矩阵：默认场景、基线外的 `devices.add: ["cart_2"]`、
  `devices.remove: ["cart_2"]`、关键设备删除拒绝、未登记/未绑定设备拒绝；
- 有 CoppeliaSim 4.10 + ZMQ 时，补默认场景和 `cart_2` 删除场景各一次 focused
  实机验收；没有环境时只报告纯逻辑结果；
- 更新工程参考、CLI 参考、场景文件目录说明和本规划状态。

## 明确不在本规划

- `extra_bindings`/新设备 ID 的物理绑定、对象 alias、controller、adapter；
- 运行记录设备表、Alembic 迁移、Q5 设备利用率查询；
- HTTP API 场景接口（先复用 `OrderService` 的 CLI 路径）；
- 独立 `scenarios` Python 包、通用 `ScenarioRunner`、第二套 worker/coordinator；
- 新设备类型、调度策略、主循环重写、场景工件改写；
- 历史兼容别名清理和受保护工件重写。

## 验收标准

- `scenario validate` 对合法默认文件退出 0；未知字段/版本/订单/设备删除冲突
  退出 1，错误码稳定；
- 以显式排除 `cart_2` 的 profile fixture 验证 `devices.add` 会把它加入投影；若
  `cart_2` 已在基线中，add 是幂等空操作；`devices.add: ["agv_2"]` 启动前报
  `SCENARIO_DEVICE_NOT_REGISTERED`；已登记但无绑定或工件 alias 则报
  `SCENARIO_DEVICE_UNBOUND`；
- `devices.remove: ["cart_2"]` 在 single 场景通过，`dual` 或删除关键设备在启动前
  失败并给出 `缺少可用候选设备`；
- `scenario run` 复用现有 `OrderService`/runner，`RunCoordinator.step()` 仍是
  唯一 step owner；
- `RunSnapshot.devices`、工序选定设备、资源/物料/谱系/事件顺序有验收断言；
- 旧场景、旧工件和 `config_digest`/`layout_digest` 无非预期变化；
- 不新增数据库 schema、第二 runner 或隐藏的兼容分支。

## 回滚点

1. 删除 `application/scenario.py`、`scenario` CLI 子命令和 fixture；
2. 移除 `removed_device_ids` 参数及 `RunCoordinator`/`OrderService` 透传；
3. 恢复 `SCENARIO_SPEC_VERSION` 和 CLI 文档；
4. 不涉及场景工件、数据库迁移或运行记录 schema。

## 结论

本规划用一个 JSON 场景文件、两个 CLI 子命令和一条现有 runner 完成扩展场景的
最小闭环。能闭环的只做“组合已注册实例 + 显式删除 + 启动前校验”；需要新物理
对象、控制器或数据库事实的能力继续由 `H-simulation`/`H-persistence` 另行立项，
不把“不可运行”包装成已实现。
