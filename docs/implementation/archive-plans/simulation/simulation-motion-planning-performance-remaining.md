---
title: 运动规划效率剩余工作 — 全阶段路径缓存、P2/P3 与未覆盖运动段
type: plan
status: partially-implemented
created: 2026-11-24
updated: 2026-11-28
scope: v1 运动规划 / 路径回放扩展 / 部分已具备、待扩展
related:
  - ../../reports/simulation/v1-motion-planning-performance.md
  - ../../reports/simulation/v1-all-arm-path-reuse.md
  - ../../archive-plans/simulation/simulation-motion-planning-performance.md
  - ../../archive-plans/simulation/v1-all-arm-path-reuse-extension.md
---

# 运动规划效率剩余工作 — 全阶段路径缓存、P2/P3 与未覆盖运动段

本方案只保留运动规划效率主题的**未实施或未完成**项。P0 计时字段、P1 固定路径
回放、五臂 `PLACING` 扩展和订单运行路径复用接入已实施；已有证据见
[P0/P1 报告](../../reports/simulation/v1-motion-planning-performance.md)、
[五臂扩展报告](../../reports/simulation/v1-all-arm-path-reuse.md)和
[订单运行路径复用报告](../../reports/order-orchestration/v1-order-run-path-reuse.md)。
完整原始方案已归档到
[运动规划完整方案](../../archive-plans/simulation/simulation-motion-planning-performance.md)。

本规划的实现边界属于 `H-simulation`：路径类型、缓存、planner 接入、运动复核和
执行适配分别落在 `simulation/motion/`、`simulation/unit_controller*.py` 与
`simulation/execution/`。`H-application`（`application/run.py`、
`order_runner.py`、`orders.py`、`scenario.py`、`catalog_projection.py`）只负责解析、
传递运行配置与设备目录投影；缓存核心不得反向依赖订单/场景编排。缓存目录是
`docs/path_library/` 运行数据，不是模块代码。

## 1. 全阶段路径缓存扩展（部分已具备，待扩展）

**现状：**路径复用目前只接入 `PLACING`。机械臂其余最终执行阶段仍直接调用
在线规划器；`CACHE_THEN_PLAN` 未命中时也不会自动写回。CLI、订单运行和 API
默认关闭路径复用。缓存库已采用按场景组织的 JSON 路径记录，默认根目录为
`docs/path_library/`；`PLACING` 的规划墙钟在命中时下降，但 full_flow 总墙钟
未下降。

### 现状核对（2026-11-28）

本节的扩展步骤不是全部从零开始。以下已有实现只作为基础，不重复列为剩余工作：

| 扩展项 | 已有实现 | 仍缺 |
|---|---|---|
| 路径记录与精确键 | `PathKey` 已含 scene/phase/unit/robot/tool/payload/start_digest/targets_digest/motion_version；`PathRecord` 已存 waypoints/segments/start_q/end_q/format_version，按场景目录 + 原子替换写入 | 路径变体身份、完整目标序列、多目标/多段记录 |
| 缓存核心边界 | `PathReusePolicy` 已包装 planner，`PathLibrary` 只保存可序列化路径；回放仍进入原执行器检查 | 扩展到其他阶段；命中后的阶段复核测试 |
| 统计 | 已有 lookup/replay/fallback/planner_calls/export_saved、按臂统计和 `last_miss_reason` | miss 自动写回计数、阶段/变体/记录 ID 日志、文档 |
| 默认值 | 前端启动对话框已默认 `CACHE_THEN_PLAN` | CLI、订单运行、API 服务和场景文件默认仍为 `off` |
| 回放安全 | 回放路径仍交给原 `JointStreamExecutor`，执行期联锁未取消 | 保持现状并在扩展阶段补对照测试 |

因此下列步骤中，1/5/7/8 是**部分已有、只需扩展**；2/3/4/6 才是主要未实施工作。
重构后的 `scenario run` 已复用 `OrderService.run_sync()`、订单 runner 和现有
`RunCoordinator`。`Stage4Coordinator` 目前只是 `RunCoordinator` 的临时兼容别名，
订单 runner 与单次场景 runner 实际都直接使用 `RunCoordinator`；`ScenarioRunContext`
只写入运行摘要追溯，不参与路径键。
`ScenarioCatalogProjection` 只投影本次订单使用的逻辑设备目录，`devices.add/remove`
不会创建或删除 CoppeliaSim 对象。场景文件当前把 `path_reuse` 缺省为 `off`，并由
`scenario run` 传给同一订单命令；CLI/API/订单服务现有默认也仍为 `off`。

