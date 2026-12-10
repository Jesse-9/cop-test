---
title: 柔性工业车间 v1 使用指南
type: tutorial
tags:
  - coppeliasim
  - 类别/基础知识
  - 难度/初级
created: 2026-10-26
updated: 2026-12-10
status: published
sim_version: "4.10+"
---

# 柔性工业车间 v1 使用指南

本指南说明 CoppeliaSim、ZMQ 连接、v1 场景包操作和 `full_flow` 运行。完整命令、
参数、默认值和可选项见 [CLI 参数手册](CLI_REFERENCE.md)。命令以
Windows PowerShell、仓库根目录为例。v1 不支持历史阶段入口；历史实现、报告
与证据已清理，结论见 [V1 实施报告](../../implementation/reports/product/v1-product-implementation.md)。

## 启动仿真软件

1. 安装并启动 CoppeliaSim 4.10 或更新版本。项目所需内置模型包括 UR5、
   suction pad、generic conveyor 和 pioneer p3dx。
2. 在仓库根目录准备 Python 环境：

        uv sync

   `uv sync` 把项目及 CLI 安装到仓库内 `.venv`
   （`.venv/Scripts/flexible-factory.exe`），后者不会加入系统 PATH；直接输入
   `flexible-factory` 会报 `command not found`。下文命令需在仓库根目录通过
   以下任一方式执行：

        uv run flexible-factory --help              # 推荐：无需激活
        source .venv/Scripts/activate               # Git Bash，之后可直接执行
        .venv\Scripts\Activate.ps1                  # PowerShell

   示例为简洁省略 `uv run` 前缀；未激活 `.venv` 时按需补上（PowerShell
   执行策略受限时也用 `uv run` 方式）。

3. 在 CoppeliaSim 中启动 ZeroMQ Remote API server add-on，确认监听
   `localhost:23000`。菜单通常为 **Add-ons → ZMQ remote API server**。
4. 保持 CoppeliaSim 运行，从仓库根目录执行 v1 命令。远程仿真时使用
   `--host` 和 `--port`。

查看命令：

    flexible-factory --help
    flexible-factory run --help

## v1 场景包与当前基线

v1 场景包位于独立命名空间：

    docs/scene_artifacts/v1/
      current.json
      L5_UFLOW/v001_<timestamp>/
        scene.ttt
        manifest.json
        validation.json
        lifecycle.jsonl

当前 v1 场景包为 `v1/L5_UFLOW/v001_20261103_004317`，由已验收 stage4
`stage4/L5_UFLOW/v004_20261029_133249` 行为等价迁移。仅保留该 stage4 场景包
及其 stage3 上游 `L2_MIRROR/v008_20261029_112305` 作为只读迁移来源，禁止
覆盖；其他历史场景包已清理。v1 场景包受摘要、生命周期和只读保护；不得手工修改
manifest 或用 GUI 覆盖 `scene.ttt`。

## 日常运行

    flexible-factory load
    flexible-factory validate      # 可选诊断
    flexible-factory run --scenario full_flow --time 700

- `load` 只加载 `v1/current.json` 指向的场景包，不构建、不清场，加载后可直接运行。
- `run` 在取得运行锁后执行完整只读校验；校验失败拒绝启动并释放锁。
- `validate` 是可选诊断，不是 `run` 的前置条件。
- 运行期间禁止 build/load/save/validate 或启动第二个控制任务。
- 报告写入 `docs/implementation/runs/v1_run_<scenario>_<stamp>.json`。
- 运行记录默认写入 `var/catalog/catalog.db`；`--run-records off` 可关闭，
  写库失败不会中止运行。

`--scenario` 的 `full_flow` 是唯一用户运行模式；`no_pair`、`agv_priority`、
`agv_blocked`、`conveyor_fault`、`staggered_batch` 仅用于内部回归和诊断。

本次运行的原料数量可用命名批次配比调整：

    flexible-factory run --scenario full_flow --batch-profile direct_heavy

- `default`（缺省）严格使用 `SCENARIO_BATCH[scenario]`，保持现有运行。
- `direct_heavy`：`RAW_A=2, RAW_B=0, RAW_D=2`，壳体直达路线占比提高。
- `detour_heavy`：`RAW_A=0, RAW_B=1, RAW_D=1`，壳体 100% 走 AGV 绕行。
  同时投入 2 个 `RAW_B` 可能使后续壳体等待 AGV 空载移位达到 300 s 背压
  上限；该边界记录在实施报告中。
- 批次只改变本次运行的 `RAW_A/RAW_B/RAW_D` 数量，不改变工艺路线、设备
  候选、场景包或 `config_digest`；非 `default` profile 只用于
  `full_flow`。运行快照和报告记录实际生效的批次及
  `BATCH_INPUT_VERSION`。
- 批次配比只展示路线混批能力，不表示同一 UID 可在运行中动态选路。
  默认与两个 profile 的实机验收结果见
  [实施报告](../../implementation/reports/production-flow/v1-mixed-production-flexibility-demo.md)。

其他查询/控制命令：

    flexible-factory status
    flexible-factory status --offline
    flexible-factory list
    flexible-factory stop

## 混线装配 MVP（assembly_mvp profile，实验）

在 `L5_UFLOW` 底图西侧追加两个**独立、无机械臂**的装配岛，分别处理
`COMPRESSOR + BASEPLATE → COMPRESSOR_ASSY` 和
`FRONT_FLANGE + REAR_FLANGE → FLANGE_ASSY`。每个岛自带两个来料槽、
齐套/逻辑装配位和成品位；订单切换决定运行哪座岛。逻辑装配只做物料账本
原子消费和成品登记，不是真实轴孔/螺纹装配。

实验工件与受保护 v1 基线分离：

    docs/scene_artifacts/experiments/assembly-mvp/v1/current.json

当前指针指向 `v1/L5_UFLOW/v002_20261121_152334`（2026-11-21 按当前
`v1_process_20261117a` config 重建）；历史 `v001_20261114_120734` 保留，
但其旧 config digest 会被当前 `order start` 的启动前只读校验拒绝。
该实验工件不包含 `Cart2`，MVP 订单使用 `single`。

