---
title: 全阶段固定路径复用实施报告
type: report
status: review
created: 2026-11-28
updated: 2026-11-29
scope: v1 运动规划（五臂五阶段路径缓存、复核后写回、默认启用）
---

# 全阶段固定路径复用实施报告

本报告记录
[运动规划效率剩余工作](../../plans/simulation/simulation-motion-planning-performance-remaining.md)
中“全阶段路径缓存”部分的实现事实。原规划全文已归档到
[运动规划效率剩余工作（归档）](../../archive-plans/simulation/simulation-motion-planning-performance-remaining.md)。

**结论：** 代码、离线测试、文档、focused A 臂实机和 dual `full_flow`
两次运行均已完成；证据见
[v1_all_phase_path_reuse_20261129.json](../../evidence/simulation/v1_all_phase_path_reuse_20261129.json)。
dual `full_flow` 第二次运行 49 次查找中 15 次精确回放、34 次按契约回退在线
规划，规划墙钟 321.1→265.8 s（-55.3 s），但总仿真时间 285.7→292.2 s
未下降，因此不声称 `full_flow` 总耗时必然降低。single 车队第二次 attempt
在 A 臂 `RELEASING` 释放修正失败，该任务运动段均为在线规划；该失败
attempt 保留在证据中，不作为缓存通过证据。未覆盖运动段计时已采集；
P2/P3 仍需按证据决定，未实施。

## 1. 实施内容

### 1.1 路径记录与精确键

- `PathKey` 字段不变；阶段标识统一为 `<STATE>:<variant>`，例如
  `PLACING:place`、`APPROACHING:approach`、`LIFTING:cartesian`、
  `TRANSFERRING:horizontal_direct`、`RETREATING:park`。阶段/变体进入
  精确键和路径 ID，同一阶段的不同候选不会共用记录。
- `PathRecord` 新增可选 `targets`（完整目标序列），用于多目标/多段记录
  的诊断与回放校验；目标摘要仍由 `key.targets_digest` 精确匹配。旧版记录
  不保存请求 goal，`lock_policy="free"` 的回退记录无法从执行段反推请求摘要；
  新记录保存完整 `targets`，可复核键来源。
- 未新增运动环境摘要：当前键中的场景工件 ID + 运动配置版本已表达本项目的
  碰撞/可达性差异；`ScenarioCatalogProjection` 的设备增删只改目录与调度候选，
  不改变已加载几何。若后续设备投影改变运动环境，由仿真适配层生成摘要再扩展
  键，不把 `ScenarioSpec` 传给缓存核心。
- 记录版本升为 `v1_path_record_20261128`。旧版
  `v1_path_record_20261121` 仍可读取和回放（无 `targets`），但
  `PathLibrary.put()` 只写当前版本；同键重新导出会覆盖升级。
- 策略版本升为 `v1_path_reuse_20261128`（写入 `plan.replay`）。
- 已提交的 `docs/path_library` 7 条 `PLACING` 旧记录未改写，仍通过
  `tests/test_v1_path_library_artifacts.py` 校验并可精确命中。

### 1.2 多目标/多段回放

- 移除“只回放单目标”的限制；导出不再要求 `len(goals) == 1`。
- 回放按记录段顺序重建逐 waypoint `MotionContext`：目标段使用当前 goal 的
  接触/姿态标志，中转段（`transit_*`）沿用基础上下文；多目标接近段不会
  继承抓取段的 `allow_target_contact`。
- 段名与当前 goal 序列不一致、目标数不一致或段点数不自洽时按未命中处理，
  不拼接近似路径。

### 1.3 阶段复核后写回

- 在线规划成功只生成与 `MotionPlan.pending_path_record` 关联的待提交
  记录；`PathReusePolicy.commit(plan)` 在控制器完成阶段复核后原子写入。
- 规划失败、记录不自洽、候选被丢弃时不提交；`reject(plan, reason)` 丢弃
  挂起记录并按阶段计数，转运水平高度/姿态复核拒绝会调用它。
- `CACHE_THEN_PLAN` 未命中总是写回；`PLAN_ONLY` 仍由 `export` 控制且同样
  延迟到阶段接受后导出；`CACHE_ONLY` 不规划、不写入。
- 回放命中不重复生成记录；写入继续使用临时文件 + `os.replace`。

### 1.4 控制器接入

- `MotionUnitController._plan_with_reuse()` 包装五个最终执行阶段的规划调用：
  `APPROACHING`（pre_pick → pick 双目标）、`LIFTING`、`TRANSFERRING`
  （每个候选一个变体）、`PLACING`、`RETREATING`。
- `FlowUnitController._plan_lift()` 的笛卡尔/关节/解锁回退各用独立变体；
  `reuse=False` 供 A 臂 pre_pick 链 lookahead 使用，不读不写路径库。
