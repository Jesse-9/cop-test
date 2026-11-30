---
title: 运动规划效率剩余工作 — P2 热点与 P3 贝塞尔
type: plan
status: proposed
created: 2026-11-24
updated: 2026-11-30
scope: v1 运动规划 / P2 热点选择 / P3 可选后处理
related:
  - ../../reports/simulation/v1-all-phase-path-reuse.md
  - ../../reports/simulation/v1-motion-planning-performance.md
  - ../../reports/simulation/v1-all-arm-path-reuse.md
  - ../../reports/simulation/v1-motion-planning-attribution.md
  - ../../evidence/simulation/v1_motion_planning_attribution_20261130.json
  - ../../archive-plans/simulation/simulation-motion-planning-performance-remaining.md
  - ../../archive-plans/simulation/simulation-motion-planning-performance.md
  - ../../archive-plans/simulation/v1-all-arm-path-reuse-extension.md
---

# 运动规划效率剩余工作 — P2 热点与 P3 贝塞尔

全阶段路径缓存、阶段复核后写回、默认 `CACHE_THEN_PLAN`、离线/实机对照和
未覆盖运动段计时已完成，见
[全阶段路径复用报告](../../reports/simulation/v1-all-phase-path-reuse.md)
和[正式证据](../../evidence/simulation/v1_all_phase_path_reuse_20261129.json)。
原规划全文已归档到
[运动规划效率剩余工作（归档）](../../archive-plans/simulation/simulation-motion-planning-performance-remaining.md)。
本文件细化剩余 P2/P3 的实施顺序、代码接入点、对照方法与交付条件。
P2-0 候选/复核归因与 P2-1 诊断净距复用已于 2026-11-30 实施，见
[实施报告](../../reports/simulation/v1-motion-planning-attribution.md)和
[正式证据](../../evidence/simulation/v1_motion_planning_attribution_20261130.json)；
P2-2/P2-3 经本轮数据未触发改动，P2-4 与 P3 仍为候选。

## 已采集的计时结论

- dual `full_flow` 两次运行：规划墙钟 321.1→265.8 s，命中回放 49 次查找中
  15 次；总墙钟 1010→954 s，但仿真时间 285.7→292.2 s 未下降。
- 规划墙钟约占总墙钟 31.8%（run1）/27.9%（run2）；执行与仿真等待仍是
  主要部分。
- 规划内部按状态汇总（run1→run2）：
  `TRANSFERRING` search 51.7→46.3 s、verify 75.8→69.9 s；
  `APPROACHING` verify 17.3→18.3 s；其余状态 verify 均低于 16 s。
- 缓存对固定起点/目标的 `PLACING`、`RETREATING` 命中较高
  （run2 7/9、5/9）；`APPROACHING`、`LIFTING` 因实测抓取位姿/起点变化
  全部回退；不把该命中率外推到其他场景。

## 1. P2：按计时证据选择热点

**现状：** P2-0 归因与 P2-1 诊断净距复用已实施（2026-11-30）；现有单次
规划检查缓存继续复用。固定 A 臂 A/B 显示五个状态规划墙钟合计
48.16→42.75/42.92 s（两次复用），其中 `TRANSFERRING`
28.08→24.80/24.92 s，转运计划点数、复核检查数/执行命令不变；dual
`full_flow` 回归 `SUCCEEDED`、无安全锁存、最小净距 0.01465 m。本轮未
发现需要静态重排转运候选或新增 IK 缓存的证据；P2-4 执行/等待调查和
P3 仍按进入条件保留。

### 1.1 当前代码接入点

