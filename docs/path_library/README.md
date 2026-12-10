# 固定动作路径库

本目录保存已通过现有规划器最终复核的固定动作关节路径，供
`PathReusePolicy` 在**场景/机器人/工具/载荷/起点/目标序列/运动配置版本**
完全一致时回放。它不是场景工件，不包含 CoppeliaSim 句柄、运行期 context 或
会话对象；删除单个记录只会让对应动作回退到在线规划。

## 目录与版本

```text
docs/path_library/<scene-slug>/<phase-slug>/<path-id>.json
```

- 记录版本：`v1_path_record_20261128`（新增可选 `targets` 完整目标序列）。
- 兼容读取：`v1_path_record_20261121` 旧记录仍可精确回放，但不再写入；
  下一次 `PLAN_ONLY` 导出（或 `CACHE_THEN_PLAN` 未命中回退）会以新版本
  覆盖同键记录。
- 策略版本：`v1_path_reuse_20261128`（写入 `plan.replay`，不改变工件）。
- `<scene-slug>` 来自场景工件 ID，例如
  `v1/L5_UFLOW/v005_20261117_110924` → `v1_L5_UFLOW_v005_20261117_110924`。
- `<phase-slug>` 是“执行状态:路径变体”，例如
  `PLACING_place`、`APPROACHING_approach`、`LIFTING_cartesian`、
  `TRANSFERRING_horizontal_direct`、`RETREATING_retreat`。
  冒号、加号等非 `[0-9A-Za-z_.-]` 字符在目录名中转为 `_`。
- `<path-id>` 是精确匹配键的 SHA-256 前缀。

`phase` 与目标摘要一起进入精确键；同一阶段的不同候选（直线/绕行/关节
回退）使用不同 phase，不会共用记录。覆盖的最终执行阶段为
`APPROACHING`、`LIFTING`、`TRANSFERRING`、`PLACING`、`RETREATING`；
影子规划、A 臂 pre_pick 分支 lookahead 和仅用于候选评估的路径不读不写
路径库。

## 生成与写回

`CACHE_THEN_PLAN`（CLI/API/订单/场景文件默认）在未命中时在线规划；规划
成功只生成挂起记录，控制器完成该动作现有阶段复核后才调用
`PathReusePolicy.commit(plan)` 原子写入。被丢弃的候选、阶段复核失败或
规划失败的计划不落库；回放命中不重复生成记录。

`PLAN_ONLY` 仍只做在线规划并在阶段接受后导出，用于预热或离线采集；
`CACHE_ONLY` 既不规划也不写入，未命中按 `PATH_REPLAY_MISS` 失败。

本目录在 `.gitignore` 中整体忽略，仓库内已跟踪的记录是显式测试夹具。真实
运行写回的新记录只保留在本地，不随代码提交；需要发布新夹具时显式执行
`git add -f`。

```text
# 默认 CACHE_THEN_PLAN: 首次运行在线规划并写回, 之后命中回放
uv run flexible-factory run --artifact v1/L5_UFLOW/v005_20261117_110924 \
  --scenario full_flow --run-records off --out-dir docs/implementation/runs

# 只生成缓存 (不改执行参数)
uv run flexible-factory run --artifact v1/L5_UFLOW/v005_20261117_110924 \
  --scenario full_flow --path-reuse PLAN_ONLY \
  --path-library-root docs/path_library --run-records off

# 固定动作回归: 只回放
uv run flexible-factory run --artifact v1/L5_UFLOW/v005_20261117_110924 \
  --scenario full_flow --path-reuse CACHE_ONLY \
  --path-library-root docs/path_library --run-records off

# 关闭路径复用
uv run flexible-factory run --artifact v1/L5_UFLOW/v005_20261117_110924 \
  --scenario full_flow --path-reuse off
```

## 失效与限制

- 任一 key 字段变化即未命中：场景工件、阶段/变体、臂、工具杯口半径、
  载荷、起始关节摘要、目标序列摘要、运动配置版本。
- B/D 的放置目标是 AGV 实测托盘位姿；托盘有厘米级变化时精确记录不会
  命中，`CACHE_THEN_PLAN` 自动回退在线规划。本方案不保存托盘相对路径，
  也不做路径平移/局部修复。
- 实机 dual `full_flow` 对照（v005，2026-11-29）第二次运行 49 次查找中
  15 次回放；`APPROACHING`/`LIFTING` 因实测抓取位姿和起点变化全部回退，
  `PLACING`/`RETREATING` 命中较高。命中率依赖实测重复性，不外推到其他
  工件或批次。
- 多目标/多段记录按原段边界回放；回放时按当前 goal 重建逐 waypoint
  接触/姿态上下文，接近段不会继承抓取段的接触许可。
- 回放仍经过原 `JointStreamExecutor` 的逐步碰撞、关节偏差、超时和腕部
  分支联锁；转运回放还重新执行水平高度/姿态复核。记录不得包含句柄或
  旧运行期状态，回放不得取消执行期联锁。
- 路径库根目录不得位于 `docs/scene_artifacts/`。

## 验证

```text
python -m pytest -q tests/test_v1_path_library_artifacts.py \
  tests/test_v1_motion_path_reuse.py tests/test_v1_path_reuse_options.py
```

`test_v1_path_library_artifacts.py` 逐条加载本目录 JSON，校验记录版本、
段点数、有限数值和自洽性，并断言 A–E 五臂均有 `PLACING` 记录。焦点仿真
对照使用 `FLEXIBLE_FACTORY_SIM=1 python -m pytest -q
tests/test_v1_stage2_arm_sim.py -k path_reuse -s`。