构建（需要 CoppeliaSim + ZMQ；先确认当前 GUI 没有未保存改动）：

    flexible-factory build --parent docs/scene_artifacts/stage3/L2_MIRROR/v008_20261029_112305 --profile assembly_mvp --artifact-root docs/scene_artifacts/experiments/assembly-mvp --save

`full_flow` 是默认 profile；`assembly_mvp` 只增加实验场景对象，不改变
`config_digest`、`layout_digest` 或 v1 场景包。

订单 fixture 与完整复现说明见
[assembly_mvp 参考](../../implementation/reference/production-flow/assembly-mvp/README.md)：

    flexible-factory order validate --file docs/implementation/reference/production-flow/assembly-mvp/order_compressor.json --db var/catalog/catalog.db
    flexible-factory order create --file docs/implementation/reference/production-flow/assembly-mvp/order_compressor.json --source fixture --db var/catalog/catalog.db
    flexible-factory order start --order-id mvp-compressor-001 --version 1 --artifact-id current --artifact-root docs/scene_artifacts/experiments/assembly-mvp --time 300 --run-records on

混线演示按“压缩机 → 法兰 → 压缩机”固定序列分别运行三个订单/版本；每次
`order start` 都重新加载实验工件，不复用上一笔的输入/成品。首版不验证
多订单并发、工位互斥、真实抓取或装配质量。

## 订单 DAG（阶段 1–9）

自建订单把工序模板组合成声明式 DAG，经同一 validator/compiler 编译后在
`L5_UFLOW` 中执行。阶段 1–5 已实现契约、编译、局部失败隔离、版本化持久化、
本地 HTTP 服务、后端自主规划器和前端工作台；阶段 6 已在受保护 v1 场景包上
完成手工 UI 订单、planner UI 订单、物理动作前 NODE 拒绝和真实安全锁存
GLOBAL 停止验收，见
[阶段 6 实施报告](../../implementation/reports/order-orchestration/v1-order-dag-phase-06-simulation-acceptance.md)。
阶段 7 已把 `single/dual` 车队作为**运行选项**接入订单 API/worker/coordinator
和启动 UI：`dual` 下 `agv_1` 负责壳体 B→A 物流、`cart_2` 负责支架 D→E 物流；
该选项不写入不可变订单版本或 DAG digest。`v005` 上 single 回归、dual 手工订单、
dual planner 订单和真实 UI 双车启动已在 CoppeliaSim 限定验收中通过；路线并行、
planner UI 启动仍未验证，见
[阶段 7 实施报告](../../implementation/reports/order-orchestration/v1-order-dag-phase-07-dual-fleet.md)。
阶段 9 让订单工作台按**实际工件 manifest** 发现场景 profile 能力：
`/api/templates?artifact_id=...` 返回 `scene_profile`、目标/入口物料、模板和
区域；`full_flow` 工件只提供 v1 五岛模板，`assembly_mvp` 工件同时提供 v1
底图和两个直接来料装配模板。planner 支持 `scene_profile` 与已登记的
`mvp_pair_assembly` 直接来料 join；保存的订单在启动时按工件 profile 再次
校验，跨 profile 订单返回 422 且不产生 run。2026-11-21 已在 CoppeliaSim
4.10 上完成 full_flow 直达/绕行和 MVP 压缩机/法兰四个 UI run，父子 UID
均 `[1,2]`；本次 full_flow 因 single E 臂 AGV 托盘对位问题使用 dual，
MVP 实验工件已按当前 config 重建为 `v002_20261121_152334`。见
[阶段 9 实施报告](../../implementation/reports/order-orchestration/v1-order-dag-phase-09-scene-profile-order-catalog.md)。
本轮只准入 `NODE_PRECHECK_REJECTED`；真实 Arm/AGV 运动错误、连接断开等
未验证类型仍是 GLOBAL，不能把纯逻辑或本报告范围外结果当作实机能力。

订单 JSON 只允许 `order_id/version/scene_id/target/inputs/nodes/edges/source`
字段；节点只引用已登记 `template_id`，边只引用端口 identity，不接受 Python/
Lua 代码、CoppeliaSim 句柄或未登记执行器。示例见
`tests/order_fixtures.py` 的 `full_flow_order()` 和
`docs/implementation/reference/production-flow/assembly-mvp/` 的两份 MVP
订单 fixture。`scene_id` 只标识仿真布局（`L5_UFLOW`），不等于工件 profile；
profile 由启动工件的 manifest 决定。

CLI（不需要 CoppeliaSim 的校验/预览/版本命令）：

    flexible-factory order validate --file order.json --db var/catalog/catalog.db
    flexible-factory order create  --file order.json --db var/catalog/catalog.db
    flexible-factory order preview --order-id <id> --version 1 --db var/catalog/catalog.db
    flexible-factory order show    --order-id <id> --version 1 --db var/catalog/catalog.db
    flexible-factory order list    --db var/catalog/catalog.db

运行（需要 CoppeliaSim + ZMQ 23000；`start` 在当前进程同步执行）：

    flexible-factory order start --order-id <id> --version 1 \
        --artifact-id current --time 700 --run-records on \
        --transport-fleet single
    flexible-factory order status --run-id <run_id> --db var/catalog/catalog.db
    flexible-factory order nodes  --run-id <run_id> --db var/catalog/catalog.db
    flexible-factory order events --run-id <run_id> --db var/catalog/catalog.db
    flexible-factory order stop   --run-id <run_id> --db var/catalog/catalog.db

    # 双车运行: 工件必须包含 Cart2 / Cart2_Tray (当前 v005)
    flexible-factory order start --order-id <id> --version 1 \
        --artifact-id v1/L5_UFLOW/v005_20261117_110924 \
        --transport-fleet dual

    # 路径复用默认已启用 (CACHE_THEN_PLAN, 五臂五个执行阶段)
    flexible-factory order start --order-id <id> --version 1 \
        --artifact-id v1/L5_UFLOW/v005_20261117_110924
    # 如需关闭: --path-reuse off