| 责任 | 当前文件/接口 | 后续工作落点 |
|---|---|---|
| 在线规划与候选策略 | `simulation/motion/plan_search.py`：`LocalPlanner.plan()`、`_strategies()`、`_attempt()`、`solve_pose()` | 分离候选耗时，必要时调整允许范围内的候选顺序 |
| 最终复核 | 同文件：`_verify_plan()` | 判断是否存在对完全相同路径和上下文的重复工作 |
| 构型检查与单次规划缓存 | `simulation/motion/plan_checks.py`：`ConfigurationChecker.check()/check_segment()`；`simulation/motion/plan_types.py`：`PlanBudget.begin_plan()/end_plan()/work_dict()` | 复用现有检查缓存，补充定位所需统计 |
| 压缩与平滑 | `simulation/motion/plan_postprocess.py`：`compact_plan_waypoints()`、`smooth_plan_waypoints()` | 识别压缩失败恢复导致的复核；现有平滑是三点平滑，并非贝塞尔 |
| 转运变体与阶段复核 | `simulation/unit_controller_motion.py`：`_plan_transfer()`、`_transfer_goal_variants()`、`horizontal_transfer_check()`；`simulation/unit_controller.py` 的变体覆盖 | 分别统计水平直线/绕行的尝试及失败成本 |
| 完整路径缓存 | `simulation/motion/path_reuse.py`：`plan()/commit()/reject()`；控制器 `_plan_with_reuse()`、`_commit_path()` | 保持阶段接受后写回，区分在线规划与回放收益 |
| 执行与指标 | `simulation/motion/trajectory.py`：`JointStreamExecutor.next_command()/execution_metrics()`；`simulation/motion/metrics.py`：`motion_profile()` | 读取实测命令、等待、执行时间及运动曲线指标 |
| 离线报告对比 | `tools/compare_path_reuse_runs.py` | 在现有比较工具内扩展需要的字段，不另建性能平台 |

路径均相对 `src/flexible_factory/`，工具文件除外。上述优化主要属于
`H-simulation`；CLI/API、订单 DAG 和 `RunCoordinator` 继续负责已有运行接线，
不承接候选搜索或检查缓存逻辑。

### 1.2 P2-0：建立可以归因的对照（已实施 2026-11-30）

1. **固定对象与输入。** 以现有已通过的 v005、dual `full_flow`、default 批次
   为端到端回归基线；从报告中选取一个耗时高且能重复恢复起点的转运动作做
   focused 对照。记录工件 ID、臂、阶段/变体、起始关节、目标序列、载荷、
   关节锁定选项、故障设置和代码版本。基线/改动版使用相同实测运动输入；
   仅订单、批次相同而抓取位姿不同的运行不能当作严格的单段算法对照。
2. **固定缓存条件。** 测在线 planner 用显式 `--path-reuse off` 或 focused
   直接调用 planner；这不会关闭 `PlanBudget` 的单次规划内构型检查缓存。
   测默认运行模式则给基线/改动版各使用一份相同初始内容的独立路径库，
   各自写回。分别报告 online/cache 数量；不把第二次运行自然增加的命中
   计为 P2 算法收益，也不要求生产默认改回 `off`。
3. **补足候选与复核归因。** 目前 `MotionPlan.timings` 只有 search/verify/
   postprocess 汇总，`attempts` 主要记录 strategy/status/message。
   在现有 `attempts` 中补候选耗时、复核次数及恢复原因；转运外层
   `transfer_variants` 保留每个变体的墙钟和状态。继续使用
   `PlanBudget.work_dict()` 的 IK、构型检查、缓存命中、段检查、碰撞和净距
   查询统计，必要时用阶段前后的计数差区分搜索与最终复核，不逐 tick 写日志。
4. **统一时间口径。** `MotionPlan.wall_s` 包含最终诊断导出，而现有三段
   timings 不包含全部诊断与收尾。只有发现差额显著时才补诊断计时；保留
   三段原字段，额外计时单独列示。IK/碰撞/净距耗时是所属阶段的内部开销，
   不再与三段耗时相加。控制器的水平复核、多个转运候选耗时也分别列示，
   避免只看最终接受计划而遗漏失败候选。
5. **生成第一份诊断结论。** 扩展现有比较脚本，输出按臂/状态/变体/规划来源
   的耗时与工作量，并标出最昂贵的成功、失败候选。先各做一组单段 A/B；
   仅在输入恢复与结果可比时追加少量重复，报告次数、范围和中位数。
   最终选择 P2-1、P2-2、P2-3 或转向执行耗时调查，并写明对应证据。

