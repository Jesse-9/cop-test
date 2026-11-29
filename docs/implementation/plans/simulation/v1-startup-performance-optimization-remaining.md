---
title: v1 启动性能剩余工作 — P4 长驻 worker 运行时复用（暂缓）
type: plan
status: proposed
created: 2026-11-27
updated: 2026-11-29
scope: v1 启动性能 / 长驻 worker / 未立项
related:
  - ../../reports/simulation/v1-startup-performance-optimization.md
  - ../../archive-plans/simulation/v1-startup-performance-optimization-remaining.md
  - ../../archive-plans/simulation/v1-startup-performance-optimization.md
  - ../../../tools/measure_startup_stages.py
---

# v1 启动性能剩余工作 — P4 长驻 worker 运行时复用（暂缓）

计时归因补齐（`loadScene` 独立计时、`layout_digest`/工件布局摘要、同机
load/`--no-load` A/B 和清理残留复测）已于 2026-11-29 实施，见
[实施报告](../../reports/simulation/v1-startup-performance-optimization.md)
和[仿真工程证据](../../evidence/simulation/)。本文件只保留尚未立项的 P4。

## 1. 方向

只评估 `H-api` 等长驻 worker 的第 2 次及以后运行复用 `H-simulation` 的
`FlowRuntime`，不重新 `loadScene`。CLI/新进程不适用。`Stage4Runtime` 是
保留的兼容别名；本工作属于仿真运行时生命周期，不新建 `H-application`
runtime 或跨进程服务层。

## 2. 前置条件（缺一不可）

1. 每次运行前重置 target/parts/hazards/载荷开关，并重新执行 FK 与
   `base_vs_workcell` 检查。
2. 场景重新加载、工件变更或发现 `Shadow_*`/collection 残留时 fail closed，
   回退完整重建。
3. 定义运行状态复用边界：资源 owner、控制器、航线、物料账本和安全锁存
   必须在运行之间清空或显式证明无残留。
4. 有可重复的启动计时对照，证明复用收益稳定且不改变 `full_flow` 语义。

## 3. 通过门槛

重置协议、残留检查和 fail closed 完成后再立项；未证明前不实现、不把
“长驻 worker 可能更快”写成已具备能力。

## 4. 边界

- 不通过跳过启动点校验、减少集合成员或放宽清理检查换启动时间。
- 不在运行中懒构建影子臂/集合；构建要求停止态。
- 每个工作包独立提交、独立报告；P4 未立项前保持默认完整重建。