HTTP 服务（worker 独占 CoppeliaSim stepping；默认只绑定 127.0.0.1）：

    flexible-factory api serve --host 127.0.0.1 --port 8080 \
        --sim-host localhost --sim-port 23000 \
        --artifact-id current --run-records on \
        --path-library-root docs/path_library

    GET  /api/health
    GET  /api/templates?artifact_id={ref}
    GET  /api/order-variants?artifact_id={ref}&scope={scope}&target={item}
    POST /api/order-variants/{variant_id}/orders
    GET  /api/fleet?artifact_id={ref}
    GET/POST /api/orders
    GET  /api/orders/{order_id}
    GET/POST /api/orders/{order_id}/versions
    GET  /api/orders/{order_id}/versions/{version}
    POST /api/planner/plan
    POST /api/planner/drafts
    POST /api/orders/preview?artifact_id={ref}
    POST /api/orders/{order_id}/versions/{version}/preview
    POST /api/orders/{order_id}/versions/{version}/start
    GET  /api/orders/{order_id}/runs
    GET  /api/runs/{run_id}
    GET  /api/runs/{run_id}/nodes
    GET  /api/runs/{run_id}/events
    POST /api/runs/{run_id}/stop

- 创建/保存版本只做 JSON 字段校验；DAG 结构在预览和启动时由后端 validator/
  compiler 拒绝并返回定位诊断。`start` 绑定不可变版本、静态定义版本和具体
  场景包；`current` 会在服务端解析为具体的 `artifact_id`。
- `/api/templates` 未带 `artifact_id` 时使用服务默认工件（`api serve
  --artifact-id`，CLI 通常为 `current`）。响应中的 `profile_source` 为
  `manifest`/`default`/`unbound`；`unbound` 只在服务未配置工件仓库时出现，
  表示目录未绑定任何工件，不是“所有工件都可运行”。未知工件引用返回 422。
- `/api/orders/preview` 可带 `artifact_id` 提前按目标工件 profile 校验；
  未带时使用服务默认工件。`start` 仍以实际启动工件的 manifest 为权威，
  跨 profile 的模板/目标/投料/区域返回 422 且不产生 run 记录。
- `start` 可选 `transport_fleet`（`single` 缺省 / `dual`）。该值是**运行配置**，
  不修改订单版本与 DAG digest；未知值在创建 run 前拒绝。`dual` 启动前检查
  工件 manifest 必须含 `Cart2`、`Cart2_Tray`，目录必须登记 `cart_2`，否则
  返回 422 且不产生 run 记录。
- `start` 可选 `path_reuse`（`off` / `PLAN_ONLY` / `CACHE_ONLY` /
  `CACHE_THEN_PLAN`）。优先级为请求 body > `api serve --path-reuse` >
  `CACHE_THEN_PLAN`；前端启动对话框默认 `CACHE_THEN_PLAN`。该值同样是运行
  配置，不写入订单版本或 DAG digest；未知值返回 422 且不产生 run 记录。
  路径库根目录只由 `api serve --path-library-root` 配置，客户端不能提交路径。
- 双车固定分工：`agv_1` 承运壳体 B→A 相关物流，`cart_2` 承运支架 D→E 相关
  物流。运行记录/状态/报告返回实际生效的 `transport_fleet`、
  `fleet_policy_version`、车辆分工和每个运输实例选中的车辆。路线资源仍按
  “全部 dock + 直道”全有或全无锁定，因此两条路线互斥；双车当前提供分工与
  能力可用，不声明并行提速，路线锁缩窄需单独冲突验收。
- 订单版本只能追加；数据库触发器禁止原地 UPDATE。运行开始后修改编排必须
  创建新版本。
- `api serve --host/--port` 只绑定本地 HTTP API；仿真 worker 通过
  `--sim-host/--sim-port` 连接 ZMQ（默认 `localhost:23000`），两者不要混用。
- 订单运行按 DAG 节点的臂设备候选并集构建运行时；未用到的工位不创建
  影子臂/碰撞集合，`full_flow` 仍构建五台。运行报告记录 `active_unit_ids`。
- 阶段 6 已验证：手工订单和 planner 订单各生成 1 个 `FINAL`，父 UID 对应
  本次两个输入；NODE 前置拒绝只阻断依赖后继；真实安全锁存使运行 `ABORTED`
  并保留锁存。证据和未覆盖边界见阶段 6 实施报告；真实连接断开、Arm/AGV
  运动类故障仍未获 NODE 准入。
- 首期只有 `NODE_PRECHECK_REJECTED` 在物理动作前且安全状态可核实时按 NODE
  隔离；真实 ArmExecutor/AgvExecutor 目前不产生该 code，纯逻辑测试不构成
  物理准入。安全锁存、仿真基础设施、共享资源和未知异常一律 GLOBAL。真实
  运动错误的 NODE 准入需 focused 证据，未验证类型保持 GLOBAL。
- 静态定义版本已升至 `v1_process_20261117a`。旧 release 需重新
  `catalog import/publish` 后才能作为 `--catalog-source db` 使用；订单表由
  `0005_orders` 迁移创建，`0007_order_run_fleet` 为运行记录增加车队模式与
  策略版本列（历史行回填 `single`）。
- API 首期没有认证/TLS，不得直接暴露到非本机网络。

### 自主规划（阶段 4）

planner 根据目标物料/数量和可用投料，确定性地选择已登记路线与合流，生成
普通订单草稿。它只读静态工艺与资源定义，不启动仿真、不申请资源；结果仍需预览/确认
后启动。

```json
{
  "target_item_type": "FINAL",
  "target_quantity": 1,
  "inputs": [
    {"item_type": "RAW_A", "quantity": 1},
    {"item_type": "RAW_D", "quantity": 1}
  ],
  "scene_profile": "full_flow",
  "order_id": "planner-draft",
  "order_version": 1
}
```

    # 只规划并输出 explain；无解也返回可读诊断
    flexible-factory order plan --file planner.json

    # 规划并保存为 source=planner 的普通不可变订单版本
    flexible-factory order plan --file planner.json --save --note "golden"

    # 在 assembly_mvp 工件上规划压缩机和法兰直接来料订单
    flexible-factory order plan --file mvp_compressor.json \
        --scene-profile assembly_mvp --save
    flexible-factory order plan --file mvp_flange.json \
        --scene-profile assembly_mvp --save

    # 使用双车假设规划；车队假设不满足的路线默认只降权
    flexible-factory order plan --file planner.json --transport-fleet dual
    # 严格模式：车队假设不满足的路线直接拒绝
    flexible-factory order plan --file planner.json --transport-fleet dual --strict-fleet
    # 可选：离散事件 ETA 对同优先级候选排序（非物理验收）
    flexible-factory order plan --file planner.json --fleet-eta-ranking