**交付：** 一份 focused 对照输入说明和计时摘要；原始报告留在
`docs/implementation/runs/`。本步只测量，不调整算法、采样密度或预算。

**实施结果：** `attempts` 记录搜索/后处理/复核/诊断耗时、`verify_runs`、
恢复原因和分阶段 `work`；`transfer_variants` 记录变体墙钟、水平复核
耗时、规划耗时与工作量；比较工具按状态/臂/阶段/变体/来源聚合并输出
最昂贵成功/失败候选。固定 A 臂基线显示 `TRANSFERRING` 规划墙钟与三段
timings 的差额为 4.86 s，主要由诊断导出构成，且与后处理的精确净距查询
重复，转入 P2-1。

### 1.3 P2-1：减少已证明重复的检查工作（第一优先级，已实施 2026-11-30）

1. **核对现有复核链。** 按 `_attempt()` 粗筛 → 压缩/平滑 → `_verify_plan()`
   → 转运水平复核 → 执行期 `check_segment()` 逐层确认各自检查的语义。
   当前压缩默认开启、三点平滑默认关闭；最终复核失败后恢复压缩/平滑前
   的路径并重新复核是不同路径的检查，不能直接判为重复。
2. **先评估已有缓存。** `ConfigurationChecker.check()` 已按构型、上下文和
   检查选项精确缓存完整构型检查，缓存由一次 `PlanBudget` 管理。统计
   `check_hits/config_checks/segment_checks`，区分缓存命中后仍需设置影子构型、
   重复 FK/净距查询，以及确实未复用的检查。不能把所有段检查次数等同于
   重复碰撞查询，也不新增另一套跨运行检查缓存。
3. **只修改确认的重复点。** 若同一路径、相同上下文和相同检查选项在静止的
   一次规划内被完整复核多次，优先移除重复调用；若成本来自相同 FK/诊断
   查询，则在该次处理范围复用已取得的数据。粗筛和最终复核的采样与选项
   不同，阶段水平约束和碰撞约束也不同，仍分别保留。
4. **保持生命周期。** 路径变化、上下文或检查选项变化必须重新检查；
   `end_plan()` 后不保留检查结论，执行器继续按真实构型与当前环境复核。
   完整路径缓存仍只保存数值路径，不保存安全检查已通过的永久结论。
5. **对照与退出。** 使用同一转运输入比较最终复核墙钟、实际查询数、路径
   waypoint、终点误差和净距；应能指出减少的是哪一类重复调用。没有确认
   重复或收益小于本次观测波动时，本分支结束，不为完成 P2 强行改实现。

**实施结果：** 现有 `ConfigurationChecker` 检查缓存已覆盖同规划重复构型
检查；所有成功候选 `verify_runs=1`，未发现恢复重跑。新增改动仅复用后
处理已取得的逐 waypoint 精确工作区距离供诊断导出：`TRANSFERRING` 净距
查询 130→129、规划墙钟与三段 timings 差额 4.86 s 降至诊断实测
1.67–1.74 s，规划墙钟 28.08→24.80/24.92 s；其余四状态规划墙钟合计
20.08→17.95/18.00 s。未新增跨运行检查缓存，未改采样/容差/联锁；dual
`full_flow` 回归 `SUCCEEDED`、`final_count=1`、无安全锁存，最小净距
0.01465 m。

### 1.4 P2-2：减少失败候选的搜索成本（按归因启用）

1. **区分两层候选。** `LocalPlanner._strategies()` 管理 direct/HOME/高度/
   yaw 等策略；`MotionUnitController._plan_transfer()` 管理水平直线/绕行
   变体。转运调用显式使用 `direct_only=True`，因此调整 HOME 等内部策略
   不会优化该转运热点。先从 `attempts` 和 `transfer_variants` 判断成本
   实际发生在哪层。
2. **找出稳定失败模式。** 汇总同一动作下候选的尝试顺序、失败原因、耗时和
   最终成功变体；确认失败来自稳定规划条件，而非某次起点或载荷变化。
   不按某条失败运行直接跳过所有直线尝试。