现有运行级接口链为：CLI/API/场景文件传递路径复用模式及运行配置；普通 CLI 单场景
命令经 `run_loaded_scene_v1()` 调用 `build_path_reuse_policy()` 构造
`PathReusePolicy`，再由 `run_scenario_v1()` 传给 `RunCoordinator`。CLI
`scenario run` 与 API/订单模式则经 `OrderService`、订单 runner，由
`order_runner.build_order_path_reuse()` 调用同一构造函数，再传给
`RunCoordinator(..., path_reuse=...)`。coordinator 将策略分发给各 `ArmExecutor`。
`ArmExecutor` 创建的实际控制器是 `FlowUnitController`，它直接继承
`StationUnitController`，并通过该基类继承 `MotionUnitController`；目前只有
`PLACING` 分支在 `MotionUnitController._build_plan()` 调用 `PathReusePolicy.plan()`。
因此运行配置与策略对象的构造发生在应用 runner，不在 CLI/API；coordinator 负责分发
策略，逐动作缓存入口位于运动控制器。全阶段覆盖和复核后的回退写回仍属待实施工作。

### 目标与行为

让所有**最终执行**的机械臂运动阶段共用路径缓存策略：动作首次出现时精确查找；
未命中则使用现有规划器在线规划，现有阶段复核成功后把结果写入路径库；之后
同一缓存键再次出现时回放已保存路径，并继续执行现有的阶段复核与执行期检查。
覆盖阶段为 `APPROACHING`、`LIFTING`、`TRANSFERRING`、`PLACING`、
`RETREATING`，包括订单中的每个实际执行动作。影子规划、下游 lookahead 和仅用于
候选评估但未被最终执行的路径不写入缓存。

继续支持显式 `off`、`PLAN_ONLY`、`CACHE_ONLY`、`CACHE_THEN_PLAN`。其中：

- `off` 完全绕过路径库。
- `PLAN_ONLY` 在线规划并导出成功路径，供预热或离线采集使用。
- `CACHE_ONLY` 只尝试回放，未命中时按现有语义失败，不在线规划。
- `CACHE_THEN_PLAN` 先查缓存，未命中时在线规划；规划与阶段复核成功后自动写回。

CLI 单次运行、CLI 订单运行、API/订单服务及场景文件未配置模式时默认采用
`CACHE_THEN_PLAN`；调用方仍可显式选择其他模式，尤其可用 `off` 关闭缓存。
优先级按入口确定：API 请求值高于 API 服务默认值；场景文件中的显式值高于该
入口默认值；CLI 显式参数高于 CLI 默认值。场景文件省略 `path_reuse` 时应解析为
`CACHE_THEN_PLAN`，显式写 `"off"` 时仍关闭缓存。为区分省略值和显式值，若场景
解析模型需要保留“未指定”状态，应使用可选值并在运行命令组装处应用默认值；不要
把默认策略写进订单定义、订单版本或 DAG digest。场景 JSON 默认语义变化时同步提升
`SCENARIO_SPEC_VERSION`。

### 组件边界与场景扩展

路径缓存应作为相对独立的运动基础设施，供工艺流程调用，而不是把工艺状态机、
工位拓扑或某个场景的动作顺序写进缓存实现。当前 `PathReusePolicy` 已在规划调用
外层包装 planner，`PathLibrary` 也只保存可序列化路径数据；后续扩展应保持这个
方向，并进一步把“业务阶段到运动请求”的适配留在流程/控制器侧。

重构后的接线和职责按以下边界划分：

- **缓存核心**负责规范化请求键、精确查询、路径记录的序列化/存储、命中或未命中
  结果、规划回退和基础统计；不导入订单、工艺路线、工位流程或 CoppeliaSim 运行时
  对象。
- **流程/设备适配层**把一次具体运动转换为缓存请求，提供运动阶段/变体、机器人、
  工具、载荷、起点、目标和运动配置身份，并决定阶段复核与执行时机。业务流程可以
  定义如 `APPROACHING`、`TRANSFERRING` 等语义阶段，但这些标识通过请求传入，不能
  让缓存核心依赖某个固定阶段枚举或工厂订单模型。