可选字段：`scene_id`、`scene_profile`、`allowed_template_ids`、
`allowed_device_ids`、`preferred_route_ids`、`allow_high_risk`、
`max_candidates`、`max_depth`、`max_nodes`、`policy_version`、
`transport_fleet`、`fleet_assumptions`、`strict_fleet`、
`fleet_eta_ranking`。首期 `allow_high_risk` 没有目录风险元数据，不改变
候选集合。

`scene_profile` 取 `full_flow`（缺省）或 `assembly_mvp`；它只过滤 planner
可见的静态模板。`assembly_mvp` 下 planner 可把
`mvp_compressor_assembly`/`mvp_flange_assembly` 的两个端口直接物化为
`OrderInput`（带 `node_id`/`port_id`，无虚构 route/前驱）。`full_flow`
下目标 `COMPRESSOR_ASSY`/`FLANGE_ASSY` 会返回
`PLANNER_TARGET_PROFILE_MISMATCH`；登记的 MVP join 模板会以
`PLANNER_TEMPLATE_PROFILE_EXCLUDED` warning 记录。项目不为任意直接输入
join 提供配方语言。

planner 的车队字段只作为**规划假设**：`transport_fleet` 取
`single`/`dual`，`fleet_assumptions.available_vehicle_ids` 是静态可用车辆
集合（不是实时状态）。结果 `explanation.fleet_context` 记录模式、固定分工、
路线车辆映射和假设；DAG 与 `OrderSpec` 不因假设改变。启动订单时仍独立
选择运行模式；若 planner 假设与实际运行模式不一致，运行报告输出
`fleet.planner_assumption_mismatch=true`，仍按实际模式派工。

HTTP：

    POST /api/planner/plan      只规划，返回 candidate/explain
    POST /api/planner/drafts    规划并保存草稿；无解返回 422

planner 只建模静态工艺图和投料数量；设备健康、节拍、实时资源、AGV 排队、
几何可达性、碰撞和运动可行性仍需运行期/阶段 6 验收。无解时
`first_blocking_category` 给出 policy/scene/profile/target/template/device/
join/input/search_limit/compile 中最先阻断的类别。

### 订单方案目录（阶段 10）

订单工作台内置 15 个只读 `OrderVariant`：7 个完整路线（两个 FINAL、两个
`SEMI_CE`、一个 `PART_DE`、两个 MVP）和 8 个工序前缀/运输变体（A、A+C、
B、B+BA、B+BA+A、绕行 A+C、D、D+DE）。每个方案标注
`production`/`intermediate`/`transit` 和
`real_run`/`planner_test`/`compiler_only`；前缀/运输变体只表示编译通过，
不是实机验收。

    GET  /api/order-variants?artifact_id=current
    POST /api/order-variants/final_direct_kit/orders \
         -d '{"order_id":"variant-direct-1","quantity":1}'

- 创建只保存普通 `source=manual` 订单版本，`note="variant:<id>"`，不自动
  启动仿真；启动仍由订单详情对话框选择工件和 `single/dual`。
- 无 DB 表/列迁移、无 DB 可编辑方案、无新增 `OrderSource`；订单
  `OrderSpec`/DAG digest/compiler/validator 不变。
- 方案目录按当前工件 profile 过滤：`v005` 显示 13 个 full-flow 方案，
  `v002` 显示全部 15 个；MVP 方案不会出现在 full-flow 工件列表。
- 车队只是展示提示，不写入订单。只有 `final_alt_kit` + v005 + `dual`
  同时使用 `agv_1`（B→A）和 `cart_2`（D→E）载货；`final_direct_kit`
  `dual` 只用 `cart_2`，`single` 只用 `agv_1`；MVP 不使用 AGV。
- 前缀/运输变体（例如 `semi_ac_direct_a`、`semi_ab_alt_ba`）是中间态/
  运输演示，目标可能停在工位、传送带或 AGV 上；不要把它们当作最终产品
  已验收能力。

方案与验收边界见
[订单方案目录实施报告](../../implementation/reports/order-orchestration/v1-order-variant-catalog-workbench.md)。

### 前端订单工作台（阶段 5/9/10）

独立前端位于 `frontend/`（React + TypeScript + Vite + React Flow）。先启动
本机订单 API，再启动前端；浏览器不直接控制 CoppeliaSim。

    # 终端 1：订单 API（默认 127.0.0.1:8080；在仓库根目录执行）
    uv run flexible-factory api serve --host 127.0.0.1 --port 8080

    # 终端 2：前端开发服务器（默认 127.0.0.1:5173，/api 代理到 8080）
    cd frontend
    npm ci
    npm run dev

打开 `http://127.0.0.1:5173/orders`。页面包括订单列表、订单编辑器、自动规划
和运行详情；编辑器的“服务端预览”是校验权威，保存总是创建新的不可变版本。
订单列表顶部的“订单方案目录”按机械臂 chips（A–E）、运输 chips（B→A、
D→E）、差异、层级/验证和车队提示展示 15 个方案；可筛选并一键创建普通订单，
创建后跳转订单详情，不自动启动。已保存的方案订单显示“方案”徽标。
编辑器与 planner 页的“场景工件”输入可直接加载具体 artifact 的 profile
能力；物料/模板/区域下拉来自服务端目录，不再使用固定物料集合。切换工件
后，与当前 profile 不兼容的节点/连线/投料会列入诊断并阻止保存，可点击
“清理不兼容项”移除。
planner 页可选择“规划车队假设”（single/dual）并查看候选的车队分工和降权
标记；该假设不写入订单 DAG，启动时仍需选择实际运行模式。
运行页只读显示服务端节点/事件快照，stop 按钮只发送受控停止请求。
订单详情“确认启动”对话框可选单车/双车：默认单车；双车按钮按
`GET /api/fleet` 的工件能力启用/禁用，运行详情显示本次模式、策略版本和
实际选车。

    npm test          # Vitest 单元测试
    npm run e2e       # Playwright 三条旅程（首次先 npm run e2e:install）
    npm run build     # 生产静态产物 frontend/dist/