3. **实施一个局部调整。** 对允许重排的自由空间策略，可在 planner 侧优先
   尝试已证实有效的策略，其余候选仍保留。转运当前有“直线后绕行”的
   明确流程契约，若证据支持绕行优先，先在本分支明确修改该选择规则，
   再调整控制器候选顺序及其测试；绕行仍限于现有固定高度变体，所有候选
   保留 `direct_only=True` 和阶段水平复核。否则维持现有顺序，转查失败
   候选内部开销。
4. **保持缓存接线。** 变体身份仍进入精确键；每个候选继续经过
   `_plan_with_reuse()`，只有最终接受路径交给 `_commit_path()`。
   lookahead 和被丢弃的候选不写库。首版优先采用明确的局部顺序规则，
   不增加跨订单学习表或持久化策略数据库。
5. **验收。** 比较失败候选累计墙钟、在线 planner 调用数、最后接受的路径、
   总变差、终点误差和执行时间；保留一个“优先候选失败后仍走原兜底”的
   定向检查。若只是用更长路径换较短搜索，应分别列出规划与执行代价后
   决定是否保留。

**本轮结论：** 固定 A 臂转运直线变体失败耗时 3.39–3.45 s，成功绕行变体
规划 24.92–25.67 s；归档 dual 两次运行中直线/绕行结果稳定但动作相关
（A 首个动作、C、D 需要绕行，B/E 与 A 第二个动作直接成功）。静态改为
绕行优先会损害直接成功动作，本轮维持现有顺序；未实现候选重排。

### 1.5 P2-3：固定目标 IK 的有限复用（仅在 IK 成为热点时）

1. 从 `LocalPlanner.solve_pose()` 的调用数据确认同一固定目标、同一组
   seeds、锁定设置和求解参数确实重复。先检查完整路径缓存是否已经跳过
   这些调用，动态接近目标和不断变化的笛卡尔插值目标不列为首批对象。
2. 只有重复求解成本显著时，在单次规划范围内增加精确 IK 候选复用；
   生命周期沿 `PlanBudget.begin_plan()/end_plan()` 管理。键包含目标位姿、
   有序 seed 集、关节锁定值/容差及候选数量、去重等求解选项，不能只按
   目标位置缓存一个关节解。复用候选仍按本次 primary seed 排序，并进入
   原关节限位、腕部分支和碰撞检查。
3. `UR5IK.solve_candidates()` 保留现有求解职责，缓存返回独立数值候选，
   不持有 simIK 运行句柄、不持久化到 `PathLibrary`；完整路径缓存与 IK
   候选缓存保持不同的数据契约。首版不跨计划/机器人运行时复用。
4. 用同一固定目标比较实际 solver 调用数、IK 墙钟和最终候选/接受路径；
   复用现有 IK 与规划测试，补一个相同请求复用、改变锁定条件重新求解的
   检查。重复率不足时保留测量结论，跳过新增缓存。

**本轮结论：** 固定 A 臂五状态 IK 调用合计 232 次、3.70–3.89 s，调用数
与笛卡尔层数一致，未观察到同一固定目标/seed 的重复求解；不新增 IK 缓存。

### 1.6 P2-4：执行与等待耗时调查（独立分支）

1. 若目标是降低 full_flow 总耗时，先从 runner 总墙钟、规划墙钟、实际
   `sim.step()`、控制器 tick 和设备等待拆分成本。多臂执行存在并行，
   各机械臂 `sim_duration` 之和不能当作场景总仿真时间。
2. 复用 `JointStreamExecutor.execution_metrics()` 的命令数、步数和轨迹
   采样，确认时间花在关节尚未到位的 holding、有效运动还是工艺/AGV
   等待；必要时只增加这些类别的汇总计时或计数，不扩展逐步日志。
3. 若证据指向重复远程读取或纯测试驱动的额外等待，局部合并同一 tick 的
   重复读取或去掉无效等待；工艺稳定窗口、真实关节到位条件和唯一 stepping
   所有者继续由原控制链管理。控制周期或速度参数的改变会影响控制契约，
   需要作为明确的后续实验，不与本轮 planner 优化混改。
