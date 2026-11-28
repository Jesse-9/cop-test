"""application.ports — 应用层跨边界窄契约.

本包只定义不可变运行快照 DTO 与端口 Protocol，不导入 persistence、
simulation 或任何具体适配器实现。端口由用例/runner 消费，由持久化或仿真
适配器实现；契约数据不携带 SQLAlchemy session、CoppeliaSim handle 或
协调器引用。
"""

from __future__ import annotations

from .run_recorder import (RUN_SNAPSHOT_VERSION, SNAPSHOT_LEGACY_PHASE,
                           SNAPSHOT_MODULE_ID, SNAPSHOT_MODULE_NAME,
                           DeviceSnapshot, GenealogyEdge, MaterialSnapshot,
                           OperationSnapshot, RecordResult,
                           RecordStartResult, ResourceEventSnapshot,
                           RunEventSnapshot, RunRecorderPort, RunSnapshot)

__all__ = [
    "RUN_SNAPSHOT_VERSION",
    "SNAPSHOT_LEGACY_PHASE",
    "SNAPSHOT_MODULE_ID",
    "SNAPSHOT_MODULE_NAME",
    "DeviceSnapshot",
    "GenealogyEdge",
    "MaterialSnapshot",
    "OperationSnapshot",
    "RecordResult",
    "RecordStartResult",
    "ResourceEventSnapshot",
    "RunEventSnapshot",
    "RunRecorderPort",
    "RunSnapshot",
]