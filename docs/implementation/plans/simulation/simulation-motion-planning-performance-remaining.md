---
title: 运动规划效率剩余工作 — P2 热点与 P3 贝塞尔
type: plan
status: proposed
created: 2026-11-24
updated: 2026-11-29
scope: v1 运动规划 / P2 热点选择 / P3 可选后处理
related:
  - ../../reports/simulation/v1-all-phase-path-reuse.md
  - ../../reports/simulation/v1-motion-planning-performance.md
  - ../../reports/simulation/v1-all-arm-path-reuse.md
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
本文件只保留 P2/P3 的触发条件和候选工作。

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

**现状：** 未实施。计时证据已具备；规划不是总墙钟的主要部分，但若继续
优化规划，按证据先检查以下顺序，每轮只改一个因素：

1. `verify_wall_s`（当前最大规划子项，主要是 TRANSFERRING）：先确认是否
   对同一路径重复执行了多次最终复核；不通过减小碰撞采样密度解决。
2. `search_wall_s`（TRANSFERRING）：检查固定动作失败前尝试了哪些策略，
   再评估优先尝试已知成功策略；不删掉失败兜底。
3. IK：只针对固定目标测量候选 seed 是否反复求出相同解，再评估有限范围的
   IK 结果缓存；动态目标不共用缓存。
4. 执行步数或仿真等待：若证据显示其继续占主导，评估控制周期和测试等待，
   不用贝塞尔曲线掩盖问题。

每轮用相同场景、起点、目标、故障设置重复对照，报告规划成功率、路径终点
误差、最小净距、规划墙钟、命令数和仿真执行时间。收益不稳定或安全/终点
指标退化时不合入。

**门槛：** 只有在新的计时对照显示规划墙钟占比或某一子项仍是主要瓶颈时才
实施；当前没有 P2 代码改动。

## 2. P3：贝塞尔后处理（可选，未触发）

仅在后续 P0/P2 证据显示需要改善自由空间轨迹平滑度时，针对一个静态、
无接触、无载荷的自由空间运动段做独立实验：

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

## 3. 边界

- 不通过放宽安全容差、碰撞采样或执行联锁换命中率/速度。
- 不做跨工件路径迁移、托盘相对变换、路径平移或局部修复；这些需要单独的
  验证方案。
- 不把 focused `PLACING` 或 dual `full_flow` 的命中率外推为其他工件/批次
  的保证；精确键未命中时按 `CACHE_THEN_PLAN` 回退。
- 每轮独立提交、独立报告；没有新的计时证据时不调整采样/缓存/时间预算。