真实 CoppeliaSim 的 UI 验收入口见
[frontend/README.md](../../../frontend/README.md) 的
`e2e/real_acceptance.mjs`（`manual`/`planner`/`mvp-manual`/`mvp-planner`/
`start`/`verify`）；该脚本不使用 route mock，会实际启动订单运行。设置
`ACCEPT_FLEET=dual` 可在启动对话框选择双车，并断言运行页的车队模式、策略
版本和实际选车；`ACCEPT_PRODUCT=FLANGE_ASSY` 可切换 MVP 验收产品。

开发 API 目标可用 `VITE_DEV_API_TARGET` 覆盖；生产 API 基址可用
`VITE_API_BASE_URL` 覆盖（默认 `/api`）。前端与 API 不同源部署时需使用
同源反向代理或显式 CORS allowlist；首期 API 无认证/TLS，只作为本机工程
工具使用。详细说明见 [frontend/README.md](../../../frontend/README.md)
（仓库内路径：`frontend/README.md`）。

## 场景文件（scenario）

场景文件把“工件 + 订单版本 + 运行选项 + 设备投影”固定为一个可复现输入。
文件放在 `scenarios/<scenario_id>.json`（数据目录，不是 Python 包）。

    {
      "schema_version": "v1_scenario_20261128b",
      "scenario_id": "full_flow_with_cart2",
      "artifact_id": "v1/L5_UFLOW/v005_20261117_110924",
      "scene_profile": "full_flow",
      "order": {"order_id": "order-full-flow-001", "version": 1},
      "transport_fleet": "dual",
      "max_sim_time": 1200.0,
      "path_reuse": "CACHE_THEN_PLAN",
      "record_video": false,
      "devices": {"add": ["cart_2"], "remove": []}
    }

`path_reuse` 省略时默认 `CACHE_THEN_PLAN`；显式写 `"off"` 仍关闭路径复用。
`SCENARIO_SPEC_VERSION = v1_scenario_20261128b` 反映该默认语义变化。

先只读预检，再运行：

    flexible-factory scenario validate --file .\scenarios\full_flow_with_cart2.json --json
    flexible-factory scenario run --file .\scenarios\full_flow_with_cart2.json

`scenario validate` 只读取工件 manifest、订单版本和目录/绑定，不连接
CoppeliaSim；退出码 0 表示通过，1 表示场景文件或语义预检失败。`scenario run`
先执行同一预检，再复用现有 `OrderService`/订单 runner；`RunCoordinator` 仍是
唯一步进点，不新增第二套 worker。

设备语义：

- `devices.add` 只激活已登记且已有静态绑定、且 alias 存在于目标工件 manifest
  的实例；全新 ID（例如 `agv_2`）在启动前返回
  `SCENARIO_DEVICE_NOT_REGISTERED`/`SCENARIO_DEVICE_UNBOUND`。
- `devices.remove` 是本次运行的逻辑删除，不删除工件对象或数据库事实；删除
  关键能力设备会在启动前返回 `SCENARIO_DEVICE_REMOVAL_INVALID`。
- `dual` 车队仍要求 `cart_2` 在活动目录和工件 alias 中；删除 `cart_2` 后只能
  用 `single`。
- 场景文件不写入工件、订单版本或 DAG digest；修改工件后应更新
  `artifact_id`，而不是改写旧场景文件。

## 静态工艺与资源定义的数据库存储（维护操作）

产品工艺定义（代码对象 `RecipeSpec`）、工序模板、路线、设备、能力和区域等静态
工艺与资源定义（代码/API 名称为 `ProcessCatalog`/`catalog`，下文简称“目录”）
可持久化到本地 SQLite；默认路径
`var/catalog/catalog.db`（不写入受保护的场景包目录）。该功能不影响默认
运行：`run` 仍读取代码内定义，只有显式 `--catalog-source db` 才读取已发布的
数据库版本。目录是可复用的静态定义，不是文件夹，也不是 UID、实时物料位置、
运行资源占用或设备状态；后几类状态由运行时账本和控制器管理。
数据库查看方式汇总见
[本地数据库查看指南](../../implementation/reference/data-platform/database-inspection-guide.md)。

    # 初始化或升级 schema（幂等）
    flexible-factory catalog init

    # 导入代码默认目录为 staging release（--release-id 可省略）
    flexible-factory catalog import --release-id rel_v1_process_20261103b_01

    # 校验后原子发布
    flexible-factory catalog publish --release-id rel_v1_process_20261103b_01

    # 状态、代码/数据库影子对比、完整性与往返校验
    flexible-factory catalog status
    flexible-factory catalog diff
    flexible-factory catalog verify

    # 显式使用数据库中已发布的定义运行 full_flow
    flexible-factory run --scenario full_flow --time 700 --catalog-source db

`catalog diff` 必须输出 `"ok": true` 且差异为空；`run --catalog-source db`
也会在连接 CoppeliaSim 前执行同样的等价检查，不一致则拒绝启动。数据库不可用
或没有已发布 release 时不会回退到代码内定义，错误为 `CATALOG_*`。需要
CoppeliaSim 的 `full_flow` 验收不在静态定义数据库维护命令范围内。

开发者也可直接使用 Alembic：

    alembic -c alembic.ini -x db_url=sqlite:///E:/path/catalog.db upgrade head
    alembic -c alembic.ini -x db_url=sqlite:///E:/path/catalog.db check

## 知识图谱导入（维护操作）

真实 Neo4j dump 的载入、只读导出、staging、审核和发布流程统一维护在
[本地 Neo4j 工具说明](../../../tools/neo4j/README.md)。导入验收结果以
[知识图谱实施报告](../../implementation/reports/data-platform/v1-knowledge-graph-import.md)
为准。`knowledge import` 只写 staging；校验失败时不得发布。

阶段 5.1 的语义映射审查清单可用 `knowledge mapping` 从已发布抽取生成；
清单中的所有 Operation/Action/Parameter/Capability 都是 unresolved，需人工
确认后才能转换为 catalog 候选，不会自动发布：

    flexible-factory knowledge mapping --extraction-id <id> --out <json>

## 运行记录与查询（维护操作）

