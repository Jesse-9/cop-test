---
title: 仿真模块代码优化实施报告 — P3 5.3 规划检查复用
type: report
status: review
created: 2026-11-29
updated: 2026-11-29
scope: src/flexible_factory/simulation/motion 规划性能
related:
  - ../../archive-plans/simulation/simulation-code-optimization-remaining.md
  - ../../reports/simulation/v1-simulation-code-optimization.md
  - ../../reports/simulation/v1-all-phase-path-reuse.md
  - ../../evidence/simulation/v1_planning_check_cache_20261129.json
---

# 仿真模块代码优化实施报告：P3 5.3 规划检查复用

本报告记录
[仿真模块代码优化剩余工作](../../archive-plans/simulation/simulation-code-optimization-remaining.md)
P3 5.3 的实施结果。先复用现有 `MotionPlan.timings` 采集固定动作基线，
再只针对证据显示的重复构型检查做单因素优化；未调整采样、安全容差、
碰撞判据或执行联锁。

**结论：**固定 A 臂 `PLACING:place` 段在线规划中，95 次构型碰撞查询有
44 次是同一规划内完全相同的构型/上下文/检查选项。按单次规划缓存这些
结果后，碰撞查询耗时均值下降 47.2%，规划墙钟 5.016→
4.218/4.454/4.250 s（均值 -14.1%）；规划路径、执行步数/命令数、终点
误差和最小净距不变。未运行 `full_flow`，不将其外推为全流程或全阶段提速。

## 1. 基线

`MotionPlan.timings` 已提供 `search_wall_s`、`verify_wall_s`、
`postprocess_wall_s`。本轮在 `PlanBudget.work_dict()` 增加只读计数与
计时：IK 调用/种子/候选数、配置碰撞查询数、重复查询命中数、路径段检查
数、净距查询数与各段耗时；`MotionPlan.work` 随计划摘要输出，不参与任何
规划或安全判定。

固定动作：`v1/L5_UFLOW/v005_20261117_110924`、A 臂、
`housing_direct_A`、`PLACING:place`、`PLAN_ONLY` 在线规划。基线
（2026-11-29 12:39）：

| 指标 | 值 |
|---|---:|
| 规划墙钟 | 5.016 s |
| `search_wall_s` / `verify_wall_s` / `postprocess_wall_s` | 1.891 / 1.515 / 0.875 s |
| IK 调用 / IK 耗时 | 25 / 0.343 s |
| 构型碰撞查询 / 耗时 | 95 / 1.592 s |
| 净距查询 / 耗时 | 21 / 0.499 s |
| 路径段检查 | 45 |

碰撞查询是规划内最大可归因子项；IK 调用数与候选数一致，没有重复求解
证据，因此不做 IK 缓存。净距查询属于后处理诊断，保留逐 waypoint 精度。

## 2. 单因素优化：规划内构型检查复用

`ConfigurationChecker.check()` 在边界、分支和上下文语义完全一致时，
碰撞/接触/净距结果只取决于当前构型；同一规划内场景静止，不随时钟变化。
本轮在该入口增加按 [PlanBudget](../../../../src/flexible_factory/simulation/motion/plan_types.py)
生命周期管理的检查缓存：

- 键包含关节值、影响检查的 `MotionContext` 字段、解析后的接触/终点标志
  及 `fast`/`screen`/`collect_links`/`check_self`/`allow_load_contact`；
- 只缓存完成碰撞查询后的 `ConfigCheck`；`QUERY_UNKNOWN` 和异常不缓存；
- `PlanBudget.begin_plan()` 清空缓存并启用，`end_plan()` 立即禁用并清空，
  防止执行期复用规划时的碰撞结果；
- 规划结束仍执行原检查序列，缓存只跳过同一规划内完全相同的重复查询。

实现落点：
[plan_types.py](../../../../src/flexible_factory/simulation/motion/plan_types.py)（工作计数与缓存生命周期）、
[plan_checks.py](../../../../src/flexible_factory/simulation/motion/plan_checks.py)（缓存键与命中）、
[plan_search.py](../../../../src/flexible_factory/simulation/motion/plan_search.py)（IK/净距计时与 `plan.work`）。

## 3. 结果

同一场景、任务、起点/目标、路径库键和 `PLAN_ONLY` 设置，优化后三次运行：

| 指标 | 基线 | cache run1 | cache run2 | cache run3（最终代码） |
|---|---:|---:|---:|---:|
| 规划墙钟 (s) | 5.016 | 4.218 | 4.454 | 4.250 |
| search / verify / postprocess (s) | 1.891 / 1.515 / 0.875 | 1.687 / 0.922 / 0.875 | 1.719 / 1.000 / 0.891 | 1.703 / 0.922 / 0.860 |
| IK 调用 / 耗时 (s) | 25 / 0.343 | 25 / 0.357 | 25 / 0.358 | 25 / 0.330 |
| 构型碰撞查询 / 耗时 (s) | 95 / 1.592 | 51 / 0.753 | 51 / 0.935 | 51 / 0.832 |
| 重复查询命中 | 0 | 44 | 44 | 44 |
| 净距查询 / 耗时 (s) | 21 / 0.499 | 21 / 0.484 | 21 / 0.471 | 21 / 0.468 |
| 规划 `tv_total` / `max_step` | 1.191165 / 0.142306 | 同左 | 同左 | 同左 |
| 执行 steps / commands / sim (s) | 81 / 20 / 4.0 | 同左 | 同左 | 同左 |
| 最小净距 / 载荷距离 (m) | 0.01465 / 0.0 | 同左 | 同左 | 同左 |
| 终点误差 pos / ang | 0.000845 m / 0.001370 rad | 0.000845 m / 0.001368 rad | 0.000845 m / 0.001370 rad | 0.000845 m / 0.001368 rad |

规划墙钟均值下降 0.709 s（-14.1%），碰撞查询耗时均值下降 0.752 s
（-47.2%）；`postprocess_wall_s` 基本不变。`samples/configs` 是原有预算
快照（成功计划在最终复核前写入），51→27；`work.config_checks` 为包含
最终复核的总碰撞查询数 51，重复命中单独记录在 `work.check_hits`（44）。
`CACHE_ONLY` 回放仍为 `planner_calls=0`、0.016 s，命令数/步数/终点误差
与在线规划一致。

正式证据：
[v1_planning_check_cache_20261129.json](../../evidence/simulation/v1_planning_check_cache_20261129.json)。

## 4. 测试与边界

- `tests/test_v1_motion_path_planning.py` 新增检查缓存复用、上下文差异
  不复用、规划后禁用缓存及 `PlanBudget` 工作计数用例。
- 全量离线：`python -m pytest -q` → **919 passed / 8 skipped**。
- focused：`FLEXIBLE_FACTORY_SIM=1 python -m pytest -q
  tests/test_v1_stage2_arm_sim.py -k path_reuse -s` 基线 1 次、优化后
  3 次均通过；8 个跳过项为需要 `FLEXIBLE_FACTORY_SIM=1` 的其他实机用例。
- 只覆盖固定 A 臂 `PLACING:place` 段；未做 IK 缓存、未改采样/容差/
  碰撞判据、未声称 `full_flow` 总耗时下降。
- `config_digest()`、`layout_digest()`、控制器 ID、场景工件、路径库
  记录版本和 `sim.step()` 所有权未变。