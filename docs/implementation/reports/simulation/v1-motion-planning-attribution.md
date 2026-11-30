---
title: 运动规划候选归因与诊断净距复用实施报告 — P2-0 / P2-1
type: report
status: review
created: 2026-11-30
updated: 2026-11-30
scope: v1 运动规划（候选/复核归因、诊断净距复用、转运变体计时）
related:
  - ../../plans/simulation/simulation-motion-planning-performance-remaining.md
  - ../../evidence/simulation/v1_motion_planning_attribution_20261130.json
  - v1-all-phase-path-reuse.md
  - v1-simulation-code-optimization-performance.md
---

# 运动规划候选归因与诊断净距复用实施报告 — P2-0 / P2-1

本报告记录
[运动规划效率剩余工作](../../plans/simulation/simulation-motion-planning-performance-remaining.md)
P2-0 与 P2-1 的实施事实。先补齐候选、复核与转运变体归因，再按固定 A 臂
同任务对照选择并实施一个已确认的重复查询消除；未调整采样、安全容差、
碰撞判据或执行联锁。

**结论：** P2-0 的候选/复核/转运变体归因和比较工具已落地。P2-1 复用后
处理已取得的逐 waypoint 精确工作区距离供同一计划的诊断导出，消除诊断
阶段对相同构型的 `distance_margin(0.0)` 重复查询。固定 A 臂
`housing_direct_A` 同任务 A/B（基线一次、复用两次）：五状态规划墙钟
48.157→42.749/42.921 s（-11.2%/-10.9%），`TRANSFERRING`
28.079→24.797/24.922 s（-11.7%/-11.2%）；转运计划点数 130、
复核段/构型检查次数和执行命令数不变，终点误差仍在既有容差内。最终
代码复测与 dual `full_flow` 回归见 §3、§4。P2-2 静态候选重排与 P2-3
IK 缓存未获数据支持；P2-4 执行/等待与 P3 仍为候选。

## 1. 实施内容

### 1.1 P2-0：可归因字段

| 位置 | 新增/调整 |
|---|---|
| `MotionPlan.timings` | 保留 `search_wall_s`/`verify_wall_s`/`postprocess_wall_s`，新增 `diagnostics_wall_s`；诊断导出单独计时，不并入前三段 |
| `MotionPlan.attempts` | 每个候选记录 `wall_s`、搜索/后处理/复核/诊断耗时、`verify_runs`、恢复原因 `recovered`，以及搜索/后处理/复核/总体的 `work` 增量 |
| `PlanBudget.work_dict()` | 在 IK/碰撞/净距计数之外增加 `fk_queries`/`fk_wall_s`、`link_queries`/`link_wall_s`；仍只用于诊断 |
| `MotionPlan.transfer_variants` | 每个转运变体记录 `wall_s`、`plan_wall_s`、`horizontal_wall_s`、规划来源、`timings` 和 `work` |
| `MotionUnitController._run_motion()` | 失败计划报告补充 `strategy`、`transfer_path` 和 `transfer_variants`，不丢被拒候选成本 |
| `tools/compare_path_reuse_runs.py` | 按状态/臂/阶段/变体/规划来源聚合耗时与工作量；输出最昂贵成功/失败候选；`--top` 控制条数；旧报告缺字段按 0/空处理 |

计时口径：`MotionPlan.wall_s` 仍覆盖规划入口到诊断导出结束；三段 timings
只覆盖搜索/复核/后处理，`diagnostics_wall_s` 单独列示。`attempts[*].wall_s`
是候选级墙钟；其搜索/后处理/复核/诊断字段之和与候选墙钟对齐，不再用
总墙钟减三段猜测差额。

### 1.2 P2-1：诊断净距复用

`LocalPlanner._finalize_plan_metrics()` 原本按段调用
`collisions.distance_margin(0.0)` 取得逐点精确工作区距离；诊断模块
`build_plan_trace()` 随后对同一批 waypoint 再次调用相同查询。场景在同一次
规划内静止，两次查询结果相同。

本轮改为：

1. `_finalize_plan_metrics()` 对 `plan.waypoints` 每个点查询一次精确工作区
   距离，返回规划局部的 `clearances` 列表；段指标用对应切片取最小值。
2. `_postprocess_timed()` 把 `clearances` 与压缩/平滑、耗时、工作量一起
   返回；路径恢复后的重算也返回当前最终路径的 `clearances`。
