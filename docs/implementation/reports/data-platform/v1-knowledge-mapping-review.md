---
title: v1 知识到目录语义映射审查清单实施报告
type: report
status: review
created: 2026-11-30
updated: 2026-11-30
scope: persistence knowledge_mapping / knowledge CLI / 阶段 5.1 输入
related:
  - ../../archive-plans/data-platform/resource-catalog-database-and-knowledge-graph.md
  - ../../plans/data-platform/resource-catalog-database-and-knowledge-graph-remaining.md
  - v1-knowledge-graph-import.md
  - v1-catalog-persistence.md
---

# v1 知识到目录语义映射审查清单实施报告

本报告记录
[资源目录数据库化与知识图谱方案](../../archive-plans/data-platform/resource-catalog-database-and-knowledge-graph.md)
阶段 5.1 的只读输入准备。方案阶段 0–5 已按既有报告实现；本报告只新增
“从已发布知识生成人工语义映射清单”的能力，**不声称**来源知识已能自动
生成或发布可执行 recipe。

## 1. 边界

- 只读取 `status = published` 的知识抽取；staging 先按现有流程审核发布。
- 只读数据库，不创建 `catalog_release`，不修改知识实体/关系状态。
- 不推断 Operation 顺序、Action 语义、Parameter 类型或 Capability 对应；
  所有条目保持 `unresolved`，等待人工确认。
- 产品 BOM（`INCLUDES`）与 `MaterialRegistry` 运行时 UID 谱系仍是不同事实；
  `INSTALLED_ON` 只作为场景绑定来源证据，不替代 alias/布局/IK/碰撞校验。

## 2. 代码落点

| 模块 | 内容 |
|---|---|
| `persistence/knowledge_mapping.py`（新增） | 已发布抽取 → 确定性审查清单；目标侧 allowlist 与缺失说明 |
| `persistence/knowledge.py`（修改） | 抽取选择函数改为公开的 `selected_extraction()`，供只读查询复用 |
| `application/knowledge.py`（修改） | `mapping_review()` 用例封装 |
| `cli.py`（修改） | `knowledge mapping [--extraction-id] [--out]` |
| `tests/test_v1_knowledge_mapping.py`（新增） | 操作/动作/参数/能力、确定性、只读、staging 拒绝、CLI 与 UTF-8 输出 |

清单内容：

- 抽取与来源元数据、实体/关系计数与状态；
- 目标侧已发布目录、设备/能力、区域/资源、现有工序、工步模板、
  完成验证器和执行器 allowlist；
- 每个 Operation：Action、经 Action 关联的 Parameter、Goal、AFTER 入/出边、
  源属性与来源定位；
- 每个 Action / Parameter / Capability 的消费者与来源定位；
- `INCLUDES` 和 `INSTALLED_ON` 边（上限 200，超出标记 truncated）；
- `review_required=true`、`catalog_release_generated=false` 和固定说明。

Operation/Action/Parameter/Capability 每条记录包含
`mapping.status=unresolved`、`automatic=false`、`target=null`、
`reviewer=null`、`reviewed_at=null` 和 `missing` 原因；产品结构与场景绑定
证据以顶层 `status`/`missing` 标注。人工确认后如何把决策转成 catalog
staging 仍是后续工作，不在本报告范围。

## 3. 运行方式

```powershell
# 输出到 stdout
uv run flexible-factory knowledge mapping `
  --db .\var\catalog\catalog.db `
  --extraction-id <published_extraction_id>

# 写入 UTF-8 审查清单，避免 Windows 控制台编码影响中文内容
uv run flexible-factory knowledge mapping `
  --db .\var\catalog\catalog.db `
  --out .\docs\implementation\runs\knowledge_mapping_review.json
```

`--out` 只写 JSON 文件并打印摘要；不传时直接输出完整 JSON。

## 4. 验证记录

| 项目 | 结果 |
|---|---|
| 新增映射测试 | 6 passed |
| 数据平台组合（目录/知识/映射/运行记录/边界/仪表盘） | 72 passed |
| 全量纯测试 | 935 passed / 8 skipped |
| 真实 SQLite 知识抽取 | `ext_84992b7bf206e20dc529`，published，222 实体/384 关系 |
| 真实清单计数 | 12 Operation、7 Action、9 Parameter、4 Capability；131 条 INCLUDES、5 条 INSTALLED_ON |
| 目标目录 | `rel_v1_process_20261114a_20261114_042913` / `v1_process_20261114a` |
| 清单输出 | `docs/implementation/runs/knowledge_mapping_review.json`（UTF-8） |
| 只读检查 | 调用前后 `catalog_release`、知识和抽取状态不变 |
| 确定性 | 同一抽取连续两次输出完全一致 |

未执行：人工确认任何 Operation/Action/Parameter/Capability 映射；生成或发布
来源知识对应的 catalog staging release；真实 `full_flow` 联合验收。真实清单
位于被 Git 忽略的 `docs/implementation/runs/`，不作为正式验收证据。

## 5. 后续门槛

1. 选定一个明确产品/工艺目标，由维护者填写 `target`、`reviewer`、
   `reviewed_at` 和映射目标；未知 Action/Parameter 保持 unresolved。
2. 将人工确认结果转换为普通 catalog staging release，执行现有
   `ProcessCatalog.validate()`、设备绑定、场景 alias/布局/资源和工步
   allowlist 校验；任何未解析项阻止发布。
3. 知识发布与目录发布保持独立；失败时保留旧发布版本。
4. 需要证明物理可行性时，按
   [候选改进方案](../../plans/data-platform/resource-catalog-database-and-knowledge-graph-remaining.md)
   执行联合运行验收并留存正式证据。

## 6. 回退

删除 `knowledge_mapping.py`、`knowledge mapping` 子命令和测试即可移除本能力；
数据库 schema、知识发布状态和目录发布指针均未被本能力写入。