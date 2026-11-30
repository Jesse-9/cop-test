---
title: 本地数据库仪表盘精简优化
type: plan
status: implemented
created: 2026-11-30
updated: 2026-11-30
scope: tools/db_dashboard.py and tools/db_dashboard_template.html
related:
  - ../../reports/data-platform/v1-db-dashboard-simplification.md
  - ../../reference/data-platform/database-inspection-guide.md
  - ../../reports/data-platform/v1-catalog-persistence.md
  - ../../reports/data-platform/v1-run-record-persistence.md
---

# 本地数据库仪表盘精简优化

## 目标与边界

改善本地 SQLite 快照的定位和检查效率。保持现有 Python 生成器与单文件 HTML：
离线可打开、只读、不调用 API 或仿真、不增加前端框架和数据库查询能力。
这是按实际使用反馈触发的候选工作，不是当前运行流程的前置项。

## 当前基础

`tools/db_dashboard.py` 和模板已支持知识图谱筛选、主题切换、响应式布局、
Canvas 高 DPI resize、可展开表格，以及运行、目录、发布和来源视图。现有
payload 转义与只读查询边界由 `tests/test_v1_db_dashboard.py` 覆盖。

仍可改善的主要问题是：页面按长文档纵向排列，缺少快速跳转；首屏 hero/KPI
和多层卡片没有突出“检查某类数据”的任务。运行和目录内容较多，但没有证据
表明需要重做其图形交互或引入新的数据字段。

## 实施步骤

只有确认长页面已经影响日常检查时才启动；每一步完成后都应能生成并直接打开
一个可检查的 HTML 快照。

1. **冻结现状契约**：记录现有 CLI 参数、payload 字段、主要区块 ID、筛选
   行为、主题切换和 `</script>` 转义测试；先运行现有 dashboard 测试。
2. **调整页面骨架**：在模板中加入总览和知识图谱、运行、目录、来源的页内
   锚点导航；保留原区块 ID 或同步更新测试与指南，不改变生成器输入输出。
3. **精简首屏**：把 DB 路径、revision、生成时间、离线只读状态和关键计数
   放到紧凑头部；移除不承担任务的 hero 层级，并复用现有主题 token。
4. **按反馈调整分区**：仅处理已观察到的运行/目录分组或空态问题；需要
   新字段时先确认现有 SQL 无法表达，再补最小 payload 字段和对应测试。
5. **响应式与可访问性检查**：检查桌面、窄屏、键盘焦点、表格横向滚动和
   图谱表格替代内容；不因检查方便而引入新的图形依赖。
6. **文档与回退**：更新数据库查看指南，重新生成有数据和空/部分数据快照；
   若导航或布局影响检查效率，回退到上一个模板版本，不改数据库和运行代码。

## 通过门槛

- `tests/test_v1_db_dashboard.py` 及新增的页面 smoke 检查通过。
- CLI 参数和既有 payload 字段语义保持兼容；有数据与空/部分数据快照均能
  通过导航定位各区块，桌面与窄屏下控件、焦点和表格滚动可用。
- 生成 HTML 可脱离仓库服务直接打开，且不产生网络请求或数据库写入。
- 现有知识图谱筛选、run 选择、目录详情和安全嵌入行为保持可用。

## 暂不纳入

- 新 API、在线刷新、数据库写入、订单或仿真控制。
- 前端框架迁移、图谱布局重写、Web Worker、虚拟列表或预设性能阈值。
- 全面重做所有表格、图形和子视图；没有实际使用需求前不增加目录搜索、
  复杂联动、CSV 导出或 URL 状态同步。

## 实施记录（2026-11-30）

按本方案步骤 1–6 完成模板层精简，生成器 CLI 与 payload 字段未改动：

- 新增总览和知识图谱、运行、目录、来源的页内锚点导航与 skip link；
- 用紧凑总览替换大号 hero，首屏集中显示 DB 路径、revision、生成时间、
  离线只读状态和五项关键计数；
- 知识图谱筛选留在知识图谱分区，运行选择移入运行记录分区；
- 增加焦点样式、表格横向滚动约束、窄屏网格 `min-width: 0` 防溢出；
  窄屏隐藏画布分组标题，计数仍由实体类型图和节点表提供；
- 新增页面 smoke 测试，更新数据库查看指南；
- 已生成有数据、空库和仅有 staging 目录的三份快照用于人工检查。

实现与验证细节见
[仪表盘精简优化报告](../../reports/data-platform/v1-db-dashboard-simplification.md)。
回退方式：只回退 `tools/db_dashboard_template.html`，不修改数据库和运行代码。