4. 报告场景总墙钟、仿真时间、命令数及完成结果。规划耗时改善而总执行
   时间未降时如实分别报告，不以轨迹形状代替耗时证据。

**本轮证据：** 固定 A 臂任务驱动墙钟 151.50–152.49 s，五状态规划墙钟
合计 42.75–42.92 s（28.1–28.2%）；仿真时间 47.95–48.15 s，其余为
控制器 tick、设备等待与执行。若产品目标是总运行时长，下一步应选择
P2-4 拆分执行/等待，而非继续压缩已确认的规划子项。

### 1.7 每轮最小验证与交付

每轮只实施一个已选分支，并只补验证该行为所需的少量用例：检查复用沿用
`test_v1_motion_path_planning.py`；转运选择沿用
`test_v1_motion_transfer_trajectory.py`；涉及路径写回才加跑
`test_v1_motion_path_reuse.py`。若改动影响关节求解，再运行已有 IK 测试。
不新增字段组合穷举、所有损坏文件输入或与实现逐行对应的测试。

先做固定输入的 focused A/B，确认规划成功、终点误差、最小净距及原联锁
满足现有条件，再做一次同工件 dual `full_flow` 回归；测默认缓存模式时
记录相同起始路径库及 online/cache 分布。只有输入或结果不可比、收益
接近波动或出现新失败时才追加对照。

交付包含：具体改动点、基线/改动版输入、耗时和工作量变化、成功/失败结果、
是否保留该改动。成功优化独立提交并在 `reports/simulation/` 留报告，正式
精简证据放 `evidence/simulation/`，更新实施索引。无收益的实验也记录结论，
不把未采用的算法写成现有能力。

## 2. P3：贝塞尔后处理（可选，未触发）

**进入条件：** 从现有实测轨迹中观察到明确的关节方向反复、加速度/jerk
峰值或路径总变差问题，并且存在静态、无接触、无载荷的自由空间段。
若只能找到需要水平/直线约束、接触或携带载荷的阶段，本轮不开展 P3。
`TRANSFERRING` 规划耗时高本身不是启用贝塞尔的依据。

**本轮状态：** 未触发。P2-1 只改诊断查询复用，不改变轨迹形状；未采集到
满足进入条件的关节方向反复或加速度/jerk 峰值证据，平滑保持关闭。

### 2.1 P3-0：选择实验段与基线

1. 从一个已通过的在线 `MotionPlan` 选择单个非笛卡尔自由空间段，确认
   当前上下文 `carrying=False`、没有接触放行、没有需要保留的中间目标。
   不能把整个 APPROACHING 或 RETREATING 状态直接视为可平滑段。
2. 保存原 waypoint、`segments` 的点数/边界、逐点 `contexts`、段首尾、
   目标及腕部分支锚点。现有压缩默认开启，实验先固定它的状态；原始版
   与贝塞尔版必须来自同一个后处理输入，不能分别重新规划再比较。
3. 用现有 `motion_profile()`、关节总变差、方向反转、净距与终点指标
   描述要改善的具体问题。无时间戳的 waypoint 只能用于几何比较；不能
   把等间隔参数采样的差分当作真实执行速度、加速度或 jerk。

### 2.2 P3-1：构造一个可恢复的候选路径

1. 在 `motion/plan_postprocess.py` 增加独立的实验函数，例如
   `bezier_plan_segment(plan, segment_index, checker)`；这是拟新增接口。
   首版由 focused 实验驱动显式调用，不改变
   `smooth_plan_waypoints()` 的三点平滑含义，不新增 CLI/API 模式。
2. 固定三次贝塞尔形式：`P0/P3` 为该段原始首尾关节，`P1/P2` 用固定
   的端部切线规则生成，切线长度由原路径确定，不迭代搜索控制点。
   一条曲线不足以保持原折线和净空时拒绝该候选，首版不再细分成多种
   曲线算法。关节值使用原数值连续表示，不通过角度环绕跨过限位。
