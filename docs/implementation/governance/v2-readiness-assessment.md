---
title: v2 启动准备度与 v1 阶段盘点
type: assessment
created: 2026-11-09
updated: 2026-12-08
status: current
scope: flexible-factory v1 -> v2
---

# v2 启动准备度与 v1 阶段盘点

本文是启动 v2 规划时的当前状态总表。它汇总 v1 报告和验收证据，不替代各专题报告；具体测试结果、运行条件和原始证据以链接报告为准。当前盘点基于截至 2026-12-08 已归档资料（含阶段 7/8 实现记录、阶段 5 WP0–WP3 离线证据）；启动性能部分只有计时记录，功能验收仍未执行。

## 总体判断

v1 已形成可运行产品和订单工作台：受保护的 `L5_UFLOW` 工件支持 `full_flow`、静态工艺目录、工序 DAG、确定性能力筛选、订单 API/持久化、planner 草稿和前端；阶段 6 已在 CoppeliaSim 4.10 上完成限定矩阵的实机验收。可进入 v2 需求与基线阶段，但不应把 v1 的限定验收扩展解释为通用工厂调度或自动恢复能力。

业务阶段编号与订单 DAG 实施阶段编号是两套序列：业务阶段 0–4 已实现；业务阶段 5（调度优化与设备状态）已实施 WP0–WP3（`cart_2` 不可用业务用例、冻结基线、订单级调度观测、设备状态、未启动工序局部改派），其中 WP2/WP3 为纯逻辑验证，WP3 已通过 focused AGV 工序和 single `full_flow` 对照；WP6（规则代价）未实施；WP4/WP5 异常恢复规划已移除，实机故障复现未执行；订单 DAG 实施阶段 1–6 已完成各自限定交付和报告，阶段 7（双车订单运行接入）已实施运行配置/派工一致性/UI，并在 `v005` 上通过 single 回归、dual 手工订单、dual planner 订单和真实 UI 双车启动；阶段 8 已让 planner 使用车队假设/固定分工/可选静态 ETA 做候选评估与 explain；阶段 9 已实施工件 manifest 驱动的 profile 能力目录、前端目录过滤、planner 直接来料 join 和跨 profile 启动拒绝。订单方案目录阶段 10 已实施：15 个内置 OrderVariant、确定性 materializer、API 和订单列表目录，不自动启动、无 DB 迁移。订单运行路径复用已接入订单 API/CLI/前端启动：默认 `CACHE_THEN_PLAN`，覆盖五臂 `APPROACHING`/`LIFTING`/`TRANSFERRING`/`PLACING`/`RETREATING` 五个执行阶段，在线规划在阶段复核后写回，运行 summary 记录按臂/按阶段统计；未执行全阶段实机对照。路线并行、planner UI 启动和动态派车仍未验证。两者不可用同一个“阶段 5/6”状态替代。

## 阶段盘点

