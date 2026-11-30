"""本地数据库仪表盘生成器的轻量回归测试."""

from __future__ import annotations

import sys
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import db_dashboard  # noqa: E402
from flexible_factory.application.catalog import (  # noqa: E402
    stage_default_catalog)
from flexible_factory.persistence.db import (CatalogDatabase,  # noqa: E402
                                              initialize_database)
from flexible_factory.persistence.runs import RunRecorder  # noqa: E402
from flexible_factory.persistence.service import publish_release  # noqa: E402

SECTION_ANCHORS = ("#overview", "#knowledge", "#runs", "#catalog", "#sources")


class _PageScan(HTMLParser):
    """收集页面 smoke 检查需要的 id、锚点和外部资源引用."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()
        self.anchors: list[str] = []
        self.script_srcs: list[str] = []
        self.stylesheets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple]) -> None:
        values = dict(attrs)
        if values.get("id"):
            self.ids.add(values["id"])
        if tag == "a" and values.get("href"):
            self.anchors.append(values["href"])
        if tag == "script" and values.get("src"):
            self.script_srcs.append(values["src"])
        if tag == "link" and values.get("href"):
            self.stylesheets.append(values["href"])


def _scan(payload: dict) -> _PageScan:
    scan = _PageScan()
    scan.feed(db_dashboard.render_html(payload))
    return scan


def _empty_payload() -> dict:
    return {
        "generated_at": "2026-11-05T00:00:00+00:00",
        "db_path": "test.db",
        "revision": "0003_run_records",
        "knowledge": {
            "available": True, "entities": 0, "relations": 0,
            "entity_types": [], "predicates": [], "statuses": [],
            "nodes": [], "edges": [], "sources": [], "extractions": [],
        },
        "catalog": {"available": True, "releases": [], "published": None,
                    "counts": {}, "operations": [], "routes": []},
        "runs": [],
        "counts": {"entities": 0, "relations": 0, "entity_types": 0,
                   "predicates": 0, "runs": 0},
    }


def test_render_html_embeds_payload_and_escapes_script_close():
    payload = _empty_payload()
    payload["knowledge"]["nodes"] = [{
        "id": "x", "type": "Instance", "canonical_id": "x",
        "label": "</script><b>unsafe</b>", "status": "published",
    }]
    html = db_dashboard.render_html(payload)
    assert "__PAYLOAD__" not in html
    assert "<\\/script>" in html
    assert "</script><b>unsafe</b>" not in html
    assert "工厂数据仪表盘" in html


def test_page_exposes_anchor_navigation_and_targets():
    scan = _scan(_empty_payload())
    assert scan.anchors[:1] == ["#main"]
    section_anchors = [href for href in scan.anchors
                       if href in SECTION_ANCHORS]
    assert section_anchors == list(SECTION_ANCHORS)
    assert {"main", "overview", "knowledge", "runs", "catalog",
            "sources"} <= scan.ids
    assert "meta-db" in scan.ids
    assert "meta-revision" in scan.ids
    assert "meta-generated" in scan.ids


def test_page_keeps_filter_theme_and_section_control_ids():
    scan = _scan(_empty_payload())
    expected = {
        "theme-toggle", "type-filter", "search", "run-filter",
        "run-status", "run-body", "graph-canvas", "node-table",
        "edge-table", "entity-bars", "predicate-bars", "catalog-release",
        "catalog-body", "catalog-releases", "source-body", "kpis",
    }
    assert expected <= scan.ids


def test_page_is_self_contained_and_has_no_network_calls():
    scan = _scan(_empty_payload())
    assert scan.script_srcs == []
    assert scan.stylesheets == []
    html = db_dashboard.render_html(_empty_payload())
    for marker in ("fetch(", "XMLHttpRequest", "new WebSocket",
                   "sendBeacon", "indexedDB"):
        assert marker not in html


def test_empty_and_partial_payloads_render():
    empty_html = db_dashboard.render_html(_empty_payload())
    assert "离线只读快照" in empty_html

    partial = _empty_payload()
    partial["knowledge"]["available"] = False
    partial["catalog"]["available"] = True
    partial["catalog"]["releases"] = [{
        "release_id": "partial_release", "catalog_version": "v1",
        "status": "staging", "created_at": "2026-11-30T00:00:00+00:00",
        "published_at": None,
    }]
    html = db_dashboard.render_html(partial)
    assert '"partial_release"' in html
    assert "__PAYLOAD__" not in html


def test_build_payload_reads_revision_run_and_process_catalog(tmp_path):
    database = CatalogDatabase(tmp_path / "dashboard.db")
    initialize_database(database)
    stage_default_catalog(database, release_id="dash_catalog")
    publish_release(database, "dash_catalog")
    recorder = RunRecorder(database, run_id="dash_run",
                           scenario="full_flow")
    assert recorder.start(sim_time=0.0)["ok"]
    assert recorder.finish(
        None, {"acceptance": {"ok": True}}, status="DONE")["ok"]
    payload = db_dashboard.build_payload(database.path, runs_limit=5)
    assert payload["revision"] == "0007_order_run_fleet"
    assert payload["counts"]["runs"] == 1
    assert payload["runs"][0]["run_id"] == "dash_run"
    assert payload["runs"][0]["status"] == "DONE"
    assert payload["knowledge"]["available"] is True
    catalog = payload["catalog"]
    assert catalog["published"]["release_id"] == "dash_catalog"
    assert len(catalog["operations"]) == 12
    assert len(catalog["routes"]) == 3
    assert len(catalog["resources"]) == 21
    assert len(catalog["devices"]) == 9
    assert len(catalog["zones"]) == 17
    assert len(catalog["entries"]) == 3
    ops = {row["operation_id"]: row for row in catalog["operations"]}
    assert ops["kit_join"]["inputs"][0]["zone"] == "buffer_e_c"
    assert ops["housing_direct_A"]["successors"][0]["operation_id"] == \
        "housing_finish"
    routes = {row["route_id"]: row for row in catalog["routes"]}
    assert routes["housing_direct"]["operation_ids"][0] == \
        "housing_direct_A"
    html = db_dashboard.render_html(payload)
    assert '"dash_run"' in html
    assert '"housing_direct_A"' in html
