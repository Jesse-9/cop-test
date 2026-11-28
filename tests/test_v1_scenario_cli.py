"""`scenario validate/run` CLI 的 focused 测试 (不需要 CoppeliaSim)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import flexible_factory.cli as cli
from flexible_factory.domain.default_process import default_catalog
from flexible_factory.persistence.db import (CatalogDatabase,
                                              initialize_database)
from flexible_factory.persistence.orders import OrderRepository
from order_fixtures import full_flow_order

ROOT = Path(__file__).resolve().parent.parent
ARTIFACT_ID = "v1/L5_UFLOW/v005_20261117_110924"
CATALOG = default_catalog()


@pytest.fixture()
def database(tmp_path) -> Path:
    path = tmp_path / "scenario.db"
    db = CatalogDatabase(path)
    initialize_database(db)
    repo = OrderRepository(db)
    repo.create_order(
        full_flow_order(), catalog_version=CATALOG.version)
    return path


def _scenario_file(tmp_path, *, scenario_id="full_flow_default",
                   path_reuse="off", **overrides):
    data = {
        "schema_version": "v1_scenario_20261128b",
        "scenario_id": scenario_id,
        "artifact_id": ARTIFACT_ID,
        "scene_profile": "full_flow",
        "order": {"order_id": "order-full-flow-001", "version": 1},
        "transport_fleet": "single",
        "max_sim_time": 1200.0,
        "record_video": False,
        "devices": {"add": [], "remove": []},
    }
    if path_reuse is not None:
        data["path_reuse"] = path_reuse
    data.update(overrides)
    path = tmp_path / f"{scenario_id}.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _args(path, database):
    return ["--file", str(path), "--db", str(database),
            "--artifact-root", str(ROOT / "docs" / "scene_artifacts")]


def test_scenario_validate_default(capsys, tmp_path, database):
    path = _scenario_file(tmp_path)
    assert cli.main([
        "scenario", "validate", *_args(path, database), "--json",
    ]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["scenario_id"] == "full_flow_default"
    assert payload["scene_profile"] == "full_flow"
    assert payload["preflight"]["ok"] is True
    assert "cart_2" in payload["projection"]["active_device_ids"]


def test_scenario_validate_rejects_unknown_field(capsys, tmp_path, database):
    path = _scenario_file(tmp_path, batch={"RAW_A": 1})
    code = cli.main([
        "scenario", "validate", *_args(path, database), "--json",
    ])
    assert code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["error"]["code"] == "SCENARIO_UNKNOWN_FIELD"


def test_scenario_run_reuses_order_runner_and_projection(
        monkeypatch, capsys, tmp_path, database):
    seen = {}

    def fake_runner(ns, *, catalog=None):
        def run(command, stop_event):
            seen["command"] = command
            seen["catalog_devices"] = tuple(
                device.id for device in catalog.devices)
            return {
                "order_status": "SUCCEEDED",
                "acceptance": {"ok": True, "order_status": "SUCCEEDED"},
                "operations": {"graph": {"instances": []}},
                "events": [],
                "failures": [],
            }
        return run

    monkeypatch.setattr(cli, "_order_runner", fake_runner)
    path = _scenario_file(
        tmp_path, devices={"add": [], "remove": ["cart_2"]})
    code = cli.main([
        "scenario", "run", *_args(path, database),
    ])
    assert code == 0, capsys.readouterr().err
    command = seen["command"]
    assert command.path_reuse_mode == "off"
    assert command.scenario_context.scenario_id == "full_flow_default"
    assert command.scenario_context.removed_device_ids == ("cart_2",)
    assert "cart_2" not in seen["catalog_devices"]
    transport = next(
        row for row in command.compiled.instances
        if row.template_id == "transport_DE")
    assert transport.candidate_device_ids == ["agv_1"]


def test_scenario_run_omitted_path_reuse_defaults_to_cache_then_plan(
        monkeypatch, capsys, tmp_path, database):
    seen = {}

    def fake_runner(ns, *, catalog=None):
        def run(command, stop_event):
            seen["mode"] = command.path_reuse_mode
            return {
                "order_status": "SUCCEEDED",
                "acceptance": {"ok": True, "order_status": "SUCCEEDED"},
                "operations": {"graph": {"instances": []}},
                "events": [],
                "failures": [],
            }
        return run

    monkeypatch.setattr(cli, "_order_runner", fake_runner)
    path = _scenario_file(tmp_path, path_reuse=None)
    code = cli.main([
        "scenario", "run", *_args(path, database),
    ])
    assert code == 0, capsys.readouterr().err
    assert seen["mode"] == "CACHE_THEN_PLAN"
