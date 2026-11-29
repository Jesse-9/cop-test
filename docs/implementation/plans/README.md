---
title: 活动规划索引 — 仅未实施工作
type: index
status: current
created: 2026-11-25
updated: 2026-11-29
---

# 活动规划索引 — 仅未实施工作

本目录只保留**尚未实施**的规划。已完成的规划原文件归档到
[archive-plans/](../archive-plans/README.md)，实施事实与验收记录保留在
[reports/](../reports/README.md)；不要用本目录的计划状态替代报告/证据结论。

## 当前代码模块边界

```mermaid
flowchart LR
    CLI[H-cli] --> APP[H-application]
    API[H-api] --> APP
    APP --> DOMAIN[H-domain]
    APP --> SIM[H-simulation]
    APP --> PERSIST[H-persistence]
    APP --> ART[H-artifacts]
    SCEN[H-scenarios: scene artifacts] --> DOMAIN
    SCEN --> APP
```

`H-scenarios` 当前是场景工件与 manifest 的逻辑归属，不是独立 Python 包；
`H-frontend` 也未登记为 Python 包。当前唯一模块登记以
[`src/flexible_factory/modules.py`](../../../src/flexible_factory/modules.py) 为准；
应用编排边界与依赖规则见
[实施报告](../reports/architecture/v1-application-module-boundaries.md)。
后续规划中的文件落点均指该报告确认的现有模块；新增包或运行边界需由具体工作包证明必要性。

## 未实施规划

| 主题 | 规划 | 范围 |
|---|---|---|
| 业务阶段 5 | [设备状态、未启动工序改派与规则调度](production-flow/v1-stage-05-remaining-work.md) | WP2/WP3/WP6；WP0/WP1 已实施；WP4/WP5 异常恢复规划已移除 |
| 运动规划效率 | [P2 热点与 P3 贝塞尔](simulation/simulation-motion-planning-performance-remaining.md) | 全阶段缓存、计时基线与 dual 实机对照已完成；剩余 P2 热点决策与可选 P3 |
| 启动性能 | [P4 长驻 worker 复用（暂缓）](simulation/v1-startup-performance-optimization-remaining.md) | 长驻 worker 运行时复用；计时归因、同机 A/B 与清理复测已于 2026-11-29 实施 |
| 数据平台 | [资源目录与知识图谱剩余工作](data-platform/resource-catalog-database-and-knowledge-graph-remaining.md) | 阶段 5.1 语义映射与候选发布（运行记录版本钉住/Q1–Q4 已具备）、阶段 6 运维/Q5/Q6 |
| 数据平台 | [数据库仪表盘前端优化](data-platform/db-dashboard-frontend-optimization.md) | 提案，未实施 |
| 数据平台 | [数据库仪表盘 UI 蓝图](data-platform/db-dashboard-ui-blueprint.md) | 提案，未实施 |

当前无活动架构整理规划；应用边界整理、H 模块命名、场景契约收尾和场景文件/
CLI 已实施并归档，见 [archive-plans/architecture/](../archive-plans/architecture/)。
仿真模块维护的 P3 5.3 规划检查复用已实施并归档，见
[归档规划](../archive-plans/simulation/simulation-code-optimization-remaining.md)和
[实施报告](../reports/simulation/v1-simulation-code-optimization-performance.md)。

## 归档与分类规则

- **已完成的规划**（frontmatter `status: implemented`）移动到
  `archive-plans/{主题}/`；只保留历史追溯价值，不再作为活动计划维护。
- **部分实施的规划**把已完成步骤留在归档原文件，本目录只保留未实施的工作包；
  报告记录已完成范围和证据。
- **实施报告**按主题保留在 `reports/{theme}/`，不随规划移动；报告回答“实际
  完成了什么”，不是活动计划。
- **验收证据**保留在 `evidence/{theme}/`；`runs/` 仍是被 Git 忽略的临时输出。
- 新增活动规划时只写未实施工作；若计划全部完成，移动到 `archive-plans/` 并
  更新本索引、[文档登记表](../governance/project-document-register.md)和
  [实施资料索引](../README.md)。