- **应用运行入口**由 `ScenarioSpec`/CLI/API/`OrderService` 解析并确定生效模式，
  将模式、缓存根目录和工件身份沿现有 runner 传到 `PathReusePolicy`。场景解析、
  订单 DAG、`ScenarioCatalogProjection`、`ScenarioRunContext` 和报告格式不进入
  缓存核心；设备绑定仍由 `device_binding.py`/仿真适配层提供稳定设备身份。
- **执行与安全检查**继续由当前运行时的规划器、碰撞/运动约束复核和执行器负责。
  缓存只提供候选关节路径，不缓存设备句柄、旧运行时对象或安全检查结论；场景或
  设备适配器在回放后仍按当前运行状态复核路径。

缓存键以运动有效性为准，而不是以业务场景名称为准。现有 `PathKey.scene` 使用
场景工件 ID，另含阶段、稳定工位/设备 ID、机器人、工具、载荷、起始构型、目标与
运动配置摘要；扩展时补入能够改变碰撞/可达性的规范化运动环境身份（若已有工件 ID
和运动配置摘要已完整表达该差异则复用它们，不重复加入等价字段）。不把
`scenario_id`、订单 ID/version、DAG digest 或整份活动设备列表直接加入键：逻辑
`devices.add/remove` 当前只改目录与调度候选，通常不改变实际几何；执行单元由
`unit` 身份区分。若后续某种设备投影会改变当前机器人的碰撞环境或运动约束，则由
运行入口/设备适配层计算并传递该运动环境摘要，只有受影响的运动请求因此分键。
这样不同 scenario ID 但运动条件相同仍可复用，场景工件、机器人、工具、载荷或
碰撞几何实际变化则不会误命中。后续更换工艺流程可复用缓存核心并新增流程适配；
增加机器人或执行后端时实现其到通用运动请求/路径格式的适配。跨工件几何迁移、
路径变换或近似匹配不属于本方案。

### 实施步骤

1. **（部分已具备）扩展路径记录与精确键。** 现有记录已保存阶段、规划起点、
   关节 waypoint、分段边界和记录版本；仍缺路径变体身份、完整目标序列和多
   目标/多段记录。保留现有 `PathKey.scene` 工件身份及阶段、稳定 unit、机器人、
   工具、载荷、起始关节摘要、目标摘要和运动配置版本；根据真实规划依赖补运动
   环境摘要，环境身份由应用/仿真适配层生成，不把 `ScenarioSpec` 传给缓存。场景
   逻辑设备增删只在改变该运动环境或选中设备身份时影响键。键字段发生语义变化时
   提升路径记录/键版本，避免旧记录被误用。路径 ID 由规范化路径键摘要生成，只做
   精确匹配，不以最近邻或相似目标代替命中。
2. **统一接入并保持组件边界。** 将 `PathReusePolicy` 接入控制器各实际执行阶段的
   规划入口；由控制器/流程适配层构造通用运动请求，缓存核心只接收规范化阶段、
   设备身份、起点、目标、运动配置、可选运动环境摘要和 planner 回调，不读取订单
   对象或 `ScenarioSpec`。应用层由现有 `scenario run → OrderService → order runner`
   传递生效配置，设备投影只影响订单编译/调度；运动请求仍由实际设备绑定和控制器
   构造。保持现有 planner 调用和阶段级复核作为未命中后的路径。接入时区分实际
   执行规划与影子 lookahead：只有会交给机械臂执行的成功结果可写库。避免只在
   `PLACING` 保留专用接入逻辑而遗漏其他控制器分支。
3. **逐阶段定义稳定标识。** 为 `APPROACHING`、`LIFTING`、`PLACING`、
   `RETREATING` 使用稳定阶段标识；为 `TRANSFERRING` 的直线、绕行等规划候选增加
   稳定的路径变体标识，使不同策略不会共用同一记录。阶段和变体进入键及摘要，
   同一动作在同一规划条件下才会命中。