3. `build_plan_trace(..., workcell_distances=clearances)` 直接使用这些值；
   仅当某项缺失或为 `None` 时才回退到实时查询。载荷距离、TCP 与载荷
   位姿仍按诊断职责读取。
4. `clearances` 只在一次规划调用内持有，不写入 `MotionPlan`、报告或
   路径库，不跨计划复用；`end_plan()` 后不保留检查结论，执行期仍由原
   执行器逐点复核。

该改动不移除任何安全检查，不改变距离阈值、采样密度、路径压缩或平滑
语义，也不新增跨运行缓存。

## 2. 代码接入点

| 文件 | 改动 |
|---|---|
| `simulation/motion/plan_types.py` | `PlanBudget` 增加 FK/连杆查询计数与耗时；`work_dict()` 输出新字段 |
| `simulation/motion/plan_checks.py` | `tcp_at()`、`check()` 分别记录 TCP FK 与关键连杆读取耗时 |
| `simulation/motion/plan_search.py` | 候选归因、诊断计时、逐点净距一次计算与诊断复用 |
| `simulation/motion/diagnostics.py` | `build_plan_trace()` 可选复用后处理净距，缺失时回退实时查询 |
| `simulation/motion/path_reuse.py` | 回放 timings 增加 `diagnostics_wall_s=0.0` |
| `simulation/unit_controller_motion.py` | 转运变体墙钟/水平复核计时/工作量；失败报告保留变体 |
| `tools/compare_path_reuse_runs.py` | 多维聚合与候选排序 |
| `tests/test_v1_motion_path_planning.py`、`tests/test_v1_motion_transfer_trajectory.py`、`tests/test_v1_compare_path_reuse_tool.py` | 归因字段、净距复用、比较工具用例 |
| `tests/test_v1_stage2_arm_sim.py` | focused 归因用例（需 `FLEXIBLE_FACTORY_SIM=1`） |

## 3. Focused A/B

### 3.1 输入与缓存条件

- 工件：`v1/L5_UFLOW/v005_20261117_110924`；场景：`full_flow` 工件、
  A 臂、`housing_direct_A`（输送带取料 → A 交接台）；故障：无。
- 在线规划：focused harness 不注入 `PathReusePolicy`，等价于路径复用
  `off`；`PlanBudget` 的单次规划构型检查缓存保持启用。基线/复用使用同一
  任务、同一会话流程和同一规划参数。
- 命令：
  `FLEXIBLE_FACTORY_SIM=1 python -m pytest -q
  tests/test_v1_stage2_arm_sim.py -k attribution -s`。
- 抓取位姿由停带实测，跨会话可能有毫米级差异；因此本对照是同任务
  focused A/B，不冒充完全相同的单段算法输入。改动本身只移除后处理与
  诊断之间的重复净距查询，不改变候选搜索、路径或安全检查，耗时归因由
  净距查询数和诊断墙钟直接支持。

### 3.2 规划耗时

基线（改动前）一次；复用（改动后）首次运行如下，最终代码复测见 §3.5。
表内为规划墙钟（s）：

| 状态 | 基线 | 复用 | 变化 | 三段+诊断（复用） |
|---|---:|---:|---:|---|
| `APPROACHING` | 4.703 | 4.422 | -0.281 | 1.859 / 0.860 / 1.609 / 0.094 |
| `LIFTING` | 2.078 | 1.843 | -0.235 | 0.797 / 0.453 / 0.500 / 0.093 |
| `TRANSFERRING` | 28.079 | 24.797 | -3.282 | 9.906 / 4.422 / 8.734 / 1.735 |
| `PLACING` | 4.625 | 4.078 | -0.547 | 1.844 / 0.938 / 1.031 / 0.265 |
| `RETREATING` | 8.672 | 7.609 | -1.063 | 3.141 / 1.531 / 2.640 / 0.297 |
| 合计 | 48.157 | 42.749 | -5.408 | — |

三段+诊断按“搜索 / 后处理 / 复核 / 诊断”列示。基线未单独诊断计时，
其规划墙钟与三段 timings 的差额为 0.453 / 0.265 / 4.860 / 0.796 /
1.328 s；复用后诊断实测 0.094 / 0.093 / 1.735 / 0.265 / 0.297 s。差额
下降 5.218 s，与规划墙钟合计下降 5.408 s 基本一致；最终复测的诊断差额
下降 5.297 s，对应合计下降 5.236 s。