3. 按相邻采样点最大关节增量不超过 `JOINT_SAMPLE_MAX_DELTA` 细分，
   写回候选时精确保留原段首尾数值。更新该段
   `waypoint_count` 和对应 `contexts`，保持其他段及语义边界不变。
4. 函数生成独立候选副本及统计（段名、点数、最大 TCP 偏差等），
   暂不覆盖原计划。复核失败直接丢弃候选，原始计划仍可执行，不需要
   从部分更新的数据反向恢复。

### 2.3 P3-2：复核、执行与决定是否接入

1. 由现有 `LocalPlanner._verify_plan()` 统一调用
   `ConfigurationChecker.check_segment()`，完成候选路径的上下文、
   关节限位、腕部分支、吸盘/机械臂几何和净空复核，不另跑一套相同的
   全路径检查；另外检查沿途 TCP 相对原路径的偏差和终点误差。
   任一检查失败就使用原始计划。曲线拟合本身不出具安全结论。
2. 原始版和候选版都交给现有 `JointStreamExecutor`，使用相同起始
   构型和控制参数，保留逐步碰撞/偏差联锁。根据真实时间戳的实测采样
   对比速度、加速度和 jerk 峰值/RMS，同时报告命令数、执行时间、
   总变差和最小净距；不因几何曲线连续就声称当前执行器已实现连续
   速度控制。超过现有限制或关键指标退化则不接受候选。
3. 首轮只增加两个行为检查：端点/语义边界保持；中段碰撞拒绝且原计划
   可继续使用。复用 `test_v1_motion_agv_transfer.py`、
   `test_v1_motion_optimization.py` 中的指标/后处理夹具，再做一次
   固定输入的仿真原始/候选对照，不扩展到五臂全阶段矩阵。
4. 若单段收益成立，再决定是否接入 `LocalPlanner.plan()` 的后处理链。
   接入后仍须先完整复核、再由控制器阶段接受、最后
   `PathReusePolicy.commit()` 写回；不能在挂起记录生成后原地修改路径，
   否则记录和实际执行路径会不一致。缓存回放不再次套用贝塞尔。
5. 若将实验算法变为运行选项，新增算法/参数身份必须进入
   `motion_config_version()`，区分不同路径生成语义。现有
   `config_motion.py` 的大写常量会进入场景 `config_digest()`，不能通过
   修改常量或手工更新 manifest 使受保护工件通过。配置化时优先沿运行
   选项传递，并明确相应路径版本与接线；这一步只在实验收益确认后开展。

**交付与退出：** 输出一个单段实验报告，明确“采用/保留实验/不采用”及
对应数据。默认 `TRAJECTORY_SMOOTHING_ENABLED=False` 继续保持；只有在同一
执行器下的量化收益成立、复核和端点条件通过后，才讨论生产接入。

## 3. 边界

- 不通过放宽安全容差、碰撞采样或执行联锁换命中率/速度。
- 不做跨工件路径迁移、托盘相对变换、路径平移或局部修复；这些需要单独的
  验证方案。
- 不把 focused `PLACING` 或 dual `full_flow` 的命中率外推为其他工件/批次
  的保证；精确键未命中时按 `CACHE_THEN_PLAN` 回退。
- 每轮独立提交、独立报告；没有新的计时证据时不调整采样/缓存/时间预算。

## 4. 推荐执行顺序

1. 先完成 P2-0：选择高耗时转运动作，固定输入和缓存条件，补候选/复核
   归因，得到可用于判断的 focused 基线。**已完成（2026-11-30）。**
2. 优先评估 P2-1；若没有可消除的重复检查，则按数据选择 P2-2 或 P2-3。
   若产品目标是总运行速度且规划之外仍占主导，选择 P2-4。
   **P2-1 已完成；P2-2/P2-3 数据未触发；P2-4 为下一候选。**
3. 每个实际改动先做 focused A/B，再做一次 dual `full_flow` 回归，形成
   单独结论后再选择下一项。不是所有分支都必须产出代码。
4. 仅当独立的平滑度证据满足进入条件时启动 P3；P2 耗时改善不自动触发
   贝塞尔实验。