4. **支持多目标与多段回放。** 扩展目前要求单目标的回放就绪条件，使接近和转运等
   由多个目标/段构成的计划能按原分段顺序保存与恢复。回放时验证记录目标序列与
   当前请求一致，并保持 waypoint 与段边界的对应关系；不可完整表示或不匹配时按
   所选模式处理未命中，不拼接近似路径。
5. **（已有保障，补对照）缓存命中后的阶段复核。** 回放路径仍进入原有的阶段
   约束检查。转运候选命中后继续复核水平高度、姿态和碰撞；抬升、放置和撤退沿用各自已有的终点、
   关节/碰撞及执行检查。只有被当前阶段接受的在线规划结果才写入；复核失败的
   候选不落库，也不改变现有 fallback 的选择顺序。
6. **实现复核通过后的未命中写回。** 当前 `PathReusePolicy.plan()` 在 planner 返回后
   立即执行导出，而此时控制器尚未完成阶段复核；因此不能直接把当前导出时机用于
   `CACHE_THEN_PLAN` 自动写回。调整策略接口，使在线规划成功时生成与规划结果关联的
   待提交记录，但先不调用 `PathLibrary.put()`；控制器完成该动作现有的阶段接受/复核
   后，显式调用类似 `PathReusePolicy.commit(plan)` 的提交接口写入最终选中的路径。
   复核失败、候选未被选中或规划失败时不提交。转运的直线/绕行候选只提交最终接受的
   变体。`PLAN_ONLY` 保持在线规划并导出成功路径的预热语义；若其结果也必须经过阶段
   复核，则同样延迟到接受后导出。`CACHE_ONLY` 不触发 planner 或写入。保留现有
   临时文件加原子替换的写入方式；回放命中不重复生成记录。
7. **（前端已默认，打通 CLI/订单/API/scenario）默认启用并贯通配置。** 将 CLI
   单次运行、CLI 订单运行、订单应用服务、API 服务和 `ScenarioSpec` 的默认值统一为
   `CACHE_THEN_PLAN`。更新场景解析默认语义及 `SCENARIO_SPEC_VERSION`、CLI 参数帮助、
   API 请求/服务默认和运行配置摘要，保留显式 `off` 与其他模式的覆盖能力。按入口
   实现并记录覆盖优先级：API body > API 服务默认；CLI 参数 > CLI 默认；场景文件
   显式值 > 场景运行默认。确认场景文件生效模式经过 `OrderRunCommand`、订单 runner、
   `RunCoordinator`、`ArmExecutor` 到 `MotionUnitController`，并作用于该订单每个实际
   执行机械臂动作，而不是只改 CLI 参数或摘要字段。
8. **（部分已有，补写回/阶段/文档）补齐可观测性与使用说明。** 运行摘要按
   阶段报告 lookup、hit/replay、miss、online planner、写入及复核失败计数，并显示缓存根目录和当前模式；日志可以定位
   命中的阶段/变体与记录 ID。更新项目使用指南，说明默认目录、JSON 记录组织方式、
   首次运行生成缓存、后续运行回放，以及如何用 `--path-reuse off` 禁用。

### 存储约定

默认缓存根目录为 `docs/path_library/`，允许通过现有路径库目录配置覆盖。以场景
工件、阶段和路径 ID 组织 JSON 文件，例如：

```text
docs/path_library/
  <scene-artifact-slug>/
    <phase-slug>/
      <path-id>.json
```

每条 JSON 记录保存规范化键（含工件身份与确有需要的运动环境摘要）、阶段/变体、
目标与分段信息、关节 waypoint、状态和记录版本等可序列化数据；不保存
`scenario_id`、订单/DAG 对象、设备投影对象、CoppeliaSim 句柄、运行时 context 或
会话对象。写入继续采用临时文件和原子替换。该目录独立于 `.ttt` 场景工件及其
manifest；同一运动工件下不同 scenario ID 可以共享满足相同精确键的记录。

### 聚焦验证与验收

验证围绕主流程，复用现有路径库和规划策略测试，不扩展成覆盖任意损坏输入、所有
字段组合或极端状态的防御性测试集。新增/调整以下少量检查：

1. 用一个代表性机械臂执行阶段验证 `CACHE_THEN_PLAN` 首次 miss 后在线规划、复核
   并写入，第二次相同规范化运动请求命中回放；改变影响运动有效性的环境身份后
   不命中。无需为每个字段排列组合重复测试。
