"""persistence.knowledge_mapping — 已发布知识到可执行目录的只读审查清单.

阶段 5.1 的语义映射必须由维护者逐项确认; 本模块只生成核对清单, 不推断
未知语义, 不生成 catalog release, 也不修改知识发布状态. 因此每一项的
``mapping.status`` 先固定为 ``unresolved``, 并给出缺失说明和目标侧 allowlist.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..domain.process_model import (COMPLETION_VERIFIERS, EXECUTOR_KINDS,
                                    WORK_STEP_TEMPLATES)
from .db import CatalogDatabase
from .errors import KnowledgeStateError
from .knowledge import selected_extraction
from .knowledge_models import (EntitySource, ExtractionRun, KnowledgeEntity,
                               KnowledgeRelation, RelationSource,
                               SourceDocument)
from .models import (Capability, CatalogRelease, Device, DeviceCapability,
                     OperationTemplate as OperationRow, Resource, Zone)

_EDGE_LIMIT = 200


def _unresolved(missing: str) -> dict:
    return {
        "status": "unresolved",
        "automatic": False,
        "target": None,
        "reviewer": None,
        "reviewed_at": None,
        "missing": missing,
    }


def _ref(entity: KnowledgeEntity, locators: dict[str, str]) -> dict:
    return {
        "canonical_id": entity.canonical_id,
        "label": entity.label,
        "entity_type": entity.entity_type,
        "source_locator": locators.get(entity.entity_id),
    }


def _edge(relation: KnowledgeRelation, locators: dict[str, str],
          by_id: dict[str, KnowledgeEntity]) -> dict:
    subject = by_id.get(relation.subject_id)
    object_ = by_id.get(relation.object_id)
    return {
        "subject": relation.subject_id,
        "subject_type": subject.entity_type if subject else None,
        "predicate": relation.predicate,
        "object": relation.object_id,
        "object_type": object_.entity_type if object_ else None,
        "source_predicate": relation.source_predicate,
        "source_locator": locators.get(relation.relation_id),
        "direction": "unresolved",
    }


def _limited(items: list) -> tuple[list, bool]:
    return items[:_EDGE_LIMIT], len(items) > _EDGE_LIMIT


def _catalog_context(session: Session) -> dict:
    release = session.scalars(select(CatalogRelease).where(
        CatalogRelease.status == "published")).one_or_none()
    context = {
        "published_release_id": None,
        "catalog_version": None,
        "capabilities": [],
        "devices": [],
        "zones": [],
        "resources": [],
        "operations": [],
        "work_steps": sorted(WORK_STEP_TEMPLATES),
        "completion_verifiers": sorted(COMPLETION_VERIFIERS),
        "executor_kinds": list(EXECUTOR_KINDS),
    }
    if release is None:
        return context
    release_id = release.release_id
    context["published_release_id"] = release_id
    context["catalog_version"] = release.catalog_version
    capabilities = session.scalars(select(Capability).where(
        Capability.release_id == release_id).order_by(
        Capability.ordinal, Capability.capability_id)).all()
    context["capabilities"] = [{
        "capability_id": row.capability_id,
        "description": row.description or "",
    } for row in capabilities]
    device_capabilities: dict[str, list[str]] = defaultdict(list)
    for row in session.scalars(select(DeviceCapability).where(
            DeviceCapability.release_id == release_id).order_by(
            DeviceCapability.device_id,
            DeviceCapability.ordinal)).all():
        device_capabilities[row.device_id].append(row.capability_id)
    devices = session.scalars(select(Device).where(
        Device.release_id == release_id).order_by(
        Device.ordinal, Device.device_id)).all()
    context["devices"] = [{
        "device_id": row.device_id,
        "kind": row.kind,
        "physical": bool(row.physical),
        "capabilities": device_capabilities[row.device_id],
    } for row in devices]
    context["zones"] = [{
        "zone_id": row.zone_id,
        "capacity": int(row.capacity),
    } for row in session.scalars(select(Zone).where(
        Zone.release_id == release_id).order_by(
        Zone.ordinal, Zone.zone_id)).all()]
    context["resources"] = [{
        "resource_id": row.resource_id,
        "kind": row.kind,
        "capacity": int(row.capacity),
        "role": row.role,
        "acquire_order": int(row.acquire_order),
    } for row in session.scalars(select(Resource).where(
        Resource.release_id == release_id).order_by(
        Resource.acquire_order)).all()]
    context["operations"] = [{
        "operation_id": row.operation_id,
        "kind": row.kind,
        "executor_kind": row.executor_kind,
        "capability_id": row.capability_id,
        "priority": int(row.priority),
    } for row in session.scalars(select(OperationRow).where(
        OperationRow.release_id == release_id).order_by(
        OperationRow.recipe_id, OperationRow.ordinal)).all()]
    return context


def build_mapping_review(database: CatalogDatabase, *,
                         extraction_id: Optional[str] = None) -> dict:
    """生成阶段 5.1 的人工语义映射清单; 只读且不发布任何对象."""
    with database.session() as session:
        run: ExtractionRun = selected_extraction(
            session, extraction_id, status="published")
        if run.status != "published":
            raise KnowledgeStateError(
                f"extraction {run.extraction_id!r} 状态为 {run.status!r}; "
                "语义映射审查只读取已发布知识, 先执行 knowledge publish")
        source = session.get(SourceDocument, run.source_id)
        entities = session.scalars(select(KnowledgeEntity).order_by(
            KnowledgeEntity.entity_id)).all()
        relations = session.scalars(select(KnowledgeRelation).order_by(
            KnowledgeRelation.predicate, KnowledgeRelation.subject_id,
            KnowledgeRelation.object_id)).all()

        entity_locators: dict[str, str] = {}
        for entity_id, locator in session.execute(
                select(EntitySource.entity_id,
                       EntitySource.source_locator).where(
                    EntitySource.extraction_id == run.extraction_id).order_by(
                    EntitySource.entity_id,
                    EntitySource.source_locator)).all():
            entity_locators.setdefault(entity_id, locator)
        relation_locators: dict[str, str] = {}
        for relation_id, locator in session.execute(
                select(RelationSource.relation_id,
                       RelationSource.source_locator).where(
                    RelationSource.extraction_id
                    == run.extraction_id).order_by(
                    RelationSource.relation_id,
                    RelationSource.source_locator)).all():
            relation_locators.setdefault(relation_id, locator)

        by_id = {entity.entity_id: entity for entity in entities}
        outgoing: dict[str, list[KnowledgeRelation]] = defaultdict(list)
        incoming: dict[str, list[KnowledgeRelation]] = defaultdict(list)
        for relation in relations:
            outgoing[relation.subject_id].append(relation)
            incoming[relation.object_id].append(relation)

        def related(entity_id: str, predicate: str, *,
                    incoming_edge: bool = False) -> list[KnowledgeEntity]:
            edges = (incoming[entity_id] if incoming_edge
                     else outgoing[entity_id])
            found = []
            for edge in edges:
                if edge.predicate != predicate:
                    continue
                other_id = edge.subject_id if incoming_edge else edge.object_id
                other = by_id.get(other_id)
                if other is not None:
                    found.append(other)
            return sorted(found, key=lambda row: row.canonical_id)

        operations = [entity for entity in entities
                      if entity.entity_type == "Operation"]
        actions = [entity for entity in entities
                   if entity.entity_type == "Action"]
        parameters = [entity for entity in entities
                      if entity.entity_type == "Parameter"]
        capabilities = [entity for entity in entities
                        if entity.entity_type == "Capability"]

        operation_rows = []
        for operation in operations:
            operation_actions = related(
                operation.entity_id, "HAS_ACTION")
            operation_parameters: dict[str, KnowledgeEntity] = {}
            for action in operation_actions:
                for parameter in related(action.entity_id, "HAS_PARAMETER"):
                    operation_parameters[parameter.entity_id] = parameter
            operation_rows.append({
                "canonical_id": operation.canonical_id,
                "entity_type": operation.entity_type,
                "label": operation.label,
                "attributes": operation.attributes_json or {},
                "source_locator": entity_locators.get(operation.entity_id),
                "goals": [_ref(goal, entity_locators) for goal in related(
                    operation.entity_id, "HAS_OPERATION",
                    incoming_edge=True)],
                "actions": [_ref(action, entity_locators)
                            for action in operation_actions],
                "parameters": [_ref(parameter, entity_locators)
                               for parameter in sorted(
                                   operation_parameters.values(),
                                   key=lambda row: row.canonical_id)],
                "after": [_edge(edge, relation_locators, by_id)
                          for edge in outgoing[operation.entity_id]
                          if edge.predicate == "AFTER"],
                "before": [_edge(edge, relation_locators, by_id)
                           for edge in incoming[operation.entity_id]
                           if edge.predicate == "AFTER"],
                "mapping": _unresolved(
                    "来源 Operation 尚无经审核的目录 OperationTemplate 映射"),
            })

        action_rows = []
        for action in actions:
            action_rows.append({
                "canonical_id": action.canonical_id,
                "entity_type": action.entity_type,
                "label": action.label,
                "attributes": action.attributes_json or {},
                "source_locator": entity_locators.get(action.entity_id),
                "operations": [_ref(row, entity_locators) for row in related(
                    action.entity_id, "HAS_ACTION", incoming_edge=True)],
                "parameters": [_ref(row, entity_locators) for row in related(
                    action.entity_id, "HAS_PARAMETER")],
                "mapping": _unresolved(
                    "未登记的 Action → WORK_STEP_TEMPLATES 映射"),
            })

        parameter_rows = [{
            "canonical_id": parameter.canonical_id,
            "entity_type": parameter.entity_type,
            "label": parameter.label,
            "attributes": parameter.attributes_json or {},
            "source_locator": entity_locators.get(parameter.entity_id),
            "consumers": [_ref(row, entity_locators) for row in related(
                parameter.entity_id, "HAS_PARAMETER", incoming_edge=True)],
            "mapping": _unresolved(
                "当前没有通用工步参数 schema; 来源参数只供审查"),
        } for parameter in parameters]

        capability_rows = [{
            "canonical_id": capability.canonical_id,
            "entity_type": capability.entity_type,
            "label": capability.label,
            "attributes": capability.attributes_json or {},
            "source_locator": entity_locators.get(capability.entity_id),
            "consumers": [_ref(row, entity_locators) for row in related(
                capability.entity_id, "HAS_CAPABILITY",
                incoming_edge=True)],
            "mapping": _unresolved(
                "来源 Capability 尚未映射到 catalog capability"),
        } for capability in capabilities]

        includes = [relation for relation in relations
                    if relation.predicate == "INCLUDES"]
        installed_on = [relation for relation in relations
                        if relation.predicate == "INSTALLED_ON"]
        include_edges, include_truncated = _limited([
            _edge(relation, relation_locators, by_id)
            for relation in includes])
        install_edges, install_truncated = _limited([
            _edge(relation, relation_locators, by_id)
            for relation in installed_on])

        entity_types = Counter(entity.entity_type for entity in entities)
        entity_statuses = Counter(entity.status for entity in entities)
        predicates = Counter(relation.predicate for relation in relations)
        relation_statuses = Counter(relation.status for relation in relations)
        target = _catalog_context(session)
        return {
            "ok": True,
            "extraction": {
                "extraction_id": run.extraction_id,
                "source_id": run.source_id,
                "source_path": source.uri_or_path if source else None,
                "source_sha256": source.sha256 if source else None,
                "source_version": source.source_version if source else None,
                "extractor_id": run.extractor_id,
                "extractor_version": run.extractor_version,
                "status": run.status,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
                "entity_count": len(entities),
                "relation_count": len(relations),
            },
            "target_catalog": target,
            "counts": {
                "entities": dict(sorted(entity_types.items())),
                "entity_statuses": dict(sorted(entity_statuses.items())),
                "relations": dict(sorted(predicates.items())),
                "relation_statuses": dict(sorted(relation_statuses.items())),
                "operations": len(operation_rows),
                "actions": len(action_rows),
                "parameters": len(parameter_rows),
                "capabilities": len(capability_rows),
                "unresolved": {
                    "operations": len(operation_rows),
                    "actions": len(action_rows),
                    "parameters": len(parameter_rows),
                    "capabilities": len(capability_rows),
                    "product_structure": 1 if includes else 0,
                    "scene_binding_evidence": len(installed_on),
                },
            },
            "operations": operation_rows,
            "actions": action_rows,
            "parameters": parameter_rows,
            "capabilities": capability_rows,
            "product_structure": {
                "status": "unresolved",
                "missing": (
                    "INCLUDES 可能混合设计 BOM 与分类关系 (如 Capability→"
                    "Capability); 需按端点类型逐条确认, 运行谱系只由 "
                    "MaterialRegistry 的真实 UID 事件产生"),
                "edges": include_edges,
                "truncated": include_truncated,
            },
            "scene_binding_evidence": {
                "status": "unresolved",
                "missing": (
                    "INSTALLED_ON 只作为来源证据, 不能替代场景 alias 契约、"
                    "布局/IK/碰撞和安全验证"),
                "edges": install_edges,
                "truncated": install_truncated,
            },
            "notes": [
                "本清单只读; 不生成 catalog release, 不修改知识发布状态.",
                "Operation/Action/Parameter/Capability 只有经人工确认的映射"
                "才可用于 catalog 发布.",
                "AFTER 方向、AND/OR、路线互斥与合流语义必须在映射前核验.",
                "产品 BOM 与 MaterialRegistry 运行谱系是不同事实; INCLUDES "
                "不直接映射为运行时谱系.",
                "来源 capability/installed_on 只产生候选; 仍需场景绑定、"
                "布局、IK/碰撞和资源校验.",
                "原始 Neo4j elementId 与 raw_fragment 保留在 entity_source/"
                "relation_source; 清单只引用 source_locator, 不把 elementId "
                "当作业务主键.",
            ],
            "review_required": True,
            "catalog_release_generated": False,
        }