`run` 默认在开始/结束边界批量写运行记录到同一数据库
（`var/catalog/catalog.db`）；仿真循环内不写库。写库失败只会在运行报告
标记持久化失败，不影响仿真结果。可用 `--run-records off` 关闭。

    flexible-factory report runs
    flexible-factory report run --run-id <run_id>
    flexible-factory report genealogy --run-id <run_id> --uid <final_uid>
    flexible-factory report waits --run-id <run_id> --resource arm_A
    flexible-factory report timeline --run-id <run_id> --instance-id <id>

不传 `--run-id` 时使用最近一次运行。四个命令分别对应：

- `run`：运行汇总与验收（Q1）；
- `genealogy`：FINAL 物料谱系（Q2）；
- `waits`：资源等待/竞争（Q3）；
- `timeline`：工序时间线与失败取证（Q4）。

数据库可直接用 SQLite 查询；记录全部保留，当前没有自动清理命令。需要
CoppeliaSim 的 `full_flow` 与运行记录联合验收不在本机维护命令范围内。

## 数据库可视化（维护操作）

生成一个自包含 HTML 仪表盘（不依赖外部 CDN 或服务端）：

```powershell
uv run python .\tools\db_dashboard.py `
  --db .\var\catalog\catalog.db `
  --out .\docs\implementation\runs\db_dashboard.html `
  --open
```

仪表盘显示：

- 总览（DB 路径、revision、生成时间、离线只读状态和关键计数）与页内锚点导航；
- 知识图谱（SQLite 知识表的按类型分组视图、节点/关系表格）；
- 实体类型与关系谓词计数；
- 运行记录列表、Q4 工序时间线、Q3 资源等待、Q2 物料谱系；
- **工艺与资源定义（目录）**：工序依赖 DAG（点击工序查看端口/资源/候选设备/工步）、
  路线卡片、互斥资源申请顺序、设备与能力、区域容量、物料类型、订单入口、
  场景绑定；
- 定义发布版本、知识来源与抽取状态。

工艺与资源定义来自已发布 release；如果数据库还没有相关数据，先执行：

```powershell
uv run flexible-factory catalog import --db .\var\catalog\catalog.db
uv run flexible-factory catalog publish --db .\var\catalog\catalog.db --release-id <release_id>
```

页面是只读快照，数据变化后重新运行生成命令。图谱也可直接在 Neo4j
Browser（`http://localhost:7474`）查看，例如：

```cypher
MATCH p=()-[]->() RETURN p LIMIT 100;
MATCH (i:Instance)-[:achieve_goal]->(g:Goal) RETURN i, g LIMIT 50;
```

Browser 使用本地 Neo4j 容器的用户名/密码；SQLite 仪表盘不需要 Docker。

## 迁移与重建（维护操作）

从历史 stage4 场景包生成 v1 副本（幂等；来源只读）：

    flexible-factory migrate \
      --source docs/scene_artifacts/stage4/L5_UFLOW/v004_20261029_133249 \
      --note "v1 migration"

迁移流程：校验来源 manifest/scene 摘要 → 复制场景 → 生成 v1 manifest 与
`extra.v1` 契约 → 重载并全量校验 → 原子更新 `v1/current.json`。任一步失败
都不更新 current，也不修改来源场景包。

从历史 stage3 父场景显式重建 v1 场景（高级维护）：

    flexible-factory build \
      --parent docs/scene_artifacts/stage3/L2_MIRROR/v008_20261029_112305 \
      --save --note "v1 rebuild"

`build` 加载父场景并增加 C/D/E 与物流线；`--save` 保存新 v1 版本。
每次保存创建新版本，不覆盖已验收场景包。

## 固定动作路径回放（五臂全阶段）

`run`、`order start`、`api serve`（含前端订单启动）和场景文件默认使用已通过
最终复核的固定动作关节路径（`CACHE_THEN_PLAN`），跳过重复 IK/候选搜索。
覆盖五台臂的 `APPROACHING`、`LIFTING`、`TRANSFERRING`、`PLACING`、
`RETREATING` 五个最终执行阶段；影子规划与 A 臂 pre_pick 分支 lookahead
不读写路径库。执行期碰撞、偏差、超时和腕部分支联锁不变。

在线规划成功后记录先挂起；控制器完成该动作现有阶段复核（如转运水平
高度/姿态）后才写回，失败或被丢弃的候选不落库。命令行默认
`--path-reuse CACHE_THEN_PLAN`；显式 `--path-reuse off` 关闭全部阶段的缓存。
订单运行 summary 的 `path_reuse` 字段记录 lookup/replay/miss、
planner 墙钟、按臂统计和按阶段统计（`by_phase`），`off` 时为 `null`。

首次运行（在线规划并写回；同一命令二次运行即可命中）：

    flexible-factory run --artifact v1/L5_UFLOW/v005_20261117_110924 \
        --scenario full_flow --run-records off \
        --out-dir docs/implementation/runs \
        --log docs/implementation/runs/path_reuse_cache.log

只生成缓存（预热；不改速度/碰撞/执行参数）：

    flexible-factory run --artifact v1/L5_UFLOW/v005_20261117_110924 \
        --scenario full_flow --path-reuse PLAN_ONLY \
        --path-library-root docs/path_library --run-records off

关闭路径复用：

    flexible-factory run --artifact v1/L5_UFLOW/v005_20261117_110924 \
        --scenario full_flow --path-reuse off

模式：

| 模式 | 行为 |
|---|---|
| `CACHE_THEN_PLAN` | 默认；先精确回放，未命中在线规划，阶段复核通过后写回 |
| `off` | 始终在线规划，不读写路径库 |
| `PLAN_ONLY` | 始终在线规划；阶段复核通过后导出记录（预热/采集） |
| `CACHE_ONLY` | 只回放；未命中失败（固定动作回归；全启时 B/D 可能按设计未命中） |

- 路径库目录：`docs/path_library/<scene-slug>/<phase-slug>/<path-id>.json`，
  例如 `PLACING_place`、`LIFTING_cartesian`、
  `TRANSFERRING_horizontal_direct`；记录版本
  `v1_path_record_20261128`（旧版 `v1_path_record_20261121` 仍可读取），
  不保存 CoppeliaSim 句柄或旧 context。
