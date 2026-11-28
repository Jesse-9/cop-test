---
title: 仿真模块代码优化剩余工作 — 性能
type: plan
status: proposed
created: 2026-11-24
updated: 2026-11-27
scope: src/flexible_factory/simulation / 未实施维护项
related:
  - ../../reports/simulation/v1-simulation-code-optimization.md
  - ../../archive-plans/simulation/simulation-code-optimization-plan.md
  - ../../reference/simulation/simulation-module-inventory.md
  - ../../reports/architecture/v1-h-module-naming-migration.md
---

# 仿真模块代码优化剩余工作 — 性能

本方案只保留仿真模块代码优化的**未实施**维护项；P3 5.2 异常路径回滚属于
异常恢复范围，已从当前规划移除。P1（控制器输送带取料收敛）、P2（双站与
生产流运行时装配公共逻辑）、P3 5.1（相邻仿真组件收敛）、P3 5.3 的规划器模块拆分和 §6 模块清理已实施；
v1 模块重命名已由
[H 模块命名迁移](../../reports/architecture/v1-h-module-naming-migration.md)
完成，见 §2。完整原始方案已归档到
[仿真模块代码优化完整方案](../../archive-plans/simulation/simulation-code-optimization-plan.md)。

## 1. P3 5.3：性能优化（未开始）

**现状：**规划器已拆分为 `plan_types`、`plan_checks`、`plan_search`、
`plan_postprocess`，算法/容差/预算未改；没有新的规划统计或
`motion/metrics.py` 证据支持调整采样、缓存、碰撞查询或仿真 API 调用。

**工作：**

1. 先复用 `motion/metrics.py` 和现有计时字段，采集一个固定动作的
   `search_wall_s`、`verify_wall_s`、IK、碰撞查询和命令数基线。
2. 只有某一项被证据证明是主要耗时，才做单因素优化；每轮保持相同场景、
   起点、目标、故障设置和验收指标。
3. 不通过放宽碰撞采样、安全容差或执行联锁换取速度；收益不稳定或安全/
   终点指标退化时不合入。

**通过门槛：**有可重复的计时对照和成功率/终点误差/最小净距/命令数报告；
没有证据时不做代码改动。

## 2. v1 模块重命名（已实施，2026-11-27）

H 模块命名迁移已完成 H0–H4：核心类改为 `RunCoordinator`、`OperationTask`、
`BaseUnitController`/`MotionUnitController`/`StationUnitController`/
`FlowUnitController`、`MotionTaskState`、`MotionSafety`，场景/布局类改为
`BaseScene`/`StationScene`/`FlowScene` 等；旧 `Stage*` 类名与
`STAGE*` 配置名保留为兼容别名，冻结契约 ID、对象 alias、`source_phase`
和历史工件路径不变。规范模块 ID、版本边界、manifest/snapshot 字段和
别名删除条件见
[H 模块命名迁移实施报告](../../reports/architecture/v1-h-module-naming-migration.md)。

旧 `Stage*` 类名、`STAGE*` 配置名和 `stage4_*` 诊断键只作为兼容接口或历史
工件标识；新代码按 `Flow*`、`Station*`、`Motion*` 职责命名。它们不构成新的
模块边界，也不在本性能规划中追加重命名工作。

## 3. 验证与边界

- 若需要实机结论，启动 CoppeliaSim 4.10 后运行受影响的运动/生产流
  实机用例，并按正式 evidence 流程记录；本轮不预设通过。
- 不改变场景工件、`config_digest()`/`layout_digest()`、控制器 ID 或
  碰撞/运动安全判据。
- 不把本方案当作功能验收；每个工作包独立提交、独立报告。
