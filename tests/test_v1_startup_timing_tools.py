"""启动计时工具的纯逻辑测试 (不连接 CoppeliaSim)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]


def _load(name: str, relative: str):
    spec = importlib.util.spec_from_file_location(
        name, _ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


measure = _load("measure_startup_stages",
                "tools/measure_startup_stages.py")
compare = _load("compare_startup_timings",
                "tools/compare_startup_timings.py")


def test_timings_records_nested_parent():
    timings = measure.Timings()
    with timings.time("artifact_load"):
        with timings.time("profile.load_scene"):
            pass
        with timings.time("profile.adopt_stage4_scene"):
            pass
    with timings.time("prepare_start_validation"):
        with timings.time("profile.ensure_scene"):
            with timings.time("profile.adopt_stage4_scene"):
                pass

    parents = {row["stage"]: row["parent"] for row in timings.rows}
    assert parents["profile.load_scene"] == "artifact_load"
    assert parents["profile.ensure_scene"] == "prepare_start_validation"
    adopt_parents = [row["parent"] for row in timings.rows
                     if row["stage"] == "profile.adopt_stage4_scene"]
    assert adopt_parents == ["artifact_load", "profile.ensure_scene"]


def test_derive_stage_relations_load_path():
    rows = [
        {"stage": "profile.load_scene", "seconds": 2.0,
         "parent": "artifact_load"},
        {"stage": "profile.adopt_stage4_scene", "seconds": 10.0,
         "parent": "artifact_load"},
        {"stage": "artifact_load", "seconds": 14.0, "parent": ""},
    ]
    derived = measure._derive_stage_relations(rows)
    assert derived["load_scene_s"] == 2.0
    assert derived["adopt_total_s"] == 10.0
    assert derived["artifact_load_minus_adopt_s"] == 4.0
    assert derived["artifact_load_other_s"] == 2.0


def test_derive_stage_relations_noload_path():
    rows = [
        {"stage": "profile.adopt_stage4_scene", "seconds": 20.0,
         "parent": "profile.ensure_scene"},
        {"stage": "profile.ensure_scene", "seconds": 20.5,
         "parent": "prepare_start_validation"},
        {"stage": "profile.validate_artifact", "seconds": 2.0,
         "parent": "prepare_start_validation"},
        {"stage": "prepare_start_validation", "seconds": 23.0, "parent": ""},
    ]
    derived = measure._derive_stage_relations(rows)
    assert derived["adopt_in_ensure_scene_s"] == 20.0
    assert derived["ensure_scene_other_s"] == 0.5
    assert derived["prepare_start_validation_other_s"] == 0.5


def test_print_table_handles_derived_and_leftover(capsys):
    rows = [{"stage": "artifact_load", "seconds": 4.0,
             "parent": "", "note": ""}]
    measure._print_table(rows, 4.0, [], {"load_scene_s": 1.0}, [])
    out = capsys.readouterr().out
    assert "load_scene_s" in out
    assert "leftover_after_cleanup" in out


def _write_run(path: Path, total: float, *, error: str = "") -> Path:
    run = {
        "startup_total_wall_s": total,
        "stages": [{"stage": "artifact_load", "seconds": 4.0,
                    "parent": ""}],
        "cleanup": [{"stage": "cleanup.runtime_destroy", "seconds": 1.0}],
        "derived": {"load_scene_s": 1.0},
        "leftover": [],
        "cleanup_ok": True,
        "simulator": {"product_version": "4.10.0.0"},
        "config_digest": "config",
        "layout_digest": "layout",
        "artifact_id": "v1/test",
        "artifact_layout_digest": "layout",
        "manifest_digest": "manifest",
    }
    if error:
        run["error"] = error
    path.write_text(json.dumps(run), encoding="utf-8")
    return path


def test_group_summary_medians_and_exclusions(tmp_path):
    first = tmp_path / "load_1.json"
    second = tmp_path / "load_2.json"
    failed = tmp_path / "load_3.json"
    _write_run(first, 10.0)
    _write_run(second, 12.0)
    _write_run(failed, 99.0, error="boom")

    group = compare._group_summary("load", [first, second, failed])
    assert group["n"] == 2
    assert [Path(item["file"]).name
            for item in group["excluded"]] == ["load_3.json"]
    wall = group["metrics"]["startup_total_wall_s"]
    assert wall["median"] == 11.0
    assert wall["min"] == 10.0
    assert wall["max"] == 12.0
    assert wall["stdev"] == 1.0
    assert group["metrics"]["derived.load_scene_s"]["median"] == 1.0
    assert group["cleanup_ok"] is True
    assert group["leftover"] == [[]]
    assert group["environment_consistent"] is True


def test_compare_uses_baseline_median(tmp_path):
    baseline = compare._group_summary(
        "load", [_write_run(tmp_path / "a.json", 10.0)])
    other = compare._group_summary(
        "noload", [_write_run(tmp_path / "b.json", 12.0)])
    report = compare._compare("load", {"load": baseline, "noload": other})
    row = report["groups"]["noload"]["startup_total_wall_s"]
    assert row["baseline_median"] == 10.0
    assert row["median"] == 12.0
    assert row["delta_s"] == 2.0
    assert row["delta_pct"] == 20.0