- 匹配键至少包含场景工件、阶段/变体、臂、工具杯口半径、载荷、起始关节、
  目标序列摘要和运动配置版本；任一项变化即未命中。多目标/多段计划保存
  完整目标序列并按原段边界回放，回放时按当前 goal 重建逐 waypoint 上下文。
- A/C/E 的汇是固定交接台/传送带/缓冲，预期精确命中；B/D 的汇是 AGV 实测
  托盘位姿，托盘变化时 `CACHE_THEN_PLAN` 自动回退。本方案不做托盘相对路径
  变换或路径平移。
- 实机 dual `full_flow` 对照（v005，2026-11-29）第二次运行 49 次查找中
  15 次回放；`APPROACHING`/`LIFTING` 因实测抓取位姿/起点变化全部回退。
  命中率依赖实测重复性，不外推到其他工件或批次。
- 运行报告和 `path_reuse` 统计包含每臂与每阶段的
  `lookup/replay/fallback/planner_calls`、写入/写入失败/复核拒绝计数、
  查找/规划墙钟和 `last_miss_reason`。
- 路径库不参与 `config_digest()`/`layout_digest()`；根目录不得位于
  `docs/scene_artifacts/`。删除记录即可回退在线规划。
- 两次运行报告可离线对比：
  `python tools/compare_path_reuse_runs.py --run1 <a.json> --run2 <b.json>
  --out <comparison.json> [--top N]`，输出按阶段/状态/臂/变体/规划来源的
  命中、回退、规划墙钟（搜索/后处理/复核/诊断）、命令数、执行步数、
  IK/碰撞/净距工作计数和 TCP 终点误差，并列出最昂贵的成功/失败候选；
  旧报告缺少新字段时按 0/空处理；不连接 CoppeliaSim。
- 路径键必须含场景工件 ID。`run --no-load` 若当前会话没有工件 ID（例如
  未保存的 build 场景），默认 `CACHE_THEN_PLAN` 无法形成键，需显式
  `--path-reuse off` 或先 load/save 一个工件。

## 运行录像（仿真视频）

`run`、`order start`、`api serve` 和前端启动对话框支持可选录制 MP4。默认
关闭；开启后录制从启动点校验通过、stepping 开始到运行结束/失败的整段动作，
输出 `var/recordings/<run_id>.mp4` 和同名 `.json`（状态、帧数、仿真/视频
时长、机位、抽帧间隔）。录制是运行旁路：相机对象不写入场景工件；编码、
写盘或相机失败只把 `recording.status` 标记为 `failed`/`partial`，不改变
运行结果、退出码或运行记录。

命令行（三个入口共用参数）：

    flexible-factory run --scenario full_flow --record on
    flexible-factory order start --order-id mvp-compressor-001 --version 1 --record on
    flexible-factory api serve --record-default off

| 参数 | 默认 | 说明 |
|---|---|---|
| `--record {on,off}` | `off` | 本次运行是否录像；`api serve` 用 `--record-default` |
| `--record-dir` | `var/recordings` | 输出目录；不得位于场景工件目录内 |
| `--record-size` | `1280x720` | 分辨率，宽高必须为偶数 |
| `--record-sample-dt` | `0.1` | 每帧对应的仿真时间；20 fps 视频下 0.1 s 为 2× 播放 |

- 显式 `--record on` 但 ffmpeg 不可用时，命令在连接仿真前报错退出，不会白跑。
- 前端：启动对话框勾选“录制本次运行”；运行页显示播放器、下载链接；运行中
  显示已采集帧数。API 启动 body 使用 `record: true`，视频地址为
  `GET /api/runs/{run_id}/video`（支持 Range，可拖动进度条）。
- 导航“运行记录”（`/runs`）集中展示跨订单记录、工序组合与目标，可搜索工序、
  方案和状态，或勾选“仅显示有录像的运行”。列表通过 `GET /api/runs?limit=200`
  每 10 秒刷新；播放链接进入该次运行的录像面板。
- 只对真实仿真运行有效：`planner_test`/`compiler_only` 不产生视频。v1 用户
  场景是 `full_flow`，CLI 的 5 个内部回归场景同样可以录像。
- 录制会增加每步渲染开销，日常验收和无演示需求的批量运行保持默认关闭。
- 版本 `v1_recording_20261209`：首次抽帧立即采样，使一步完成的 MVP 逻辑装配
  也能生成录像；采样时显式渲染已提交画面，直接来料 MVP 聚焦对应装配岛；详见
  [运行录像报告](../../implementation/reports/simulation/v1-simulation-recording.md)。

### 全量工序组合录制

`tools/record_order_variants.py` 从两个 profile 的方案 API 读取已登记路线、非空
前缀和齐套合流组合（当前共 15 个），生成 JSON/Markdown 清单。默认只列举，
加 `--execute` 后逐个创建数量为 1 的普通订单，执行真实仿真并录制；两个 API
必须共用 `var/catalog/catalog.db`，保证主前端也能查看实验工件的运行和视频。

```powershell
# 主 API / 前端使用常规 8080 / 5173；额外启动实验工件 API
flexible-factory api serve --port 8082 --artifact-root docs/scene_artifacts/experiments/assembly-mvp --db var/catalog/catalog.db
python tools/record_order_variants.py --manifest docs/implementation/runs/process_combinations.json
python tools/record_order_variants.py --execute --manifest docs/implementation/runs/process_combinations.json
```

清单记录每个方案的明确分支、模板、目标、订单、run_id、真实状态、录像元数据
和前端链接；相同清单再次执行会接续未完成运行，`--retry-incomplete` 可重跑运行
或录像未成功的终态项并保留旧 attempt。中断脚本只停止轮询，已启动的 API worker
会继续运行。录制脚本一次只启动一个仿真；执行期间不从其他页面启动第二个运行。
`--rerecord <variant_id>` 可为指定的已结束方案新建一次录像，旧记录保留。

## 启动阶段计时（性能诊断）

`run` 从 ZMQ 连接、加载工件、启动点校验、组件构建到 `start_stepping` 的耗时
可用仓库内脚本单独测量。脚本复现 `run` 的启动路径，在仿真刚启动时立即
停止，不执行场景循环：

    uv run python tools/measure_startup_stages.py

