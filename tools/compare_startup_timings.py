"""compare_startup_timings.py — 汇总启动计时 JSON 的 A/B 中位数与波动.

用法 (仓库根目录)::

    python tools/compare_startup_timings.py \
        --group load=docs/implementation/runs/startup_ab/load_*.json \
        --group noload=docs/implementation/runs/startup_ab/noload_*.json \
        --out docs/implementation/runs/startup_ab/summary.json

只读取 ``tools/measure_startup_stages.py`` 生成的 JSON, 不连接 CoppeliaSim。
每组建议至少 3 次, 同机交替运行 ``load`` 与 ``--no-load``; 本工具按
min/median/max/总体标准差汇总 ``startup_total_wall_s``、各阶段、清理和
``derived`` 字段, 并检查同组运行的环境摘要是否一致。含 ``error`` 的运行
默认排除并在 JSON 中列出。

A/B 语义: ``load`` = manifest/摘要 + ``sim.loadScene`` + adopt;
``noload`` = 已加载场景上的 adopt + 启动点校验, 用于把 ``loadScene``
与 ``adopt_flow_scene`` 的耗时分开。单位秒, 保留四位小数。
"""

from __future__ import annotations

import argparse
import glob
import json
import statistics
from datetime import datetime
from pathlib import Path

_ENV_KEYS = ("simulator", "config_digest", "layout_digest", "artifact_id",
             "artifact_layout_digest", "manifest_digest")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _parse_group(spec: str) -> tuple[str, list[Path]]:
    name, sep, raw = spec.partition("=")
    name = name.strip()
    if not sep or not name:
        raise SystemExit(f"--group 需要 NAME=PATH[,PATH...]: {spec!r}")
    paths: list[Path] = []
    for token in (item.strip() for item in raw.split(",")):
        if not token:
            continue
        matches = sorted(glob.glob(token))
        if not matches:
            path = Path(token)
            if path.is_dir():
                matches = sorted(str(item) for item in path.glob("*.json"))
            elif path.exists():
                matches = [str(path)]
        paths.extend(Path(item) for item in matches)
    unique = sorted(dict.fromkeys(paths))
    if not unique:
        raise SystemExit(f"分组 {name!r} 没有匹配到 JSON: {raw!r}")
    return name, unique


def _metrics(run: dict) -> dict[str, float]:
    """把一次运行展开成扁平指标; 同名阶段重叠加总 (如五台 IK)."""
    out: dict[str, float] = {}

    def add(name: str, value) -> None:
        try:
            out[name] = out.get(name, 0.0) + float(value)
        except (TypeError, ValueError):
            pass

    add("startup_total_wall_s", run.get("startup_total_wall_s"))
    for row in run.get("stages") or []:
        add(str(row.get("stage") or ""), row.get("seconds"))
    for row in run.get("cleanup") or []:
        add(str(row.get("stage") or ""), row.get("seconds"))
    for key, value in (run.get("derived") or {}).items():
        if key != "basis":
            add(f"derived.{key}", value)
    return out


def _aggregate(values: list[float]) -> dict:
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "min": round(ordered[0], 4),
        "median": round(statistics.median(ordered), 4),
        "max": round(ordered[-1], 4),
        "stdev": round(statistics.pstdev(ordered), 4),
        "values": [round(value, 4) for value in values],
    }


def _group_summary(name: str, paths: list[Path]) -> dict:
    included: list[dict] = []
    excluded: list[dict] = []
    for path in paths:
        try:
            run = _read(path)
        except Exception as exc:
            excluded.append({"file": str(path),
                             "reason": f"{type(exc).__name__}: {exc}"})
            continue
        if run.get("error"):
            excluded.append({"file": str(path), "reason": "run error"})
            continue
        if run.get("startup_total_wall_s") is None:
            excluded.append({"file": str(path), "reason": "missing total"})
            continue
        included.append({"file": str(path), "run": run})

    metrics: dict[str, dict] = {}
    values_by_metric: dict[str, list[float]] = {}
    for item in included:
        for metric, value in _metrics(item["run"]).items():
            values_by_metric.setdefault(metric, []).append(value)
    for metric, values in sorted(values_by_metric.items()):
        metrics[metric] = _aggregate(values)

    first = included[0]["run"] if included else {}
    environment = {key: first.get(key) for key in _ENV_KEYS}
    environment_consistent = bool(included) and all(
        json.dumps(item["run"].get(key), sort_keys=True,
                   ensure_ascii=False)
        == json.dumps(first.get(key), sort_keys=True, ensure_ascii=False)
        for item in included for key in _ENV_KEYS)
    reported_leftover = [item["run"].get("leftover") for item in included
                         if "leftover" in item["run"]]
    leftovers = (sorted({tuple(row or []) for row in reported_leftover})
                 if reported_leftover else None)
    reported_cleanup = [item["run"].get("cleanup_ok") for item in included
                        if "cleanup_ok" in item["run"]]
    cleanup_ok = (all(value is True for value in reported_cleanup)
                  if reported_cleanup else None)
    return {
        "files": [str(path) for path in paths],
        "included": [item["file"] for item in included],
        "excluded": excluded,
        "n": len(included),
        "metrics": metrics,
        "environment": environment,
        "environment_consistent": environment_consistent,
        "leftover": ([list(row) for row in leftovers]
                     if leftovers is not None else None),
        "cleanup_ok": cleanup_ok,
    }