| 工作域 | 状态 | 已交付 / 未完成 | 权威记录 |
|---|---|---|---|
| v1 产品基线与工件 | 已实现并验收 | `flexible-factory`、受保护 `L5_UFLOW` 工件、构建/加载/校验/运行入口；只覆盖登记场景和 `full_flow` 基线 | [产品实施报告](../reports/product/v1-product-implementation.md)、[场景工件说明](../../scene_artifacts/README.md) |
| 业务阶段 0–1：静态工艺目录 | 已实现 | 默认工艺目录及任务字段/状态投影接入 v1；不支持运行时用户自定义 recipe | [阶段 0–1 报告](../reports/production-flow/v1-stage-00-01-static-process-catalog.md) |
| 业务阶段 2：设备执行适配 | 已实现并 focused 验收 | 设备静态绑定、Arm/AGV executor 适配；不代表所有设备和运动故障都已验证 | [阶段 2 报告](../reports/production-flow/v1-stage-02-device-executor.md) |
| 业务阶段 3：工序 DAG | 已实现并 `full_flow` 验收 | 默认配方实例化、依赖/ready 集合、提交后解锁；尚无任意循环、返工或通用恢复 | [阶段 3 报告](../reports/production-flow/v1-stage-03-operation-dag.md) |
| 业务阶段 4：能力匹配调度 | 已实现并 `full_flow` 验收 | 确定性筛选、拒绝原因、设备选择和资源记录；默认 recipe 仍为固定路线/单设备候选 | [阶段 4 报告](../reports/production-flow/v1-stage-04-capability-scheduling.md) |
| 业务阶段 5：调度优化与设备状态 | WP0–WP3 已实施（WP2/WP3 纯逻辑 + WP3 focused AGV 工序 + single full_flow 对照），WP6 未实施 | 已选定 `cart_2` 不可用时改派未启动 `transport_DE` 至 `agv_1` 的业务用例；冻结 `v005` 基线与 300 s 交期口径，订单级指标可从事件重算（9 任务、等待 177.75 s、WIP 峰值 1、8 次派工、1 FINAL/293.7 s）。2026-12-08 完成 WP2/WP3：设备状态（AVAILABLE/FAULTED/OFFLINE、来源/时间/过期/证据）和未启动工序撤销/重选（`SCHEDULE_REASSIGN`、资源/物料/启动条件校验、RUNNING 拒绝）；正常固定映射未变，全量纯测试 958 passed / 10 skipped；WP3 focused 仿真通过一个 AGV 工序（cart_2 故障后撤销并改派 agv_1，agv_1 完成 A→D/D→E，transport_DE DONE，无冻结/中止）；既有 single `full_flow` 对照通过（1 FINAL、父 UID `[1,3]`、11 条决策、0 次重派、无安全锁存）。真实故障注入和完整载荷转移未执行；WP6 规则代价未实施；WP4/WP5 异常恢复规划已移除 | [阶段 5 剩余工作](../plans/production-flow/v1-stage-05-remaining-work.md)、[完整方案（归档）](../archive-plans/production-flow/v1-stage-05-finite-recovery-implementation.md)、[阶段 5 基线报告](../reports/production-flow/v1-stage-05-finite-recovery.md)、[设备状态与改派报告](../reports/production-flow/v1-stage-05-device-state-reassignment.md)、[纯逻辑证据](../evidence/production-flow/v1_stage5_device_state_reassignment_20261208.json)、[业务规划](../../wiki/06-工业案例/柔性车间/当前规划/06-23-混线生产阶段5调度优化与设备状态.md) |
| 订单 DAG 阶段 1–3 | 已实现，逻辑/API/记录型执行验证 | 契约、校验与编译、失败隔离、版本化订单、worker/API 和 coordinator 执行 | [阶段 1–3 报告](../reports/order-orchestration/v1-order-dag-phase-01-03.md) |
| 订单 DAG 阶段 4：planner | 已实现，逻辑/API 验证 | 有界确定性 planner 生成并保存草稿；不自行启动仿真或选择未登记的工艺/设备 | [阶段 4 报告](../reports/order-orchestration/v1-order-dag-phase-04-auto-planner.md) |
| 订单 DAG 阶段 5：前端 | 已实现并集成验证 | 订单编辑、planner、运行查看；独立本机 API 消费端 | [阶段 5 报告](../reports/order-orchestration/v1-order-dag-phase-05-frontend.md) |
| 订单 DAG 阶段 6：仿真实机验收 | 已完成限定矩阵 | 手工/planner 订单、NODE 前置拒绝、GLOBAL 安全锁存通过；见报告列出的未执行项 | [阶段 6 报告](../reports/order-orchestration/v1-order-dag-phase-06-simulation-acceptance.md) |
| 订单 DAG 阶段 7：双车订单运行 | 已实施，限定实机验收通过 | `single/dual` 运行配置、fixed fleet 派工一致性、迁移和启动 UI 已落地；`v005` 上 single 回归、dual 手工订单、dual planner 订单和真实 UI 双车启动均通过（各 1 FINAL）；路线并行/缩窄锁、planner UI 启动和轮式物理未验证 | [阶段 7 方案](../archive-plans/order-orchestration/v1-order-dag-phase-07-dual-fleet.md)、[阶段 7 报告](../reports/order-orchestration/v1-order-dag-phase-07-dual-fleet.md) |
| 订单 DAG 阶段 8：车队感知 planner | 已实施，限定实机验收通过 | planner 输入/explain 支持 single/dual 假设、静态可用性、严格模式和可选 ETA 排序；DAG digest 不随假设变化；dual 假设下运行 cart_2 承运、假设不一致时标记并仍按实际模式执行；实时车辆状态/动态改派未实现 | [阶段 8 方案](../archive-plans/order-orchestration/v1-order-dag-phase-08-fleet-aware-planner.md)、[阶段 8 报告](../reports/order-orchestration/v1-order-dag-phase-08-fleet-aware-planner.md) |
| 订单 DAG 阶段 9：场景 profile 能力目录 | 已实施，CoppeliaSim 限定验收通过 | `/api/templates` 从工件 manifest 返回 `scene_profile`/目标与入口物料/模板/区域；前端目录驱动选择并在切换工件后阻断或清理跨 profile 草稿；planner 支持已登记的 `mvp_pair_assembly` 直接来料 join；启动前按工件 profile 拒绝跨 profile 订单。CoppeliaSim 4.10 完成 full_flow 直达/绕行与 MVP 压缩机/法兰四个 UI run，父子 UID 均 `[1,2]`；full_flow 因本次 single E 臂托盘对位问题使用 dual，MVP 旧工件已按当前 config 重建为 v002。未实现通用 recipe 编译、任意直接输入 join、多订单并发或路线并行 | [阶段 9 方案](../archive-plans/order-orchestration/v1-order-dag-phase-09-scene-profile-order-catalog.md)、[阶段 9 报告](../reports/order-orchestration/v1-order-dag-phase-09-scene-profile-order-catalog.md) |
| 订单方案目录（工作台工艺路线包装） | 已实施，纯逻辑/API/前端 E2E 验证 | 15 个内置 OrderVariant（7 个完整路线 + 8 个工序前缀/运输变体），订单列表按机械臂/运输/差异 chips 展示并一键创建普通订单；确定性 materializer + 现有 validator/compiler，订单 `source=manual` + `note=variant:<id>`，无 DB 迁移、不自动启动。生产变体复用阶段 7/9 实机证据；前缀/运输变体标 compiler-only；车队仅展示提示，两车仅在 full_flow 绕行 + v005 dual 下同时载货 | [订单方案目录方案](../archive-plans/order-orchestration/v1-order-variant-catalog-workbench.md)、[实施报告](../reports/order-orchestration/v1-order-variant-catalog-workbench.md) |
| 订单运行路径复用接入与全阶段扩展 | 已实施，纯逻辑/API/前端 E2E 验证 | 默认 `CACHE_THEN_PLAN`；`api serve`/`order start`/API body/场景文件可选 `off`/`PLAN_ONLY`/`CACHE_ONLY`/`CACHE_THEN_PLAN`；runner 构造 `PathReusePolicy` 传给 coordinator，summary 记录按臂/按阶段 lookup/replay/fallback/planner/write/rejected 统计。覆盖五臂五个最终执行阶段、多目标/多段和阶段复核后写回；无 DB 迁移；未执行全阶段实机对照 | [订单接入方案](../archive-plans/order-orchestration/v1-order-run-path-reuse.md)、[订单接入报告](../reports/order-orchestration/v1-order-run-path-reuse.md)、[全阶段方案（归档）](../archive-plans/simulation/simulation-motion-planning-performance-remaining.md)、[全阶段报告](../reports/simulation/v1-all-phase-path-reuse.md) |
| 应用编排模块边界整理 | 已实施（离线验证） | 运行快照 DTO/`RunRecorderPort`、验收只读投影、application 车队策略导入收紧；`RunRecorder` 不再读取协调器私有字段；`SimulationGateway`/`bootstrap`/`use_cases` 未实施；未改 tick/控制器/工件，未执行 CoppeliaSim 验收 | [实施报告](../reports/architecture/v1-application-module-boundaries.md)、[归档方案](../archive-plans/architecture/application-module-boundaries.md) |
| 目录/运行记录/知识图谱持久化 | 部分实现 | SQLite 目录、运行记录、Neo4j dump 导入链均有实现记录；只读语义映射审查清单已提供（不生成 catalog）；真实 dump 的 Docker 端到端、备份恢复演练、记录保留策略及 Q5/Q6 查询仍有缺口 | [剩余工作](../plans/data-platform/resource-catalog-database-and-knowledge-graph-remaining.md)、[目录持久化报告](../reports/data-platform/v1-catalog-persistence.md)、[运行记录报告](../reports/data-platform/v1-run-record-persistence.md)、[知识图谱报告](../reports/data-platform/v1-knowledge-graph-import.md)、[语义映射审查报告](../reports/data-platform/v1-knowledge-mapping-review.md) |
| 本地数据库仪表盘精简优化 | 已实施（离线工具） | 总览、页内导航、首屏计数、响应式和 smoke 测试已更新；保持只读离线单 HTML，不改变生成器 CLI/payload | [精简优化方案（归档）](../archive-plans/data-platform/db-dashboard-optimization.md)、[实施报告](../reports/data-platform/v1-db-dashboard-simplification.md) |
| v1 启动性能优化 | 部分实施，性能已计时 | P1/P2 代码落地；正常 load 路径 `prepare_start` 25→12.1–12.2 s（alias 缓存后 8.5–9.6 s）、五台影子运行时 47.9→20.3–21.4 s；最新 `startup_total_wall` 79.97–88.61 s（旧口径 130–210 s 为重叠求和）；full_flow 功能验收通过（1 FINAL/343.85 s），清理修复复测 leftover=[]；P3 4 臂子集订单通过（B 跳过，1 FINAL，leftover=[]）；P4 与计时归因未实施 | [剩余工作](../plans/simulation/v1-startup-performance-optimization-remaining.md)、[完整方案（归档）](../archive-plans/simulation/v1-startup-performance-optimization.md)、[报告](../reports/simulation/v1-startup-performance-optimization.md) |
| 全阶段固定路径复用 | 已实施，focused + dual full_flow 实机 | 五臂 `APPROACHING`/`LIFTING`/`TRANSFERRING`/`PLACING`/`RETREATING`、多目标/多段回放、阶段复核后 `commit()`、默认 `CACHE_THEN_PLAN`、按阶段统计；focused A 臂 `PLACING` 规划 4.906→0.016 s、planner_calls 0；dual full_flow 两次均 SUCCEEDED，run2 49 次查找中 15 次回放、规划墙钟 321.1→265.8 s，但仿真时间 285.7→292.2 s 未降；single 第二次 attempt 在 A 臂释放修正失败且运动段均在线；2026-11-30 P2-0 候选/复核/转运变体归因与 P2-1 诊断净距复用已实施（固定 A 臂五状态规划墙钟 48.16→42.75/42.92 s，`TRANSFERRING` 28.08→24.80/24.92 s；路径/复核/执行命令未变；dual full_flow `SUCCEEDED`、无锁存、最小净距 0.01465 m）；P2-2 静态重排与 P2-3 IK 缓存未触发，P2-4 执行/等待与 P3 仍为候选 | [剩余工作](../plans/simulation/simulation-motion-planning-performance-remaining.md)、[报告](../reports/simulation/v1-all-phase-path-reuse.md)、[P2 归因报告](../reports/simulation/v1-motion-planning-attribution.md)、[证据](../evidence/simulation/v1_all_phase_path_reuse_20261129.json)、[P2 证据](../evidence/simulation/v1_motion_planning_attribution_20261130.json)、[完整方案（归档）](../archive-plans/simulation/simulation-motion-planning-performance.md) |
| 五臂固定路径回放扩展 | 已实施，v005 full_flow 验收 | 五臂 `PLACING`、`run --path-reuse`、逐臂统计和 `docs/path_library` 已落地；v005 `CACHE_THEN_PLAN` full_flow `all_ok=true`，9 次查找/7 次回放/2 次回退（B 目标变化、D 起点+目标变化，均为 AGV 托盘），A/C/E `planner_calls=0`，两次 acceptance/安全锁存一致；`PLACING` 规划墙钟 41.06→12.95 s，但 full_flow 墙钟未下降；离线 773 passed / 8 skipped；其他运动段由“全阶段固定路径复用”行续作，运动规划 P2/P3 未实施 | [方案](../archive-plans/simulation/v1-all-arm-path-reuse-extension.md)、[报告](../reports/simulation/v1-all-arm-path-reuse.md) |

