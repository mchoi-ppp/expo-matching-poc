"""Register public claims and validate a catalog-independent industry structure."""

from copy import deepcopy

from graph import assemble
from sources import index_sources


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _ids(value):
    return isinstance(value, list) and all(_text(item) for item in value)


def register_evidence(questions: dict, rows: list[dict]) -> dict:
    """Keep usable claims explicitly linked to compatible research questions."""
    indexed = index_sources(rows)
    by_question = {row["id"]: row for row in questions["questions"]}
    claims, links, holds = {}, {}, []
    for row in rows:
        claim_id = row["id"]
        claim = indexed["claims"][claim_id]
        question_ids = row.get("question_ids")
        matching = []
        fields = set()
        industry_wide = False
        if claim["usable"] and _ids(question_ids):
            for question_id in dict.fromkeys(question_ids):
                question = by_question.get(question_id)
                if question is None:
                    continue
                question_fields = {question["field"]}
                if question["field"] == "공통":
                    question_fields = set(question.get("scope_fields", []))
                if claim["field"] != "공통" and claim["field"] not in question_fields:
                    continue
                matching.append(question_id)
                if claim["field"] == "공통":
                    fields.update(question_fields)
                    industry_wide |= question["scope"] == "industry" and question["field"] == "공통"
                else:
                    fields.add(claim["field"])
        if matching:
            claims[claim_id] = {**claim, "question_fields": sorted(fields),
                                "industry_wide": industry_wide}
            links[claim_id] = matching
        else:
            holds.append({"id": claim_id, "reason": claim["reason"] or
                          "적용 분야에 맞는 현재 조사 질문에 연결되지 않았습니다."})
    return {"originals": indexed["originals"], "claims": claims, "links": links, "holds": holds}


def _fields(row):
    return set(row.get("fields", [])) | ({row["field"]} if "field" in row else set())


def _source_issue(row, evidence, fields, *, require_common=False):
    if not _ids(row.get("source_ids")) or not row["source_ids"]:
        return "공개 주장 ID 목록이 필요합니다."
    covered = set()
    has_common = False
    for source_id in row["source_ids"]:
        claim = evidence["claims"].get(source_id, {})
        if not claim.get("usable") or not evidence["links"].get(source_id):
            return f"연결된 공개 주장을 사용할 수 없습니다. {source_id}"
        claim_fields = set(claim["question_fields"])
        if claim["industry_wide"]:
            has_common = True
            covered.update(fields)
        else:
            if fields and fields.isdisjoint(claim_fields):
                return f"공개 주장의 적용 분야를 확인하세요. {source_id}"
            covered.update(claim_fields)
    if fields - covered or (require_common and not has_common):
        return "공개 근거에서 구조의 적용 범위를 확인할 수 없습니다."
    return ""


def _row_issue(row, section):
    if any(key in row for key in ("group_id", "fact_id", "ref", "clue_refs")) or row.get("fact_ids"):
        return "산업 구조의 근거에는 업체 그룹이나 카탈로그 항목을 사용할 수 없습니다."
    if ("field" in row and not _text(row["field"])) or not _ids(row.get("fields", [])):
        return "구조의 적용 분야를 확인하세요."
    if row.get("conflict"):
        return "근거가 충돌합니다."
    if section == "areas" and not (_text(row.get("name")) and _text(row.get("field"))):
        return "분야의 이름과 적용 분야를 확인하세요."
    if section == "concepts":
        if "kind" in row and not _text(row["kind"]):
            return "개념 유형을 확인하세요."
        if any(not _ids(row.get(key, [])) for key in ("related", "broader")):
            return "연관·상위 개념을 ID 목록으로 기록하세요."
    if section == "edges" and not all(_text(row.get(key)) for key in ("predicate", "subject", "object")):
        return "관계 유형과 두 대상의 ID가 필요합니다."
    if section == "cases" and not _text(row.get("case_id")):
        return "공개 사례의 ID가 필요합니다."
    return ""