逐点净距查询数：`APPROACHING` 14→13、`LIFTING` 7→7、
`TRANSFERRING` 130→129、`PLACING` 21→21、`RETREATING` 42→42。段边界
重复查询被一次全路径计算取代；诊断不再产生第二次逐点查询。

### 3.3 转运候选与执行

| 变体 | 基线状态 / 墙钟 | 复用状态 / 墙钟 |
|---|---|---|
| `horizontal_direct` | `IK_FAILED` / 3.453 s（规划 3.453 s） | `IK_FAILED` / 3.453 s（规划 3.453 s） |
| `horizontal_detour_+0.30` | `DIRECT_OK` / 28.969 s（规划 28.079 + 水平复核 0.890） | `DIRECT_OK` / 25.672 s（规划 24.797 + 水平复核 0.875） |

执行面（基线→复用）：五状态命令数 19/6/128/20/41 不变；
`TRANSFERRING` 步数 497→500、仿真时长 24.75→24.90 s（执行时钟采样波动），
其余状态步数/仿真时长一致。终点误差仍在 `EXEC_TCP_POS_TOL` /
`EXEC_TCP_ANG_TOL` 内：`APPROACHING` 0.415→0.417 mm，
`TRANSFERRING` 1.254→1.272 mm（角度 1.855→0.221 mrad），
`PLACING` 0.845 mm 不变，`RETREATING` 0.133 mm。安全锁存均未触发，
任务均 `DONE`。

### 3.4 复核与重复检查评估

- 复用后五个成功候选的 `verify_runs` 均为 1，`recovered` 为空：压缩/平滑
  未触发“恢复后重新复核”，不存在整路径重复复核。
- `TRANSFERRING` 最终复核：128 次段检查、134 次构型查询、128 次检查缓存
  命中（整次规划 264/274/262），与基线一致；缓存命中发生在相邻段共享
  端点和粗筛/复核重叠构型，属于已有 `PlanBudget` 检查缓存的预期复用。
- IK 调用数 16/10/136/25/45，合计 232 次、3.70 s，与笛卡尔层数和候选
  数一致；未观察到同一固定目标/seed 的重复求解。
- 因此 P2-1 不再新增检查缓存或 IK 缓存；本轮唯一改动是已确认的诊断净距
  重复查询。

<!-- FINAL_REPEAT -->

### 3.5 最终代码复测

`clearances` 的持有位置从计划对象改为规划局部变量后（不改变查询、路径或
判定），用同一 focused 命令再次运行同一任务：

| 状态 | 复用首次 | 最终复测 | 变化 |
|---|---:|---:|---:|
| `APPROACHING` | 4.422 | 4.390 | -0.032 |
| `LIFTING` | 1.843 | 1.875 | +0.032 |
| `TRANSFERRING` | 24.797 | 24.922 | +0.125 |
| `PLACING` | 4.078 | 4.031 | -0.047 |
| `RETREATING` | 7.609 | 7.703 | +0.094 |
| 合计 | 42.749 | 42.921 | +0.172 |

最终复测相对基线的合计变化为 -5.236 s（-10.9%），`TRANSFERRING`
-3.157 s（-11.2%）；两次复用合计 42.749/42.921 s，转运动作
24.797/24.922 s，差异属于会话噪声。诊断墙钟 0.109 / 0.093 / 1.672 /
0.250 / 0.281 s（合计 2.405 s）；逐点净距查询数仍为
13/7/129/21/42，构型查询/命中/IK 调用数与首次复用完全一致。
执行命令数 19/6/128/20/41 不变，`TRANSFERRING` 步数 496、
仿真时长 24.70 s；最小净距 0.01465 m；终点误差最大
1.202 mm / 1.354 mrad，均在 `EXEC_TCP_POS_TOL`/`EXEC_TCP_ANG_TOL`
（10 mm / 50 mrad）内。任务 `DONE`，未触发安全锁存；证据 JSON 同时
保存逐段 `q_start/q_end`、目标位姿和锁定关节，便于复核输入。

## 4. Dual `full_flow` 回归

### 4.1 输入与缓存条件

- 工件：`v1/L5_UFLOW/v005_20261117_110924`；场景：`full_flow`；车队：
  `dual`；批次：default（`RAW_A/RAW_B/RAW_D` = 1/1/1）；故障：无。
- 路径复用：`CACHE_THEN_PLAN`；路径库为本次全新根目录
  `docs/implementation/runs/motion_attribution_library_dual_20261130`；
  `--run-records off`。同次运行内的回放命中不归因于 P2 算法。