## v2 前需管理的风险

| 风险 | 当前证据与边界 | v2 处理要求 |
|---|---|---|
| AGV 停靠与放置运动余量窄 | 阶段 2–4 报告记录停靠误差约 0.0195–0.0199 m，阈值 0.02 m；阶段 4 WP6 的 focused 复核未执行。运行时曾由既有 planner 选择水平绕行并完成，这不等同于稳定性证明 | 将物理基线复核设为涉及路线/布局/设备改派变更的前置门槛；不得靠放宽安全阈值消除失败 |
| 运动故障的局部隔离未获准入 | 阶段 6 只准入 `NODE_PRECHECK_REJECTED`；真实 Arm/AGV 运动类失败、真实 ZMQ 断连/step 故障仍按 GLOBAL 处理 | 保持失败关闭和人工现场确认；按单一故障类型、单一执行器做 focused 验收后再扩大分类 |
| 安全锁存后没有自动恢复 | 实机安全锁存验收进入 `ABORTED`，资源释放但锁存保留；`stop_confirmed=false` 需要操作员确认 | 先定义现场状态核验、物料/执行所有权及人工责任边界，再考虑有限恢复；不把 `mark_resumed()` 当通用复位 |
| 调度数据不足以支持优化/改派 | 默认 recipe 仍只有固定路线/单一候选；WP2/WP3 已提供有限设备状态和未启动工序撤销/重选，但状态源只有启动基线/固定注入/操作员确认，没有实时健康遥测；工具载荷、姿态包络仍未建模；未登记替代设备不参与生产派工 | 先选单一业务目标和可重算指标，再补权威状态源及已验证候选；涉及改派的物理载荷/托盘一致性、focused IK/碰撞和实机对照仍须单独验收；避免用静态能力声明代替物理可行性 |
| 验收与运行运维有范围缺口 | 阶段 6 使用受保护单场景；多订单并行、跨场景、MES/ERP、任意 DAG 和真实连接故障均未验收；Neo4j dump 真实 Docker 端到端及数据库备份/保留策略有缺口 | v2 需求中明确哪些是产品目标、哪些保持排除；只为选定交付补充相应运行和恢复演练 |

## 建议的 v2 进入顺序

1. 冻结 v2 产品目标和明确不做事项，选定一个用户工作流与业务指标；不要直接把业务阶段 5 的全部工作包视作已批准需求。
2. 选定固定工件、输入、seed、环境与对照指标，先复核 AGV 停靠/接触基线；基线不稳定时先处理稳定性，不混入调度策略收益。
3. 根据选定工作流补齐验收矩阵与未覆盖故障边界，再拆分可独立验证的实现包；对真实故障、改派和恢复逐项设准入条件。
4. v2 功能完成后更新本表、对应实施报告和证据索引；避免把规划状态、代码存在或 mock 测试写成实机验收结论。

## 文档归档处置

本轮保留阶段实施报告、阶段方案及业务规划：它们分别保存验收事实、实现约束和业务意图，内容虽有交叉引用但不能互相替代。统一阶段状态由本文和[项目文档登记表](project-document-register.md)维护；专题报告只保留本专题的实测、决策和未覆盖边界。旧阶段测试计数属于对应时间点的历史结果，不作为当前分支的最新测试结论。
