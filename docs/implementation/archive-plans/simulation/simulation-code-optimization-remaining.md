---
title: 仿真模块代码优化剩余工作 — 性能
type: plan
status: implemented
created: 2026-11-24
updated: 2026-11-29
scope: src/flexible_factory/simulation / 规划检查复用
related:
  - ../../reports/simulation/v1-simulation-code-optimization.md
  - ../../reports/simulation/v1-simulation-code-optimization-performance.md
  - ../../evidence/simulation/v1_planning_check_cache_20261129.json
  - ../../archive-plans/simulation/simulation-code-optimization-plan.md
  - ../../reference/simulation/simulation-module-inventory.md
  - ../../reports/architecture/v1-h-module-naming-migration.md
---

# 仿真模块代码优化剩余工作 — 性能

本方案记录仿真模块代码优化的收尾项；P3 5.2 异常路径回滚属于
异常恢复范围，已从当前规划移除。P1（控制器输送带取料收敛）、P2（双站与
生产流运行时装配公共逻辑）、P3 5.1（相邻仿真组件收敛）、规划器模块拆分、
P3 5.3（规划检查复用）与 §6 模块清理已实施；
v1 模块重命名已由
[H 模块命名迁移](../../reports/architecture/v1-h-module-naming-migration.md)
完成，见 §2。完整原始方案已归档到
[仿真模块代码优化完整方案](../../archive-plans/simulation/simulation-code-optimization-plan.md)。

## 1. P3 5.3：性能优化（已实施，2026-11-29）

先用现有 `MotionPlan.timings` 与新增的 `PlanBudget.work_dict()` 采集固定
A 臂 `PLACING:place` 基线，证据显示 95 次构型碰撞查询中有 44 次是同一
规划内完全相同的构型/上下文/检查选项。按单次规划缓存这些结果后，碰撞
查询耗时均值下降 47.2%，规划墙钟 5.016→4.218/4.454/4.250 s（均值
-14.1%）；规划路径、执行步数/命令数、终点误差和最小净距不变。未调整
碰撞采样、安全容差、执行联锁或 IK 求解；缓存随 `PlanBudget` 启停，
执行期不复用规划结果。

实现与验证见
[P3 5.3 实施报告](../../reports/simulation/v1-simulation-code-optimization-performance.md)
和[正式证据](../../evidence/simulation/v1_planning_check_cache_20261129.json)。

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

- 2026-11-29 已在 CoppeliaSim 4.10 上运行固定 A 臂 `PLACING:place`
  实机用例；未运行 `full_flow`，不把该结果外推为全流程验收。
- 不改变场景工件、`config_digest()`/`layout_digest()`、控制器 ID 或
  碰撞/运动安全判据。
- 不把本方案当作功能验收；每个工作包独立提交、独立报告。