- A 臂交接台 park 撤离使用 `RETREATING:park`；其余撤退使用
  `RETREATING:retreat`。
- `ArmExecutor` 不再只向 `PLACING` 注入策略；控制器逐状态检查
  `PathReusePolicy.applies()`。影子规划、`_select_pre_pick_branch()` 和
  转运 lookahead 继续直接调用 `LocalPlanner`。
- 回放路径仍交给原 `JointStreamExecutor`，执行期碰撞/偏差/超时/腕部分支
  联锁不变；转运回放继续重跑 `horizontal_transfer_check()`。

### 1.5 默认值与配置贯通

- `CACHE_THEN_PLAN` 成为以下入口默认值：CLI `run`、CLI `order start`、
  CLI `api serve`、API 请求缺省、`OrderService.start()/run_sync()`、
  `OrderRunCommand.path_reuse_mode`、`ScenarioSpec.path_reuse`。
- 覆盖优先级保持：API body > API 服务默认；CLI 显式参数 > CLI 默认；
  场景文件显式值 > 场景默认。显式 `off` 在全部入口仍可关闭缓存。
- `build_path_reuse_policy()` 默认模式改为 `CACHE_THEN_PLAN`，并移除
  只启用 `PLACING` 的硬编码；`PathReusePolicy.enabled_phases` 默认五阶段。
- `SCENARIO_SPEC_VERSION` 升为 `v1_scenario_20261128b`（场景文件省略
  `path_reuse` 的默认语义变化）；`SCHEMA_VERSION`、`SCENE_CONTRACT_VERSION`、
  `config_digest()`/`layout_digest()`、产品版本和数据库 schema 不变。

### 1.6 可观测性

- `PathReusePolicy.stats()` 增加 `export_failed`、`plan_failed`、
  `review_rejected` 和全局 `by_phase`（每阶段
  `lookup/replay/miss/planner_calls/write/write_failed/failed/rejected`）。
- 运行摘要和运行记录 compact result 保留 `path_reuse`；控制器在命中/写回
  日志中带 `record_id`、阶段和记录路径。
- `path_reuse_info()` 与启动日志显示生效模式、根目录、记录数、启用阶段、
  `export` 和 `write_back`。

## 2. 测试与结果

本轮新增/调整的离线测试：

| 测试 | 覆盖 |
|---|---|
| `tests/test_v1_motion_path_reuse.py` | 五阶段默认、多目标回放上下文、挂起/提交/拒绝、旧版记录、按阶段统计、APPROACHING 控制器接入 |
| `tests/test_v1_motion_transfer_trajectory.py` | 转运变体只提交最终接受路径、lookahead 不触碰策略 |
| `tests/test_v1_path_reuse_options.py` | 默认 `CACHE_THEN_PLAN`、五阶段启用、CLI/API/订单默认 |
| `tests/test_v1_path_library_artifacts.py` | 已提交记录版本兼容与五臂覆盖 |
| `tests/test_v1_order_runner_units.py` | 订单 runner 策略阶段 |
| `tests/test_v1_arm_executor_path_reuse.py` | `ArmExecutor` 不再按 `PLACING` 过滤，策略传入控制器 |
| `tests/test_v1_order_service.py` | 服务默认模式 |
| `tests/test_v1_scenario.py` / `test_v1_scenario_cli.py` | `SCENARIO_SPEC_VERSION`、省略默认、显式 `off`、命令透传 |

结果：`python -m pytest -q` → **916 passed, 8 skipped**（2026-11-29，本机
Windows；跳过项为需要 `FLEXIBLE_FACTORY_SIM=1` 的实机测试）。

### 2.1 focused：A 臂 PLACING 跨会话对照

`FLEXIBLE_FACTORY_SIM=1 python -m pytest -q
tests/test_v1_stage2_arm_sim.py -k path_reuse -s` 两次新会话均 `DONE`、无安全
锁存；首次 `PLAN_ONLY` 在线规划并写回，第二次 `CACHE_ONLY` 精确回放。

| 运行 | plan_source | planner_calls | search / verify / postprocess (s) | 规划墙钟 (s) | commands | steps | sim_duration (s) | 终点 pos / ang |
|---|---|---:|---|---:|---:|---:|---:|---|
| run1 | online | 1 | 1.828 / 1.453 / 0.844 | 4.906 | 20 | 81 | 4.0 | 0.845 mm / 1.368 mrad |
| run2 | cache | 0 | 0 / 0 / 0 | 0.016 | 20 | 81 | 4.0 | 0.845 mm / 1.370 mrad |