def _compare(baseline: str, groups: dict[str, dict]) -> dict:
    base = groups[baseline]["metrics"]
    out: dict[str, dict] = {}
    for name, group in groups.items():
        if name == baseline:
            continue
        rows: dict[str, dict] = {}
        for metric in sorted(set(base) | set(group["metrics"])):
            left = base.get(metric, {}).get("median")
            right = group["metrics"].get(metric, {}).get("median")
            if left is None or right is None:
                continue
            delta = round(right - left, 4)
            rows[metric] = {
                "baseline_median": left,
                "median": right,
                "delta_s": delta,
                "delta_pct": (round(100.0 * delta / left, 2)
                              if left else None),
            }
        out[name] = rows
    return {"baseline": baseline, "groups": out}


def _print_summary(payload: dict) -> None:
    groups = payload["groups"]
    print(f"{'group':<10} {'n':>2} {'wall median':>12} {'min':>9} "
          f"{'max':>9} {'stdev':>8}  cleanup")
    for name, group in groups.items():
        wall = group["metrics"].get("startup_total_wall_s") or {}
        print(f"{name:<10} {group['n']:>2} "
              f"{wall.get('median', float('nan')):>12.3f} "
              f"{wall.get('min', float('nan')):>9.3f} "
              f"{wall.get('max', float('nan')):>9.3f} "
              f"{wall.get('stdev', float('nan')):>8.3f}  "
              f"{group['cleanup_ok']}")

    comparison = payload["comparison"]
    print(f"\n中位数相对 {comparison['baseline']!r} (秒):")
    key_metrics = (
        "startup_total_wall_s", "artifact_load", "profile.load_scene",
        "profile.adopt_stage4_scene", "prepare_start_validation",
        "build_components", "cleanup.runtime_destroy",
        "derived.load_scene_s", "derived.adopt_total_s",
        "derived.artifact_load_other_s",
        "derived.prepare_start_validation_other_s",
    )
    for name, rows in comparison["groups"].items():
        print(f"\n[{name}]")
        for metric in key_metrics:
            row = rows.get(metric)
            if row is None:
                continue
            pct = ("" if row["delta_pct"] is None
                   else f" ({row['delta_pct']:+.1f}%)")
            print(f"  {metric:<42} {row['median']:>9.3f}  "
                  f"delta={row['delta_s']:>+8.3f}{pct}")
    for name, group in groups.items():
        if not group["environment_consistent"]:
            print(f"[WARN] 分组 {name!r} 的 simulator/config/layout/artifact "
                  "摘要不一致", flush=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="汇总 startup_timing JSON 的 A/B 中位数与波动")
    parser.add_argument("--group", action="append", default=[],
                        metavar="NAME=PATH[,PATH...]",
                        help="可重复; PATH 支持逗号分隔、目录或 glob")
    parser.add_argument("--baseline", default="",
                        help="对比基线组名; 默认第一组")
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    if len(args.group) < 2:
        raise SystemExit("至少需要两个 --group 才能做 A/B 汇总")

    groups: dict[str, dict] = {}
    for spec in args.group:
        name, paths = _parse_group(spec)
        if name in groups:
            raise SystemExit(f"分组名重复: {name!r}")
        groups[name] = _group_summary(name, paths)
    baseline = args.baseline or next(iter(groups))
    if baseline not in groups:
        raise SystemExit(f"未知基线分组: {baseline!r}")

    payload = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "groups": groups,
        "comparison": _compare(baseline, groups),
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2,
                              sort_keys=True), encoding="utf-8")
    _print_summary(payload)
    print(f"[OK] 结果写入 {out}")
    return 1 if any(group["n"] == 0 for group in groups.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())