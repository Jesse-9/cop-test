# 场景文件

本目录保存声明式场景输入 `scenarios/<scenario_id>.json`。它不是 Python 包，
不参与 `config_digest()`/`layout_digest()`，也不改写场景工件、订单版本或 DAG
digest。

- 格式与 CLI：见[CLI 参数手册](../docs/wiki/98-ProjectUsage/CLI_REFERENCE.md#场景文件)；
- 使用流程：见[项目使用指南](../docs/wiki/98-ProjectUsage/USAGE.md#场景文件scenario)；
- 校验：`flexible-factory scenario validate --file <path> --json`；
- 运行：`flexible-factory scenario run --file <path>`，复用现有订单 runner。

`artifact_id` 必须指向已存在的 v1 工件；修改工件后应更新场景文件的
`artifact_id`。`devices.add` 只激活已登记、已绑定且 alias 存在于工件 manifest
的实例；新设备 ID 的物理绑定和 adapter 仍需 `H-simulation` 实现。
`devices.remove` 是本次运行的逻辑删除，不删除工件对象或数据库事实。