两次 TCP 终点距离 1.0e-6 m；回放阶段为 `PR_LOOKUP → PR_REPLAY → PR_DONE`，
记录 ID `80abb9fdb4ef03f6`。两次完整 A 臂任务驱动墙钟分别为 160.49 s 和
136.31 s，包含两次会话的场景恢复，不作为单段耗时对比。

### 2.2 dual full_flow：五阶段两次运行

v005、`full_flow`、default 批次（RAW_A/RAW_B/RAW_D = 1/1/1）、`dual` 车队、
全新路径库根目录；两次均 `SUCCEEDED`、`final_count=1`、无安全锁存。
single 车队的失败 attempt 见 §2.3，因此正式对照使用场景报告已验证的 dual
模式。

| 指标 | run1 | run2 |
|---|---:|---:|
| 墙钟 (s) | 1010 | 954 |
| steps | 5697 | 5827 |
| sim_time (s) | 285.7 | 292.2 |
| 验收 | SUCCEEDED | SUCCEEDED |
| lookup | 49 | 49 |
| replay | 3（同次运行内） | 15 |
| fallback / planner_calls | 46 / 46 | 34 / 34 |
| 写入记录 | 42（0→42） | 30（42→72） |
| 规划墙钟 (s) | 321.075 | 265.782 |
| 查找墙钟 (s) | 0.015 | 0.000 |
| plan_failed / review_rejected | 4 / 0 | 4 / 0 |

run1 的 3 次回放是同一运行内先写回、后续同键动作再命中（PLACING 2、
TRANSFERRING 1）；run2 的 15 次回放来自跨运行记录，其余 34 次因起点/实测
目标变化按精确键未命中并回退在线规划。规划墙钟下降 55.3 s（17.2%），但
总仿真时间增加 6.5 s，故只报告规划段收益。

按阶段（run2）：

| 阶段 | lookup | replay | miss / planner_calls | 写入 |
|---|---:|---:|---:|---:|
| `APPROACHING:approach` | 9 | 0 | 9 / 9 | 9 |
| `LIFTING:cartesian` | 9 | 0 | 9 / 9 | 9 |
| `TRANSFERRING:horizontal_direct` | 9 | 3 | 6 / 6 | 2 |
| `TRANSFERRING:horizontal_detour_+0.30` | 4 | 0 | 4 / 4 | 4 |
| `PLACING:place` | 9 | 7 | 2 / 2 | 2 |
| `RETREATING:park` | 2 | 1 | 1 / 1 | 1 |
| `RETREATING:retreat` | 7 | 4 | 3 / 3 | 3 |

按臂（run2 replay/lookup）：A 2/11、B 0/5、C 4/12、D 1/6、E 8/15。B 臂
取放依赖实测 AGV 托盘/起点，精确未命中后回退，符合键设计。

按执行状态汇总两次运行（命令/步数/执行时长/规划三段/最大终端误差）：

| 状态 | 规划来源 run1 → run2 | commands | steps | sim_duration (s) | search/verify/postprocess run1 → run2 (s) | run2 最大 pos / ang |
|---|---|---|---:|---:|---|---|
| APPROACHING | 9 online → 9 online | 232→251 | 1459→1597 | 72.05→78.95 | 13.032/17.344/5.077 → 12.768/18.313/5.140 | 1.332 mm / 1.078 mrad |
| LIFTING | 9 online → 9 online | 128→128 | 533→532 | 26.20→26.15 | 10.703/12.531/4.908 → 10.673/12.561/4.813 | 0.329 mm / 2.828 mrad |
| TRANSFERRING | 8 online+1 cache → 6 online+3 cache | 801→800 | 3241→3236 | 161.40→161.15 | 51.702/75.796/20.189 → 46.344/69.890/18.407 | 1.386 mm / 2.828 mrad |
| PLACING | 7 online+2 cache → 2 online+7 cache | 171→171 | 715→715 | 35.30→35.30 | 12.187/9.219/5.017 → 4.813/2.923/1.577 | 0.845 mm / 2.828 mrad |
| RETREATING | 9 online → 4 online+5 cache | 165→163 | 645→640 | 31.80→31.55 | 12.248/15.641/5.812 → 5.436/6.969/2.610 | 0.874 mm / 0 mrad |

所有终端误差均在 `EXEC_TCP_POS_TOL`/`EXEC_TCP_ANG_TOL` 内；命中回放与在线
路径的命令数/步数基本一致（APPROACHING 因实测起点不同增加 19 条命令、
138 步）。**规划不是总墙钟的主要部分**：run1/run2 规划墙钟分别占 31.8% /
27.9%；若继续 P2，证据指向 TRANSFERRING 的 `verify_wall_s`（75.8→69.9 s）
与 `search_wall_s`（51.7→46.3 s）为最大热点，但本轮未做 P2 改动。P3 贝塞尔
后处理仍未触发。

