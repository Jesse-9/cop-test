"""Enumerate the registered process combinations and optionally record real runs.

Use the normal order API so orders, node snapshots and videos remain visible in
the workbench. The two APIs must share the same catalog database; their artifact
roots select the full_flow baseline and assembly_mvp experiment respectively.
Only one simulation is started at a time.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


def request(base: str, path: str, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = Request(base.rstrip("/") + "/api" + path, data=data,
                  headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        raise RuntimeError(exc.read().decode("utf-8")) from exc


def write_manifest(path: Path, manifest: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    lines = ["# 工序组合仿真录像", "",
             f"批次：`{manifest['batch_id']}`；每个方案数量为 1，单车，逐个运行。",
             "", "| 方案 | 工序组合 | 场景 | 运行结果 | 录像 | 运行记录 |",
             "|---|---|---|---|---|---|"]
    for row in manifest["combinations"]:
        recording = row.get("recording") or {}
        run_id = row.get("run_id", "")
        link = f"[打开]({row['frontend_url']})" if run_id else "待运行"
        branches = [" → ".join(branch["template_ids"]) for branch in row["branches"]]
        combination = " + ".join(f"({branch})" for branch in branches)
        if row.get("join_template_id"):
            combination += (" → " if combination else "") + row["join_template_id"]
        lines.append(f"| {row['display_name']} (`{row['variant_id']}`) | "
                     f"{combination} | "
                     f"{row['scene_profile']} | {row['status']} | "
                     f"{recording.get('status', '—')} | {link} |")
    path.with_suffix(".md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://127.0.0.1:8080")
    parser.add_argument("--mvp-api", default="http://127.0.0.1:8082")
    parser.add_argument("--frontend", default="http://127.0.0.1:5173")
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--execute", action="store_true",
                        help="Actually run and record each combination")
    parser.add_argument("--retry-incomplete", action="store_true",
                        help="Retry finished cases without a successful run and video")
    parser.add_argument("--rerecord", action="append", default=[], metavar="VARIANT_ID",
                        help="Record a fresh attempt of a selected finished combination")
    parser.add_argument("--time", type=float, default=1200)
    args = parser.parse_args()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = args.manifest or Path(f"docs/implementation/runs/process_combinations_{stamp}.json")
    if path.exists():
        manifest = json.loads(path.read_text(encoding="utf-8"))
    else:
        # Query each profile's authoritative API rather than copying catalog definitions.
        variants = {}
        for base, profile in ((args.api, "full_flow"), (args.mvp_api, "assembly_mvp")):
            payload = request(base, "/order-variants")
            for variant in payload["variants"]:
                if variant["scene_profile"] != profile:
                    continue
                variants[variant["variant_id"]] = {
                    **variant, "api": base, "status": "PENDING",
                    "order_id": f"comb-{stamp}-{variant['variant_id']}",
                }
        manifest = {"batch_id": stamp, "created_at": datetime.now().astimezone().isoformat(),
                    "quantity": 1, "transport_fleet": "single",
                    "combinations": sorted(variants.values(),
                                           key=lambda row: (len(row["template_ids"]), row["variant_id"]))}
        write_manifest(path, manifest)
    print(f"MANIFEST={path.resolve()}", flush=True)
    for row in manifest["combinations"]:
        print(f"{row['variant_id']}: {' -> '.join(row['template_ids'])}", flush=True)
    if not args.execute:
        return 0
    for row in manifest["combinations"]:
        if row["status"] in {"SUCCEEDED", "PARTIAL_FAILED", "FAILED", "ABORTED"} and (
                row["variant_id"] in args.rerecord or (args.retry_incomplete and (
                    row["status"] != "SUCCEEDED" or (row.get("recording") or {}).get("status") != "ok"))):
            row.setdefault("previous_attempts", []).append({
                "run_id": row.get("run_id"), "status": row["status"],
                "recording": row.get("recording"), "stop_reason": row.get("stop_reason"),
            })
            row.pop("run_id", None)
            row["status"] = "PENDING"
        if row["status"] in {"SUCCEEDED", "PARTIAL_FAILED", "FAILED", "ABORTED", "UNAVAILABLE"}:
            continue
        if not row["available"]:
            row["status"] = "UNAVAILABLE"
            write_manifest(path, manifest)
            continue
        base = row["api"]
        if not row.get("run_id"):
            saved = request(base, f"/order-variants/{row['variant_id']}/orders",
                            {"order_id": row["order_id"], "quantity": 1,
                             "note": f"工序组合全量录制 {manifest['batch_id']}"})
            version = saved["saved_order"]["version"]
            row["order_version"] = version
            started = request(base, f"/orders/{row['order_id']}/versions/{version}/start",
                              {"record": True, "max_sim_time": args.time,
                               "transport_fleet": "single", "path_reuse": "CACHE_THEN_PLAN"})
            row["run_id"] = started["run"]["run_id"]
            row["frontend_url"] = f"{args.frontend.rstrip('/')}/runs/{row['run_id']}"
            row["status"] = "STARTING"
            write_manifest(path, manifest)
            print(f"START {row['variant_id']} {row['run_id']}", flush=True)
        last_progress = 0.0
        while True:
            run = request(base, f"/runs/{row['run_id']}")["run"]
            row["status"] = run["status"]
            row["recording"] = run.get("recording")
            if run["status"] in {"SUCCEEDED", "PARTIAL_FAILED", "FAILED", "ABORTED"}:
                row["result"] = run.get("result")
                row["stop_reason"] = run.get("stop_reason")
                row["node_states"] = [{"node_id": node["node_id"], "state": node["state"]}
                                      for node in run.get("nodes", [])]
                write_manifest(path, manifest)
                print(f"DONE {row['variant_id']} {row['status']} "
                      f"video={(row.get('recording') or {}).get('status')} "
                      f"reason={row.get('stop_reason') or ''}", flush=True)
                break
            if time.monotonic() - last_progress >= 30:
                live = run.get("live") or {}
                print(f"PROGRESS {row['variant_id']} sim={live.get('sim_time')} "
                      f"frames={(row.get('recording') or {}).get('frames')}", flush=True)
                last_progress = time.monotonic()
                write_manifest(path, manifest)
            time.sleep(2)
    failures = [row['variant_id'] for row in manifest['combinations']
                if row['status'] != 'SUCCEEDED' or (row.get('recording') or {}).get('status') != 'ok']
    print(f"COMPLETE total={len(manifest['combinations'])} failures={failures}", flush=True)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