def derive_industry(evidence: dict, draft: dict, previous: dict | None = None) -> dict:
    """Validate current inputs and preserve earlier IDs with unchanged meanings."""
    sections = ("areas", "concepts", "edges", "cases")
    result = {section: [] for section in sections}
    result["holds"] = holds = []
    candidates = {section: {} for section in sections}
    seen_ids = set(evidence["claims"])
    def collect(section, check):
        for structure in (previous or {}, draft):
            rows = structure.get(section, [])
            if not isinstance(rows, list):
                raise ValueError(f"산업 구조의 {section} 항목은 배열이어야 합니다.")
            for item in rows:
                if not isinstance(item, dict) or not _text(item.get("id")):
                    raise ValueError(f"산업 구조의 {section} 항목에 ID가 필요합니다.")
                row = {"ai_generated": True, **deepcopy(item)}
                row_id = row["id"]
                if section == "concepts":
                    row.setdefault("kind", "term")
                reason = _row_issue(row, section)
                if not reason:
                    reason = check(row)
                existing = candidates[section].get(row_id)
                if not reason and row_id in seen_ids:
                    if existing is None or any(
                        row.get(key) != existing.get(key)
                        for key in row.keys() | existing.keys()
                        if key not in {"source_ids", "ai_generated", "usable"}
                        and (section != "edges" or key != "field")
                    ):
                        reason = "같은 ID에 서로 다른 산업 구조가 등록되었습니다."
                if not reason and section == "cases" and any(
                    not evidence["claims"][source_id]["case_eligible"]
                    or evidence["claims"][source_id]["case_id"] != row["case_id"]
                    for source_id in row["source_ids"]
                ):
                    reason = "공개 주장에서 같은 사례의 당사자와 일자를 확인할 수 없습니다."
                if reason:
                    holds.append({"id": row_id, "reason": reason})
                elif existing is not None:
                    existing["source_ids"] = list(dict.fromkeys(existing["source_ids"] + row["source_ids"]))
                else:
                    seen_ids.add(row_id)
                    candidates[section][row_id] = row

    for section in ("areas", "concepts", "cases"):
        collect(section, lambda row: _source_issue(
            row, evidence, _fields(row), require_common=section == "concepts" and not _fields(row)
        ))

    empty_catalog = {"groups": {}, "facts": {}}
    graph = assemble(empty_catalog, evidence, {"concepts": list(candidates["concepts"].values())})
    holds.extend({"id": issue["id"], "reason": issue["reason"]} for issue in graph["issues"])
    invalid_concepts = {issue["id"] for issue in graph["issues"]}
    concepts = {key: row for key, row in graph["concepts"].items() if key not in invalid_concepts}
    while True:
        rejected = {}
        for key, concept in concepts.items():
            fields = _fields(concept)
            for target_id in concept.get("related", []) + concept.get("broader", []):
                target = concepts.get(target_id)
                if target is None:
                    rejected[key] = f"연관·상위 개념을 사용할 수 없습니다. {target_id}"
                    break
                target_fields = _fields(target)
                if fields and target_fields and fields.isdisjoint(target_fields):
                    rejected[key] = f"연관·상위 개념의 적용 분야가 다릅니다. {target_id}"
                    break
        if not rejected:
            break
        for key, reason in rejected.items():
            del concepts[key]
            holds.append({"id": key, "reason": reason})
    areas = candidates["areas"]

    def edge_issue(edge):
        area_relation = edge["predicate"] == "area_relation"
        nodes = areas if area_relation else concepts
        subject, target = nodes.get(edge["subject"]), nodes.get(edge["object"])
        if subject is None or target is None:
            return "관계의 주체와 대상을 확인하세요."
        fields = _fields(edge)
        if area_relation:
            endpoint_fields = {subject["field"], target["field"]}
            if len(endpoint_fields) < 2 or (fields and fields != endpoint_fields):
                return "영역 간 관계에는 서로 다른 두 분야와 그 적용 범위가 필요합니다."
            fields = endpoint_fields
        else:
            requested = fields
            for node in (subject, target):
                node_fields = _fields(node)
                if not node_fields:
                    continue
                if fields and fields.isdisjoint(node_fields):
                    return "관계와 관계 대상의 적용 분야가 일치하지 않습니다."
                fields = fields & node_fields if fields else node_fields
            if requested and fields != requested:
                return "관계와 관계 대상의 적용 분야가 일치하지 않습니다."
        reason = _source_issue(edge, evidence, fields, require_common=not fields)
        if not reason:
            if fields:
                edge["fields"] = sorted(fields)
            else:
                edge.pop("fields", None)
        return reason

    collect("edges", edge_issue)
    normal_edges = [edge for edge in candidates["edges"].values() if edge["predicate"] != "area_relation"]
    graph = assemble(empty_catalog, evidence, {"concepts": list(concepts.values()), "edges": normal_edges})
    holds.extend({"id": issue["id"], "reason": issue["reason"]}
                 for issue in graph["issues"] if issue["id"] in graph["edges"])
    valid_edges = {key for key, row in graph["edges"].items() if row["usable"]}
    result["edges"] = [edge for edge in candidates["edges"].values()
                       if edge["predicate"] == "area_relation" or edge["id"] in valid_edges]
    result["areas"] = list(areas.values())
    result["concepts"] = [candidates["concepts"][key] for key in concepts]
    result["cases"] = list(candidates["cases"].values())
    return result