- 该运行是改动后的端到端回归，不是 dual 层面的受控 A/B；不把其总墙钟
  与改动前 dual 运行直接相减作为 P2 收益。

### 4.2 结果

### 4.2 结果

- 验收：`all_ok=true`、`tasks_done=true`、order `SUCCEEDED`、
  `final_count=1`；`aborted`/`frozen`/`any_safety_latch` 均为 false，
  资源已释放。
- 规模与缓存：墙钟 1218 s、仿真 292.95 s、场景 steps 5842；路径复用
  lookup 49、replay 3（同次运行内 PLACING 2、TRANSFERRING 1）、
  fallback 46、planner_calls 46、写入 42、`plan_failed` 4、
  `review_rejected` 0、`record_count_after` 42。
- 按状态（`plan_wall_s` / 搜索 / 后处理 / 复核 / 诊断，s；工作计数）：

| 状态 | 运动数（online/cache） | 规划墙钟 | 搜索 | 后处理 | 复核 | 诊断 | 构型查询/命中 | IK 调用 | 净距查询 |
|---|---|---:|---:|---:|---:|---:|---|---:|---:|
| `APPROACHING` | 9 / 0 | 46.532 | 17.158 | 6.513 | 21.987 | 0.874 | 1170 / 234 | 145 | 114 |
| `LIFTING` | 9 / 0 | 32.079 | 13.266 | 6.765 | 10.173 | 1.875 | 341 / 285 | 166 | 137 |
| `TRANSFERRING` | 8 / 1 | 161.906 | 62.358 | 27.218 | 61.767 | 10.563 | 1789 / 1564 | 810 | 774 |
| `PLACING` | 7 / 2 | 31.578 | 14.843 | 6.906 | 7.672 | 2.125 | 373 / 355 | 198 | 151 |
| `RETREATING` | 9 / 0 | 36.515 | 14.717 | 7.844 | 12.766 | 1.188 | 424 / 354 | 200 | 172 |

  五状态规划墙钟合计 308.61 s，其中诊断 16.625 s；`path_reuse` 汇总的
  在线 planner 墙钟 323.156 s 与运动报告口径不同，不相互替代。
- 转运候选（同次运行）：

| 臂 | 直线结果 / 墙钟 | 接受变体 / 规划墙钟 | 水平复核 |
|---|---|---|---:|
| A | `IK_FAILED` / 3.453 s | `horizontal_detour_+0.30` / 25.672 s | 0.969 s |
| D | `IK_FAILED` / 3.734 s | `horizontal_detour_+0.30` / 26.297 s | 0.968 s |
| C | `IK_FAILED` / 3.766 s | `horizontal_detour_+0.30` / 28.672 s | 1.000 s |
| C | `GOAL_CONFIG_INVALID` / 3.578 s | `horizontal_detour_+0.30` / 27.734 s | 0.938 s |
| A | 直接成功 | `horizontal_direct` / 14.797 s | 0.531 s |
| B | 直接成功 | `horizontal_direct` / 25.265 s | 0.875 s |
| E | 直接成功 | `horizontal_direct` / 6.156 s | 0.187 s |
| E | 直接成功 | `horizontal_direct` / 7.313 s | 0.234 s |
| E | 缓存回放 | `horizontal_direct` / 0.000 s | 0.235 s |

- 安全/质量：所有段最小工作区距离 0.01465 m（55 个段记录），与既有
  全阶段运行的最小值一致；最大 TCP 终点误差 1.486 mm / 3.787 mrad，
  在 10 mm / 50 mrad 容差内。
- 该次墙钟 1218 s 高于归档 dual 运行（954–1010 s），但本机启动/会话
  负载不同、且改动只影响规划内部查询；不将墙钟差异归因于 P2-1，也不
  以 dual 墙钟替代 focused A/B 的收益结论。

## 5. 分支判定

- **P2-1 后续：** 现有检查缓存已覆盖重复构型检查，诊断净距复用移除了
  已确认的重复查询；未发现新的整路径/整段重复复核。本分支结束。
- **P2-2：** 直线变体失败成本 3.453 s（约占接受变体总墙钟 11.9%→13.5%）；
  归档 dual 两次运行中直线上/绕行结果稳定但动作相关：A 首个动作、C、D
  需要绕行，B/E 与 A 第二个动作直线直接成功。静态改为绕行优先会损害
  直接成功动作，本轮不调整候选顺序。
- **P2-3：** 固定 A 臂 IK 调用与层数一致，未观察到重复求解；不新增 IK
  缓存。
