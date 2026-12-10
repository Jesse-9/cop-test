"""已提交路径库记录: 版本、自洽性和五臂覆盖 (不需要 CoppeliaSim)."""

from __future__ import annotations

import json

import pytest

from flexible_factory import spec
from flexible_factory.simulation import config as cfg
from flexible_factory.simulation import config_motion as motion_cfg
from flexible_factory.simulation.motion.path_library import (
    SUPPORTED_PATH_RECORD_VERSIONS, PathLibrary, PathRecord, goals_digest)
from flexible_factory.simulation.motion.plan_types import Goal


def _records():
    root = spec.PATH_LIBRARY_ROOT
    if not root.is_dir():
        return []
    records = []
    # These are the committed five-arm PLACING fixtures. Normal real runs also
    # write other phases here; their multi-goal digests cannot be reconstructed
    # with the single "place" Goal used below.
    for path in sorted(root.rglob("PLACING_place/*.json")):
        records.append((path, PathRecord.from_dict(
            json.loads(path.read_text(encoding="utf-8")))))
    return records


def test_committed_path_library_covers_all_arms():
    records = _records()
    if not records:
        pytest.skip("尚未生成 docs/path_library 记录")
    library = PathLibrary(spec.PATH_LIBRARY_ROOT)
    units = set()
    for path, record in records:
        assert record.format_version in SUPPORTED_PATH_RECORD_VERSIONS, path
        assert record.key.phase == "PLACING:place", path
        assert len(record.waypoints) >= 2, path
        assert sum(int(row["waypoint_count"])
                   for row in record.segments) == len(record.waypoints) - 1
        assert library.get_exact(record.key) is not None, path
        units.add(record.key.unit)
    assert units == set(cfg.UNIT_IDS)


def test_committed_placing_digest_matches_current_goal_rows():
    """`goal_rows` 提取不得改变既有记录的目标摘要 (旧记录仍可精确命中).

    旧版记录不保存原始请求 goal; `lock_policy="free"` 的回退计划只记录
    执行段的无锁字段, 无法反推请求摘要. 该测试只覆盖 `lock` 记录;
    新版记录的 `targets` 保存完整请求序列.
    """
    records = _records()
    if not records:
        pytest.skip("尚未生成 docs/path_library 记录")
    checked = 0
    for path, record in records:
        if record.lock_policy != "lock":
            continue
        segment = record.segments[-1]
        goal = Goal(
            "place", list(record.goal_pose), cartesian=True,
            final_contact=record.final_contact,
            strict_orientation=record.strict_orientation,
            allow_final_load_contact=record.allow_final_load_contact,
            lock_joint=segment["lock_joint"],
            lock_tol=(motion_cfg.Q0_LOCK_TOL
                      if segment["lock_tol"] is None
                      else segment["lock_tol"]))
        assert goals_digest([goal]) == record.key.targets_digest, path
        checked += 1
    assert checked >= 1