常用选项：

    # 使用当前已加载场景, 不重新 load
    uv run python tools/measure_startup_stages.py --no-load

    # 不写运行记录, 避免在 catalog.db 留下 ABORTED 记录
    uv run python tools/measure_startup_stages.py --run-records off

    # 启动后额外运行传送带驱动探测 (会步进仿真约 35 次)
    uv run python tools/measure_startup_stages.py --probe

- 计时阶段：`process_import`、`batch_resolve`、`catalog_resolve`（仅
  `--catalog-source db`）、`logger_setup`、`zmq_connect`、`lifecycle_init`、
  `artifact_load`、`prepare_start_validation`、`run_record_init`、
  `build_components`、`snapshot_write`、`simulation_start`；`build_components`
  另给出 `build.base_components`、`build.ik_initialize_total`、
  `build.shadow_runtime`、`build.suction_controllers` 子项（与主项重叠）。
  `profile.*` 子项用于拆分加载/校验内部耗时：`profile.load_scene`（独立的
  `sim.loadScene` 计时）、`profile.adopt_stage4_scene`（历史键名，现由
  `adopt_flow_scene` 产生）、`profile.ensure_scene`、
  `profile.build_validation_context`、`profile.validate_artifact`、
  `profile.validate_contract`；JSON 的 `parent` 字段记录嵌套关系，
  `derived` 给出 `artifact_load_other_s`、
  `artifact_load_minus_adopt_s`、`prepare_start_validation_other_s` 等
  可复算关系。**这些子项和 `build.*` 都是重叠计时，不能相加，真实启动总
  时间只看 `startup_total_wall`。** `--probe` 时追加
  `post_start.conveyor_drive_probe`。
- JSON 还记录 `simulator`、`config_digest`、`layout_digest`（当前代码）、
  `artifact_id`/`manifest_digest`/`artifact_layout_digest`（加载工件），以及
  清理后的 `leftover` 与 `cleanup_ok`；发现 `Shadow_*` 残留时打印警告。
- 结果输出到 stdout 表格和
  `docs/implementation/runs/startup_timing_<stamp>.json`。停仿真、销毁影子臂、
  结束运行记录/生命周期等清理动作单独计时，不计入“进程开始 → 仿真启动”总计。
- 脚本与 `run` 一样会加载 `v1/current.json` 指向的工件（除非 `--no-load`），
  会替换 CoppeliaSim 当前场景；先确认没有未保存的 GUI 改动。
- 默认 `--run-records on` 会写一条 RUNNING 记录，并在清理时标记为 `ABORTED`；
  不需要该记录时使用 `--run-records off`。
- 脚本不是 pytest 钩子，也不会被 `flexible-factory` 自动调用；运行前需启动
  CoppeliaSim 和 ZMQ 23000，并先从仓库根目录执行 `uv sync`。

### 启动计时 A/B（load vs --no-load）

同一机器、同一工件和同一 CoppeliaSim 版本上，按 `load`、
`--no-load` 交替至少 3 次/组；`load` 包含 manifest/摘要、`sim.loadScene`
和 adopt，`--no-load` 只做已加载场景的 adopt 与启动点校验。先跑一次预热，
再用 `--out` 指定稳定文件名记录正式 3 组，最后汇总：

    uv run python tools/compare_startup_timings.py \
      --group load=docs/implementation/runs/startup_ab/load_*.json \
      --group noload=docs/implementation/runs/startup_ab/noload_*.json \
      --out docs/implementation/runs/startup_ab/summary.json

汇总工具只读 JSON、不连接 CoppeliaSim，输出每组 min/median/max/总体标准
差、关键阶段中位数和相对基线差值；含 `error` 的运行会被排除并列出。
A/B 结论只对同机、同工件、同仿真器版本有效，不能外推为跨机器/跨场景保证。

## 产物与日志

- 场景包：`docs/scene_artifacts/v1/L5_UFLOW/vNNN_<stamp>/`
- current 指针：`docs/scene_artifacts/v1/current.json`
- 运行报告：`docs/implementation/runs/v1_run_<scenario>_<stamp>.json`
- 默认日志：仓库根目录 `flexible_factory.log`（`--log` 可覆盖）
- 校验报告：`docs/implementation/runs/scene_validation_<artifact>_<stamp>.json`
- 启动计时报告：`docs/implementation/runs/startup_timing_<stamp>.json`
  （由 `tools/measure_startup_stages.py` 生成）

## 排查

- 连接失败：检查 CoppeliaSim 是否运行、ZMQ add-on 是否启动、端口是否为 23000。
- 找不到场景包：运行 `flexible-factory list`，确认 `v1/current.json`。
- 场景未通过校验：`run` 会拒绝并给出差异数；先 `load`，再运行可选
  `validate` 查看详细报告。不要编辑受保护场景包绕过摘要检查。
- 运行中残留锁：`flexible-factory status` 显示 lock owner；确认进程已退出后
  `stop`，生命周期会清理陈旧锁。
- 迁移来源场景包不匹配：v1 运行期不比较 stage2/stage3 当前配置摘要，只把来源
  记录在 provenance；若保留的来源场景包被修改，迁移时摘要校验会失败。

## 维护约定

本文件是 v1 启动、场景包生命周期和运行方法的操作手册。改动启动/连接方式、
常见 CLI 操作、运行模式或场景包派生规则时，必须同步更新本文件，并核对 README、
场景包说明与实现保持一致。新增、删除或修改 CLI 命令/参数时，还必须同步更新
[CLI 参数手册](CLI_REFERENCE.md)，并用受影响命令的 `--help` 核对参数表。新增
可运行模式时，补充其前置场景包、加载步骤、
运行命令和输出位置。新增 `catalog` 定义数据库、知识图谱或运行记录命令时，同步更新
本节、[资源目录数据库化实施报告](../../implementation/reports/data-platform/v1-catalog-persistence.md)、
[知识图谱导入实施报告](../../implementation/reports/data-platform/v1-knowledge-graph-import.md)
与[运行记录实施报告](../../implementation/reports/data-platform/v1-run-record-persistence.md)。
修改 `tools/measure_startup_stages.py` 的启动路径、计时阶段名或输出字段，
或修改 `tools/compare_startup_timings.py` 的分组/汇总字段时，同步更新本文件
的“启动阶段计时”一节。