- **P2-4：** 固定 A 臂最终复测驱动墙钟 152.490 s，五状态规划墙钟
  42.921 s（28.1%），仿真时间 47.95 s；执行/等待仍是主要部分。若产品
  目标是总运行时长，下一分支应选择 P2-4 拆分执行与等待。
- **P3：** 未采集到满足进入条件的关节方向反复或加速度/jerk 峰值证据；
  `TRAJECTORY_SMOOTHING_ENABLED` 保持关闭，不开展贝塞尔后处理。

## 6. 测试与验证

- 全量离线：`python -m pytest -q` → **940 passed / 9 skipped**（2026-11-30，
  本机 Windows；跳过项为需要 `FLEXIBLE_FACTORY_SIM=1` 的实机用例）。
- focused：同一命令三次运行（基线一次、复用两次）均 `DONE`、无安全
  锁存；最终代码复测数值见 §3.5。dual `full_flow` 结果见 §4。
- 新增/调整：
  - `tests/test_v1_motion_path_planning.py`：候选/复核/诊断归因字段、
    诊断净距复用（提供净距时不再查询、缺失时回退）。
  - `tests/test_v1_motion_transfer_trajectory.py`：转运变体墙钟、水平复核
    耗时与规划工作量字段。
  - `tests/test_v1_compare_path_reuse_tool.py`：按臂/阶段/变体/来源聚合、
    成功/失败候选排序、旧报告缺字段兼容。
  - `tests/test_v1_stage2_arm_sim.py -k attribution`：focused 在线单任务
    归因字段与转运变体计时。
- 版本/契约：未修改 `config_motion.py` 常量、`config_digest()`/
  `layout_digest()`、场景工件、路径记录/策略版本或产品版本；新增字段只
  进入运行报告/证据，不进入路径键或安全判定。

## 7. 边界与未实施项

- Focused A/B 只覆盖 A 臂 `housing_direct_A`；不外推到其他工件、臂或
  批次。抓取位姿由停带实测，跨会话差异不作为严格单段输入证明。
- 诊断复用只影响同一次静止规划内已取得的净距数据；路径变化、上下文或
  检查选项变化仍重新检查，执行期继续按真实构型复核。
- 未新增 IK 缓存、未调整失败候选顺序、未启用贝塞尔平滑；P2-2/P2-3/P2-4/P3
  的结论只对应本轮证据。
- dual `full_flow` 使用全新路径库，同次运行内的回放不属于 P2 算法收益；
  不把回放命中率外推到其他工件或批次。
- 未做 dual 层面的 P2-1 A/B；dual 是改动后的端到端回归，不是受控性能
  基线。
- dual 回归在净距复用算法上执行；其后仅把净距列表从计划对象改为规划
  局部变量（同一查询、路径与判定），最终代码由同一 focused 复测和全量
  离线测试覆盖，未重跑 dual。

## 8. 复现命令

离线：

```text
python -m pytest -q
python -m pytest -q tests/test_v1_motion_path_planning.py \
  tests/test_v1_motion_transfer_trajectory.py \
  tests/test_v1_compare_path_reuse_tool.py
```

focused（需 CoppeliaSim 4.10 + ZMQ 23000 + 已加载 v1 工件）：

```text
FLEXIBLE_FACTORY_SIM=1 python -m pytest -q \
  tests/test_v1_stage2_arm_sim.py -k attribution -s
```

dual `full_flow`（全新路径库、默认缓存模式）：

```text
flexible-factory run --artifact v1/L5_UFLOW/v005_20261117_110924 \
  --scenario full_flow --transport-fleet dual \
  --path-reuse CACHE_THEN_PLAN \
  --path-library-root docs/implementation/runs/motion_attribution_library_dual_20261130 \
  --run-records off --out-dir docs/implementation/runs \
  --log docs/implementation/runs/motion_attribution_dual_20261130.log
```

报告对比（不连接仿真）：

```text
python tools/compare_path_reuse_runs.py \
  --run1 <baseline.json> --run2 <after.json> \
  --out docs/implementation/runs/attribution_comparison.json
```

正式证据：
[`v1_motion_planning_attribution_20261130.json`](../../evidence/simulation/v1_motion_planning_attribution_20261130.json)
保存 focused 基线/复用、dual 回归、按状态/臂/变体聚合和归档转运候选
模式；原始运行报告与路径库在 Git 忽略的 `docs/implementation/runs/`。