"""spec.py — v1 产品级、与仿真无关的稳定标识和版本.

产品版本、工件 schema 版本、场景契约版本和模块命名版本分别编号 (方案 §5.2):
  - ``PRODUCT_VERSION``: 安装包/CLI 版本;
  - ``SCHEMA_VERSION``: manifest 文件结构版本;
  - ``SCENE_CONTRACT_VERSION``: 场景内容/控制契约版本;
  - ``MODULE_NAMING_VERSION``: H 模块 ID 映射与元数据字段版本.

本模块只包含常量, 不导入 CoppeliaSim、文件系统实现或 CLI.
"""

from __future__ import annotations

from pathlib import Path

PRODUCT_NAME = "flexible-factory"
PRODUCT_VERSION = "1.0.0"

# H 模块标识与命名迁移版本 (见 modules.py). 只随 H_MODULE_IDS 映射、模块
# 元数据字段或兼容策略变化递增; 不写入 config_digest, 也不替代产品版本.
MODULE_NAMING_VERSION = "v1_module_naming_20261127"

# manifest 结构版本, 独立于产品版本.
# 2.1 是向后兼容的增量: 新 manifest 增加顶层 ``module`` 元数据; 读取端仍
# 接受 2.0 工件 (见 artifacts.store.SUPPORTED_SCHEMA_VERSIONS).
SCHEMA_VERSION = "2.1"

# 场景契约与各稳定策略版本.
SCENE_CONTRACT_VERSION = "v1_contract_20261103"
SCENE_BUILDER_VERSION = "v1_scene_20261103"
TASK_FLOW_VERSION = "v1_taskflow_20261103"
RESOURCE_POLICY_VERSION = "v1_resources_20261103"
# 阶段 4 纯调度策略版本; 只随候选筛选/排序/选择规则变化递增. 它不属于
# simulation/config.py 的冻结配置摘要, 不改变受保护工件的 config_digest.
# 20261208: 候选筛选增加设备可接单状态 (未知/过期/故障/停用阻止派工).
SCHEDULER_POLICY_VERSION = "v1_scheduler_20261208"
# 设备状态策略版本; 只随状态取值、来源信任、过期判定或证据字段变化递增.
# 只出现在调度快照/报告/事件中, 不写入场景工件 config_digest.
DEVICE_STATE_POLICY_VERSION = "v1_device_state_20261208"
# 未启动工序撤销/重选策略版本; 只随可撤销条件、重选范围或事件语义变化
# 递增. 不写入订单版本或 DAG digest.
REASSIGNMENT_POLICY_VERSION = "v1_reassignment_20261208"
# 订单自主编排策略版本; 只随 planner 搜索空间/选择规则/explain 语义变化
# 递增. 版本写入订单版本元数据, 不改变场景工件 config_digest.
# 20261121b: 增加场景 profile 过滤与直接来料 join (assembly_mvp).
ORDER_PLANNER_POLICY_VERSION = "v1_planner_20261121b"
# 场景 profile 能力目录版本; 只随 profile 判定/能力过滤规则变化递增.
# 20261127: profile 增加 devices 只读设备实例投影.
# 它不写入订单 DAG digest, 也不是工件 config_digest 的一部分.
SCENE_PROFILE_VERSION = "v1_scene_profile_20261127"
# 扩展场景设备增删预检策略版本; 只随 removed_device_ids/候选可用性语义变化
# 递增. 它不写入工件、订单或数据库, 只出现在预检报告.
SCENARIO_EXTENSION_POLICY_VERSION = "v1_scenario_extension_20261127"
# 声明式场景文件版本; 只随场景 JSON 字段/默认值/校验语义变化递增.
# 20261128b: ``path_reuse`` 省略时默认 CACHE_THEN_PLAN (上一版默认 off).
SCENARIO_SPEC_VERSION = "v1_scenario_20261128b"
# 订单方案目录版本; 只随内置 OrderVariant 定义/生成/分类规则变化递增.
# 方案创建仍生成普通订单, 不写入 OrderSpec 或 DAG digest.
ORDER_VARIANT_VERSION = "v1_order_variants_20261122"
# 订单运行车队固定分工策略版本; 只随 single/dual 分工表或已验证组合变化
# 递增. 版本写入订单运行元数据, 不写入订单版本或 DAG digest.
FLEET_POLICY_VERSION = "v1_fleet_20261119"
# 运行边界有限批次输入版本; 只随 profile 表或校验规则变化递增. 批次只
# 影响单次运行, 不写入场景/manifest, 也不改变冻结的 config_digest.
BATCH_INPUT_VERSION = "v1_batch_20261105"
# 运行录像版本; 只随抽帧/编码/元数据语义变化递增. 录制是运行旁路,
# 不写入场景工件、订单版本或 DAG digest.
RECORDING_VERSION = "v1_recording_20261124"
AGV_ROUTE_VERSION = "v1_agv_route_20261103"
MATERIAL_MODEL_VERSION = "v1_materials_20261103"
METRICS_VERSION = "v1_metrics_20261103"

# 冻结的工件契约 ID. 这些值写入受保护 v1 工件的 manifest 并参与
# config_digest, 因此有意保留历史类名; 新代码的规范模块标识见
# modules.H_MODULE_IDS. 修改这些值需要新的 SCENE_CONTRACT_VERSION 和新工件.
CONTROLLER_ID = ("flexible_factory.simulation.unit_controller."
                 "Stage4UnitController")
COORDINATOR_ID = ("flexible_factory.application.coordinator."
                  "Stage4Coordinator")
RUNNER_ID = "flexible_factory.application.run.run_v1"

LAYOUT_NAME = "L5_UFLOW"

# 工件命名空间与默认输出位置.
ARTIFACT_ROOT = Path("docs") / "scene_artifacts"
REPORT_DIR = Path("docs") / "implementation" / "runs"
# 固定动作关节路径库: 独立于 .ttt/场景工件, 不作为受保护工件校验.
PATH_LIBRARY_ROOT = Path("docs") / "path_library"
DEFAULT_LOG_FILE = "flexible_factory.log"

# 目录数据库默认位置: 本地运行数据, 不写入受保护的场景工件目录.
CATALOG_DB = Path("var") / "catalog" / "catalog.db"

# 运行录像默认位置: 本地运行产物, 不写入受保护的场景工件目录.
RECORDING_DIR = Path("var") / "recordings"

# CoppeliaSim 内置模型 (与已有实测基线一致; 不随 v1 改名).
MODEL_BASE = r"C:\Program Files\CoppeliaRobotics\CoppeliaSimEdu\models"
MODEL_PATHS = {
    "conveyor": "equipment/conveyors/generic conveyor (belt).ttm",
    "ur5": "robots/non-mobile/UR5.ttm",
    "suction_pad": "components/grippers/suction pad.ttm",
    "pioneer_p3dx": "robots/mobile/pioneer p3dx.ttm",
}
