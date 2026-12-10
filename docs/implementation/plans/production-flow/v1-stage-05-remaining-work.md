---
title: 阶段 5 剩余工作 — 规则调度代价 (WP6)
type: plan
status: proposed
created: 2026-11-24
updated: 2026-12-08
scope: v1 UFLOW / 业务阶段 5 / WP6 / 未实施
related:
  - ../../reports/production-flow/v1-stage-05-finite-recovery.md
  - ../../reports/production-flow/v1-stage-05-device-state-reassignment.md
  - ../../archive-plans/production-flow/v1-stage-05-remaining-work.md
  - ../../archive-plans/production-flow/v1-stage-05-finite-recovery-implementation.md
  - ../../../wiki/06-工业案例/柔性车间/当前规划/06-23-混线生产阶段5调度优化与设备状态.md
---

# 阶段 5 剩余工作 — 规则调度代价 (WP6)

本方案只保留业务阶段 5 **未实施**的 WP6；WP4/WP5 的异常恢复规划已移除。
WP0（`cart_2` 不可用业务用例与冻结基线）和 WP1（订单级调度观测）已实施，
见[阶段 5 实施报告](../../reports/production-flow/v1-stage-05-finite-recovery.md)。
WP2（有证据来源的设备状态）和 WP3（只对尚未启动的工序局部改派）已于
2026-12-08 完成纯逻辑实现；WP3 focused 仿真和既有 single `full_flow` 对照
均已通过，见
[设备状态与未启动工序改派报告](../../reports/production-flow/v1-stage-05-device-state-reassignment.md)。
WP2/WP3 细化规划原文已归档到
[阶段 5 剩余工作（原文，归档）](../../archive-plans/production-flow/v1-stage-05-remaining-work.md)；
完整原始方案已归档到
[阶段 5 完整方案](../../archive-plans/production-flow/v1-stage-05-finite-recovery-implementation.md)。

## WP6：逐项引入规则调度代价（未实施）

**前置：**WP1 指标在固定样本上可重算；WP2 状态数据可用；已有明确业务目标。
WP1/WP2 已具备纯逻辑基础，但“明确业务目标”和固定样本对照尚未登记，因此
本轮不实施 WP6，也不改变现有排序。

每轮只增加一个因素，推荐顺序：静态优先级 → waiting aging → due time →
可测的设备队列/处理时长 → 有状态定义的 setup 代价 → 已验证的路线/WIP
代价。同一订单集合、seed、工艺候选和工件上比较，报告完工数、逾期、等待、
WIP、重派次数和决策明细；每次变更提升策略版本。只有规则策略在固定样本上
持续无法满足目标，才单独评估 CP-SAT/MILP；求解器不能绕过 coordinator 校验。

**落点：**`H-domain` 的
[`scheduling.py`](../../../../src/flexible_factory/domain/scheduling.py)
排序键与代价记录；`H-application` 的
[`coordinator.py`](../../../../src/flexible_factory/application/coordinator.py)
事件策略版本与派工接线；`H-domain` 的
[`metrics.py`](../../../../src/flexible_factory/domain/metrics.py) 订单指标
继续作为对照口径。测试在 `tests/test_v1_scheduling.py`、
`tests/test_v1_coordinator_scheduler.py`。

**通过门槛：**`tests/test_v1_scheduling.py` 覆盖 tie-break、老化边界和不可行
候选；coordinator 测试核对事件策略版本与真实派工一致；没有实测收益时保留
原规则。

## 跨包门槛与不做项

- 每个工作包独立合并、独立验收；未通过前置门槛不进入依赖包。
- 真实 Arm/AGV 运动故障、ZMQ/step 断连仍按 GLOBAL 处理；异常恢复不在当前
  规划范围。
- 不做自动现场复位、无上限重试、任意 recipe Python hook、在线学习、多 AGV
  或全局最优调度。
- 不通过放宽安全阈值、瞬移物料或直接改账本来伪造状态。
- 新增设备/路线先做 focused IK、碰撞、路径、负载、结果验证，再开放给
  调度器。