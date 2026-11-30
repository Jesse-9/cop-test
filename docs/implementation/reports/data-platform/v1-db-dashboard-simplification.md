---
title: v1 本地数据库仪表盘精简优化报告
type: report
status: review
created: 2026-11-30
updated: 2026-11-30
scope: tools/db_dashboard.py and tools/db_dashboard_template.html
related:
  - ../../archive-plans/data-platform/db-dashboard-optimization.md
  - ../../reference/data-platform/database-inspection-guide.md
  - v1-catalog-persistence.md
  - v1-run-record-persistence.md
---

# v1 本地数据库仪表盘精简优化报告

本报告记录
[本地数据库仪表盘精简优化方案](../../archive-plans/data-platform/db-dashboard-optimization.md)
的实施结果。改动只在单文件 HTML 模板和页面 smoke 测试；生成器 CLI、payload
字段、SQLite 只读查询和运行/目录代码未改动。

## 1. 改动范围

| 项目 | 内容 |
|---|---|
| `tools/db_dashboard_template.html` | 总览、页内导航、分区重排、响应式和焦点样式；未增加外部资源或图形依赖 |
| `tests/test_v1_db_dashboard.py` | 保留 payload 转义和真实库读取测试；新增锚点、控件 ID、自包含和空/部分数据 smoke 检查 |
| `docs/implementation/reference/data-platform/database-inspection-guide.md` | 更新仪表盘能力与导航说明 |
| 规划归档 | 方案移入 `archive-plans/data-platform/`，状态改为 implemented |

`tools/db_dashboard.py` 未修改：`--db`、`--out`、`--runs-limit`、`--open`
和 `build_payload()` 返回字段保持原语义。

## 2. 页面骨架与首屏

- 顶部保留标题、离线说明和主题切换；总览卡片集中显示：
  DB 路径、`alembic_version` revision、生成时间和“只读 · 离线”状态。
- 五项关键计数：知识实体、关系、运行记录、最近运行状态、已发布目录版本。
  最近运行日期仍可在运行记录分区查看，避免总览重复长文本。
- 原大号 hero 与四张 KPI 卡片已移除；主题 token、卡片边距和字体层级复用
  现有样式。
- 新增 sticky 分区导航：总览、知识图谱、运行记录、工艺目录、来源与抽取；
  对应区块使用 `overview`、`knowledge`、`runs`、`catalog`、`sources` 锚点。
  原有筛选、图谱、运行、目录、来源控件 ID 保持不变。
- 知识图谱筛选（实体类型、搜索）留在知识图谱分区；运行选择移入运行记录
  卡片头部，与 Q1–Q4 内容相邻。筛选和运行选择行为不变。

## 3. 响应式与可访问性

- 增加 skip link、统一 `:focus-visible` 轮廓和锚点 `scroll-margin-top`。
- 网格与卡片补充 `min-width: 0`，避免宽表格把页面撑出视口；表格仍在
  `.table-scroll` 内独立横向滚动。
- 390 px 移动视口下页面 `scrollWidth` 与视口一致；画布分组标题在窄屏
  隐藏（六个标题会重叠），类型计数仍由实体类型条形图和节点表提供。
- 图谱继续使用 canvas + 可展开节点/关系表；未引入新的前端依赖、Web Worker
  或图形库。
- 主题切换仍使用 `cop-test-db-theme` localStorage 键；页面不产生网络请求、
  不执行数据库写入。

## 4. 契约冻结

| 契约 | 状态 |
|---|---|
| CLI 参数与默认值 | 未改 |
| payload 顶层字段与 `knowledge`/`catalog`/`runs` 结构 | 未改 |
| 现有控件 ID（`type-filter`、`run-filter`、`search`、`graph-canvas`、`run-body`、`catalog-body`、`source-body` 等） | 未改 |
| 主题切换键与行为 | 未改 |
| payload `</script>` 转义 | 既有测试继续通过 |
| 新增内容 | 仅模板中的锚点/总览节点和对应 smoke 测试 |

## 5. 验证记录

| 项目 | 结果 |
|---|---|
| `tests/test_v1_db_dashboard.py` | 6 passed |
| 数据平台组合（目录/知识/映射/运行记录/边界/仪表盘） | 72 passed |
| 全量纯测试 | 935 passed / 8 skipped |
| 有数据快照 | `docs/implementation/runs/db_dashboard.html`，222 实体/384 关系/最近 10 条运行 |
| 空库快照 | 初始化后未导入目录，页面可生成并保留空态/导航 |
| 部分数据快照 | 仅有 staging release、无 published 目录，页面可生成并显示发布空态 |
| 无外部资源 | 页面无 `<script src>`、`<link>`、`fetch`、`XMLHttpRequest`、WebSocket |
| 桌面浏览器检查 | Chrome headless 1440 px；知识图谱、实体/谓词、运行、目录、来源均已渲染 |
| 移动视口检查 | CDP 390×1200；`innerWidth=390`、`scrollWidth=390`，无横向页面溢出 |
| 控制台检查 | 有数据/空库/部分数据快照均无 JS 异常或警告 |

未执行：由使用者手工打开的长时间交互检查、真实浏览器打印/缩放检查、
自动化视觉回归。快照位于被 Git 忽略的 `docs/implementation/runs/`，不作为
正式验收证据。

## 6. 回退

只回退 `tools/db_dashboard_template.html` 即可恢复旧页面；生成器、数据库、
运行记录和场景工件均不受影响。若导航或布局影响检查效率，按方案 §实施步骤 6
回退模板，不修改数据库和运行代码。