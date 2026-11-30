"""阶段 5.1 语义映射审查清单: 只读、确定性、未审核项阻止执行映射."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import text

from flexible_factory.application.catalog import stage_default_catalog
from flexible_factory.cli import main
from flexible_factory.persistence.db import (CatalogDatabase,
                                              initialize_database)
from flexible_factory.persistence.errors import KnowledgeStateError
from flexible_factory.persistence.knowledge import (EXPORT_FORMAT,
                                                    EXTRACTOR_ID,
                                                    EXTRACTOR_VERSION,
                                                    MEDIA_TYPE,
                                                    publish_extraction,
                                                    stage_knowledge_export)
from flexible_factory.persistence.knowledge_mapping import (
    build_mapping_review)
from flexible_factory.persistence.service import publish_release
from flexible_factory.util import sha256_file


@pytest.fixture()
def database(tmp_path) -> CatalogDatabase:
    db = CatalogDatabase(tmp_path / "mapping.db")
    initialize_database(db)
    return db


def _source_file(tmp_path, name: str = "fmpmm.dump") -> Path:
    path = tmp_path / name
    path.write_bytes(b"DZV1-mapping-dump")
    return path


def _node(node_id: str, label: str, **properties) -> dict:
    return {"id": node_id, "labels": [label], "properties": properties}


def _relationship(relation_id: str, source_type: str,
                  start: str, end: str) -> dict:
    return {"id": relation_id, "type": source_type, "start": start,
            "end": end, "properties": {}}


def _export(source: Path) -> dict:
    return {
        "format": EXPORT_FORMAT,
        "source": {
            "path": str(source),
            "sha256": sha256_file(source),
            "media_type": MEDIA_TYPE,
            "source_version": "neo4j-5.13",
        },
        "extractor": {"id": EXTRACTOR_ID, "version": EXTRACTOR_VERSION},
        "nodes": [
            _node("1", "Operation", name="抓取基准装配对象", obj="base"),
            _node("2", "Operation", name="将基准装配对象提起"),
            _node("3", "Action", name="open_gripper"),
            _node("4", "Action", name="move_robot"),
            _node("5", "Parameter", name="pose"),
            _node("6", "Parameter", name="velocity"),
            _node("7", "Goal", name="工艺目标90"),
            _node("8", "Capability", name="抓取特征"),
            _node("9", "Instance", pro_code="TESTBOX", name="零件1"),
            _node("10", "Instance", pro_code="TESTCOVER", name="零件2"),
        ],
        "relationships": [
            _relationship("r1", "has_action", "1", "3"),
            _relationship("r2", "has_action", "1", "4"),
            _relationship("r3", "has_parameter", "3", "5"),
            _relationship("r4", "has_parameter", "4", "6"),
            _relationship("r5", "after", "1", "2"),
            _relationship("r6", "operation", "7", "1"),
            _relationship("r7", "has_capability", "9", "8"),
            _relationship("r8", "include", "9", "10"),
            _relationship("r9", "installed_on", "10", "9"),
        ],
    }


def _published(database: CatalogDatabase, tmp_path) -> str:
    source = _source_file(tmp_path)
    staged = stage_knowledge_export(
        database, _export(source), source_dump=source)
    publish_extraction(database, staged["extraction_id"])
    return staged["extraction_id"]


def test_mapping_review_lists_operations_and_keeps_them_unresolved(
        database, tmp_path):
    extraction_id = _published(database, tmp_path)
    stage_default_catalog(database, release_id="mapping_catalog")
    publish_release(database, "mapping_catalog")

    report = build_mapping_review(
        database, extraction_id=extraction_id)
    assert report["ok"] is True
    assert report["review_required"] is True
    assert report["catalog_release_generated"] is False
    assert report["extraction"]["status"] == "published"
    assert report["extraction"]["entity_count"] == 10
    assert report["extraction"]["relation_count"] == 9
    assert report["counts"]["operations"] == 2
    assert report["counts"]["actions"] == 2
    assert report["counts"]["parameters"] == 2
    assert report["counts"]["capabilities"] == 1
    assert report["counts"]["entity_statuses"] == {"published": 10}
    assert report["counts"]["relation_statuses"] == {"published": 9}
    assert report["counts"]["unresolved"]["operations"] == 2
    assert report["counts"]["unresolved"]["product_structure"] == 1

    target = report["target_catalog"]
    assert target["published_release_id"] == "mapping_catalog"
    assert "arm_pick_place" in target["work_steps"]
    assert target["capabilities"]
    assert target["devices"]
    assert target["zones"]
    assert target["resources"]
    assert target["operations"]

    operation = next(
        row for row in report["operations"]
        if row["canonical_id"] == "Operation:抓取基准装配对象")
    assert [row["canonical_id"] for row in operation["actions"]] == [
        "Action:move_robot", "Action:open_gripper"]
    assert {row["canonical_id"] for row in operation["parameters"]} == {
        "Parameter:pose", "Parameter:velocity"}
    assert [row["canonical_id"] for row in operation["goals"]] == [
        "Goal:工艺目标90"]
    assert operation["after"][0]["predicate"] == "AFTER"
    assert operation["after"][0]["source_predicate"] == "after"
    assert operation["after"][0]["direction"] == "unresolved"
    assert operation["after"][0]["subject_type"] == "Operation"
    assert operation["attributes"]["obj"] == "base"
    assert operation["entity_type"] == "Operation"
    assert operation["mapping"]["status"] == "unresolved"
    assert operation["mapping"]["automatic"] is False

    assert report["product_structure"]["status"] == "unresolved"
    assert [row["subject"] for row in
            report["product_structure"]["edges"]] == ["Instance:TESTBOX"]
    assert report["scene_binding_evidence"]["status"] == "unresolved"
    assert report["scene_binding_evidence"]["edges"][0]["predicate"] == \
        "INSTALLED_ON"


def test_mapping_review_is_deterministic_and_read_only(database, tmp_path):
    extraction_id = _published(database, tmp_path)
    first = build_mapping_review(database, extraction_id=extraction_id)
    second = build_mapping_review(database, extraction_id=extraction_id)
    assert first == second
    assert first["target_catalog"]["published_release_id"] is None
    assert first["target_catalog"]["work_steps"]

    with database.connect() as connection:
        assert connection.execute(text(
            "SELECT COUNT(*) FROM catalog_release")).scalar() == 0
        assert connection.execute(text(
            "SELECT COUNT(*) FROM knowledge_entity "
            "WHERE status != 'published'")).scalar() == 0
        assert connection.execute(text(
            "SELECT COUNT(*) FROM extraction_run "
            "WHERE status != 'published'")).scalar() == 0


def test_mapping_review_rejects_staging_extraction(database, tmp_path):
    source = _source_file(tmp_path)
    staged = stage_knowledge_export(
        database, _export(source), source_dump=source)
    with pytest.raises(KnowledgeStateError):
        build_mapping_review(
            database, extraction_id=staged["extraction_id"])
    with pytest.raises(KnowledgeStateError):
        build_mapping_review(database)


def test_mapping_review_defaults_to_latest_published(database, tmp_path):
    published_id = _published(database, tmp_path)
    later = tmp_path / "later.dump"
    later.write_bytes(b"DZV1-later-dump")
    stage_knowledge_export(database, _export(later), source_dump=later)
    report = build_mapping_review(database)
    assert report["extraction"]["extraction_id"] == published_id


def test_cli_mapping_rejects_staging_extraction(database, tmp_path, capsys):
    source = _source_file(tmp_path)
    staged = stage_knowledge_export(
        database, _export(source), source_dump=source)
    assert main([
        "knowledge", "mapping", "--db", str(database.path),
        "--extraction-id", staged["extraction_id"],
    ]) == 2
    assert "KNOWLEDGE_STATE" in capsys.readouterr().err


def test_cli_knowledge_mapping(database, tmp_path, capsys):
    extraction_id = _published(database, tmp_path)
    assert main([
        "knowledge", "mapping", "--db", str(database.path),
        "--extraction-id", extraction_id,
    ]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["review_required"] is True
    assert report["catalog_release_generated"] is False
    assert len(report["operations"]) == 2

    out = tmp_path / "mapping_review.json"
    assert main([
        "knowledge", "mapping", "--db", str(database.path),
        "--extraction-id", extraction_id, "--out", str(out),
    ]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["review_required"] is True
    assert summary["catalog_release_generated"] is False
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["extraction"]["extraction_id"] == extraction_id
    assert len(saved["operations"]) == 2

    assert main([
        "knowledge", "mapping", "--db", str(database.path),
        "--extraction-id", extraction_id, "--out", str(tmp_path),
    ]) == 2
    assert "无法写入审查清单" in capsys.readouterr().err