2. 覆盖多目标/多段记录按原边界回放，以及最终选中的转运路径仍经现有复核后才写入。
3. 验证 CLI/订单/API/scenario 的默认值与明确优先级，场景文件省略时使用
   `CACHE_THEN_PLAN`、显式 `off` 仍可关闭；用一个定向测试确认 `scenario run` 沿
   `OrderService → order runner → RunCoordinator → ArmExecutor → MotionUnitController`
   传递生效策略。`Stage4Coordinator` 仅作为兼容别名，不作为新接入点。

完成后只跑受影响的路径库/策略、运行配置和 scenario 传递离线测试，再用同一固定
场景和动作做一次 focused 仿真验收：首次运行
观察在线规划与写入，第二次运行观察缓存命中与回放；比较目标容差、现有安全复核、
命令数和执行步数。报告缓存命中与规划耗时结果，不将单段命中外推为 full_flow
总耗时必然下降。

## 2. 未覆盖运动段计时基线

缓存扩展实施前后，使用同一固定场景和动作采集抓取、抬升、转运段的
`search_wall_s`、`verify_wall_s`、IK、命令数和执行步数。现有 `PLACING` 规划墙钟
命中结果只作为该段证据，不推断其他阶段的命中率或 full_flow 总墙钟收益。

## 3. P2：按计时证据选择热点

**现状：**未开始；现有证据不足以证明全流程规划是主要瓶颈。

只有 P0/P1 数据显示在线规划仍是主要耗时时，才选择一个具体热点：

1. `search_wall_s` 占主导：检查固定动作失败前尝试了哪些策略，再评估
   优先尝试已知成功策略；不删掉失败兜底。
2. `verify_wall_s` 占主导：先确认是否对同一路径重复执行了多次最终复核；
   不通过减小碰撞采样密度解决。
3. IK 占主导：只针对固定目标测量候选 seed 是否反复求出相同解，再评估
   有限范围的 IK 结果缓存；动态目标不共用缓存。
4. 执行步数或仿真等待占主导：评估控制周期和测试等待，不用贝塞尔曲线
   掩盖问题。

每轮只改一个因素，用相同场景、起点、目标、故障设置重复对照，报告规划
成功率、路径终点误差、最小净距、规划墙钟、命令数和仿真执行时间。收益
不稳定或安全/终点指标退化时不合入。

## 4. P3：贝塞尔后处理（可选，未触发）

仅在 P0 显示需要改善自由空间轨迹平滑度时，针对一个静态、无接触、无载荷
的自由空间运动段做独立实验：

1. 从已通过在线规划的固定段导出 waypoint，保留段首、段尾和所有语义
   边界；不跨 `pick`/`lift`/`transfer`/`place`/`retreat` 拟合曲线。
2. 用三次贝塞尔拟合关节 waypoint 的中间形状，首版不自动调控制点、不加
   多阶配置。
3. 按不大于现有关节采样间隔取样，逐段交给
   `ConfigurationChecker.check_segment()`；检查机械臂、载荷/吸盘、腕部
   分支和净空，不只检查端点。
4. 检查 TCP 偏差、终点精度、关节限位、速度/加速度/jerk；任何失败放弃
   曲线，使用原始路径。
5. 只比较同一基准路径的原始/贝塞尔版本：路径长度/关节总变差、最大
   速度/加速度/jerk、执行时间、命令数和最小净距。
6. 一个离线单元测试覆盖端点保持和碰撞拒绝，再用一个固定场景实机动作
   确认；仅视觉更圆滑但指标无改善时不启用默认开关。

**结论门槛：**贝塞尔是可选后处理，不是“更快规划”的承诺；第一版保持
`TRAJECTORY_SMOOTHING_ENABLED=False`，只有单段实验全部通过后才讨论配置化。

## 5. 边界

- 不通过放宽安全容差、碰撞采样或执行联锁换命中率/速度。
- 不做跨工件路径迁移、托盘相对变换、路径平移或局部修复；这些需要单独的
  验证方案。
- 不把 `PLACING` 的 focused 结果、mock 前端请求或编译器测试写成物理
  可行性结论。
- 每轮独立提交、独立报告；没有计时证据时不调整采样/缓存/时间预算。