### 2.3 single full_flow 失败 attempt（不作为通过证据）

同一 v005 `full_flow`、single 车队、全新路径库：run1 成功（337.2 s 仿真、
6727 步、46 次在线规划、42 条写入）；run2 在仿真 143.55 s 时 A 臂任务
`a_agv_uid2` 的 `RELEASING` 阶段失败：

```text
RELEASE_FAILED: RELEASE_CORRECTION_EXCEEDED: pos=0.0119 m ang=0.0315 rad
```

该任务之前的 `APPROACHING`、`LIFTING`、`TRANSFERRING`、`PLACING` 四段均为
在线规划（无回放），抓取接触横向偏差 11.5 mm；失败属于既有 single 车队
AGV 托盘取料波动，不是缓存命中导致。该 attempt 的 run1/run2 数据保留在
正式证据的 `failed_attempts` 中，未用作通过证据。dual 对照因此改为
§2.2。

## 3. 边界与未实施项

- **总耗时：** run1→run2 墙钟 1010→954 s，但仿真时间 285.7→292.2 s 上升；
  收益只归因于规划墙钟（-55.3 s），不声称 `full_flow` 总耗时必然降低。
- **命中率不外推：** 键含起始关节摘要和实测目标；传送带停位、AGV 托盘和
  抓取位姿变化会造成精确未命中。dual 第二次运行 15/49 次回放、34 次回退，
  不能外推到其他工件、批次或场景。
- **single 车队：** 第二次 attempt 在 A 臂 `RELEASING` 释放修正失败；失败
  任务的运动段均为在线规划，属既有托盘取料波动，不是缓存导致。该 attempt
  不作为通过证据。
- **P2/P3：** 未覆盖运动段计时已采集（见 §2.2）；P2 若实施，先查
  TRANSFERRING 的 `verify_wall_s`/`search_wall_s`，但本轮未改动。
  P3 贝塞尔后处理未触发，`TRAJECTORY_SMOOTHING_ENABLED` 保持关闭。
- **记录：** 旧版记录只读；不手工迁移或伪造记录。精确未命中时
  `CACHE_THEN_PLAN` 回退在线规划并写回新键记录，因此路径库会随实测位姿
  增长（42→72 条），这不是重复记录。
- `CACHE_ONLY` 在全阶段全启时要求每个阶段至少有一个可用变体记录（抬升会
  按笛卡尔→关节→解锁顺序尝试已有记录）；固定动作回归应显式限定
  `enabled_phases`，否则任一阶段无记录会按契约失败。
- 不做跨工件路径迁移、托盘相对变换、路径平移或局部修复；这些需要单独
  验证方案。

## 4. 复现命令

离线：

```text
python -m pytest -q
python -m pytest -q tests/test_v1_motion_path_reuse.py \
  tests/test_v1_motion_transfer_trajectory.py \
  tests/test_v1_path_reuse_options.py tests/test_v1_path_library_artifacts.py
```

实机 focused（需 CoppeliaSim 4.10 + ZMQ 23000 + 已加载 v1 工件）：

```text
FLEXIBLE_FACTORY_SIM=1 python -m pytest -q \
  tests/test_v1_stage2_arm_sim.py -k path_reuse -s
```

全阶段实机对照（dual，首次写回、第二次回放；全新路径库）：

```text
flexible-factory run --artifact v1/L5_UFLOW/v005_20261117_110924 \
  --scenario full_flow --transport-fleet dual \
  --path-reuse CACHE_THEN_PLAN \
  --path-library-root docs/implementation/runs/all_phase_library_dual_20261129 \
  --run-records off --out-dir docs/implementation/runs \
  --log docs/implementation/runs/all_phase_reuse_dual_run1.log
flexible-factory run --artifact v1/L5_UFLOW/v005_20261117_110924 \
  --scenario full_flow --transport-fleet dual \
  --path-reuse CACHE_THEN_PLAN \
  --path-library-root docs/implementation/runs/all_phase_library_dual_20261129 \
  --run-records off --out-dir docs/implementation/runs \
  --log docs/implementation/runs/all_phase_reuse_dual_run2.log
```

对比脚本（不连接仿真，读取两次运行报告）：

```text
python tools/compare_path_reuse_runs.py \
  --run1 <run1.json> --run2 <run2.json> \
  --out docs/implementation/runs/all_phase_reuse_dual_comparison.json
```

正式证据：
[`v1_all_phase_path_reuse_20261129.json`](../../evidence/simulation/v1_all_phase_path_reuse_20261129.json)
保存 focused、dual 两次运行、按阶段/按臂统计、失败 single attempt 和限制。
运行报告与路径库在 Git 忽略的 `docs/implementation/runs/`，不作为正式
证据目录内容。