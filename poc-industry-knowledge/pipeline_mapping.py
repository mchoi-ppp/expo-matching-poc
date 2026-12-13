"""Connect catalog samples to validated industry roles."""

from collections import Counter, defaultdict
from copy import deepcopy

from graph import assemble
from pipeline_knowledge import _fields, _text, derive_industry
from reasoning import _ROLE_FIELDS, evaluate


def _verified_clues(catalog, analysis, groups):
    clues = {}
    for clue in analysis["clues"]:
        gid, fid, ref = (clue[key] for key in ("group_id", "fact_id", "ref"))
        field = groups.get(gid)
        fact = catalog["facts"].get((gid, fid), {})
        if (not field or clue["industry_field"] != field or clue["field"] != fact.get("field")
                or fact.get("status") != "확인" or not _text(fact.get("value"))):
            continue
        citations = fact["evidence"]
        location = clue["image_id"], clue["page_id"]
        for pointer in clue["quote_pointers"]:
            index = pointer["citation_index"]
            if not isinstance(index, int) or not 0 <= index < len(citations):
                continue
            citation = citations[index]
            if (citation["usable"] and ref == citation["ref"]
                    and location == (citation["image_id"], citation["page_id"])
                    and location == (pointer["image_id"], pointer["page_id"])):
                clues.setdefault((gid, fid, ref), []).append(citation)
    return clues


def map_catalog(catalog: dict, analysis: dict, evidence: dict, industry: dict, draft: dict) -> dict:
    """Validate curated mappings and evaluate scoped requests and proposals."""
    groups = {group["group_id"]: group["field"] for group in analysis["groups"]}
    scoped = {"groups": {gid: catalog["groups"][gid] for gid in groups if gid in catalog["groups"]},
              "facts": {}, "baseline": [row for row in catalog["baseline"] if row["group_id"] in groups]}
    clues = _verified_clues(catalog, analysis, groups)
    quotes_by_fact = defaultdict(list)
    for (gid, fid, _), citations in clues.items():
        quotes_by_fact[gid, fid].extend(citations)
    scoped["facts"] = {key: {**catalog["facts"][key], "evidence": citations}
                       for key, citations in quotes_by_fact.items()}

    registered = [row for row in industry["concepts"] if row.get("usable") is not False]
    concepts = derive_industry(evidence, {"concepts": registered})["concepts"]
    roles = {row["id"]: row for row in concepts if row["kind"] == "role"}

    intents = [row for row in draft.get("request_intents", [])
               if row.get("group_id") in scoped["groups"]]
    knowledge = dict(concepts=concepts, entities=[], edges=[], classifications=[],
                     request_intents=deepcopy(intents), proposals=deepcopy([
                         row for row in draft.get("proposals", [])
                         if row.get("group_id") in scoped["groups"]
                     ]))
    mapped, holds, candidates = [], [], []
    entities = {}
    seen_ids, represented = set(), set()

    def subject(gid):
        subject_id = f"catalog-subject:{gid}"
        entities.setdefault(subject_id, {"id": subject_id, "group_id": gid, "kind": "actor",
                                         "name": scoped["groups"][gid]["name"]})
        return subject_id

    for row in draft["mappings"]:
        gid, field, row_id = (row.get(key) for key in ("group_id", "field", "id"))
        if gid not in groups:
            continue
        if not _text(row_id) or row_id in seen_ids:
            raise ValueError(f"매핑 ID가 누락되었거나 중복됩니다. {row_id}")
        seen_ids.add(row_id)
        represented.add(gid)
        fact_id, ref, role_id = (row.get(key) for key in ("fact_id", "ref", "role_id"))
        fact = scoped["facts"].get((gid, fact_id), {})
        name = scoped["groups"].get(gid, {}).get("name")
        role = roles.get(role_id)
        exact_quote = clues.get((gid, fact_id, ref))
        reason = row.get("reason")
        product = row.get("product", fact.get("value"))
        period = row.get("period", "카탈로그 표기 시점")
        issue = ""
        if not _text(name) or not field or groups[gid] != field:
            issue = "분석 표본에서 주체나 같은 분야를 확인할 수 없습니다."
        elif not exact_quote or fact["field"] not in _ROLE_FIELDS:
            issue = "같은 그룹의 역할 관련 카탈로그 항목과 정확한 인용 위치가 필요합니다."
        elif row.get("status") == "보류" or row.get("conflict"):
            issue = reason or "역할이나 근거의 적용 범위를 확인할 수 없습니다."
        elif not role:
            issue = "공개 근거로 검증한 공통 역할을 찾을 수 없습니다."
        elif _fields(role) and field not in _fields(role):
            issue = "공통 역할의 적용 범위와 매핑 분야가 다릅니다."
        elif not _text(reason):
            issue = "원문이 업체의 역할을 뒷받침하는 이유를 기록하세요."
        elif any(not _text(row[key]) or row[key] not in fact["value"]
                 for key in ("product", "period") if key in row):
            issue = "제품 또는 시점의 범위를 같은 카탈로그 항목에서 확인하세요."

        item = {**row, "ai_generated": True, "state": "미검토"}
        if issue:
            holds.append({**item, "reason": issue})
        if (exact_quote and fact["field"] in _ROLE_FIELDS and _text(name) and field
                and groups[gid] == field and _text(row.get("gap"))):
            candidates.append({**item, "reason": issue or reason})
        if issue:
            continue

        product_id = f"catalog-product:{row_id}"
        entities[product_id] = {"id": product_id, "group_id": gid, "kind": "product",
                                "name": product, "scope": "카탈로그에 기재된 제품 범위"}
        edge = {"id": row_id, "group_id": gid, "field": field, "predicate": "has_role",
                "subject": subject(gid), "object": role_id, "product": product_id,
                "period": period, "fact_ids": [fact_id], "ref": ref}
        knowledge["edges"].append(edge)
        knowledge["classifications"].append(
            {"group_id": gid, "field": field, "role": role_id, "edge_id": row_id}
        )
        source_ids = role["source_ids"]
        mapped.append({
            **item, "edge_id": row_id, "subject": edge["subject"], "product_id": product_id,
            "period": period, "image_id": exact_quote[0]["image_id"],
            "page_id": exact_quote[0]["page_id"], "source_ids": source_ids,
            "question_ids": list(dict.fromkeys(
                question for source_id in source_ids for question in evidence["links"][source_id]
            )),
        })

    request_needs = {}
    for row in intents:
        gid, fid = row["group_id"], row.get("fact_id")
        if row.get("intent") != "명시 요청" or not _text(scoped["groups"][gid].get("name")):
            continue
        fact = scoped["facts"].get((gid, fid), {})
        if fact.get("field") != "명시된 니즈" or not _text(row.get("content")):
            holds.append({"group_id": gid, "fact_id": fid,
                          "reason": "명시 요청의 내용과 검증된 카탈로그 항목이 필요합니다."})
            continue
        edge_id = f"catalog-request:{gid}:{fid}"
        if edge_id in request_needs:
            continue
        need_id = f"catalog-need:{gid}:{fid}"
        request_needs[edge_id] = need_id
        concepts.append({"id": need_id, "group_id": gid, "kind": "need",
                         "name": row["content"], "fact_ids": [fid]})
        knowledge["edges"].append(
            {"id": edge_id, "group_id": gid, "field": groups[gid], "predicate": "requests",
             "subject": subject(gid), "object": need_id, "fact_ids": [fid],
             "target": row.get("target"), "content": row["content"]}
        )

    knowledge["entities"] = list(entities.values())
    graph = assemble(scoped, evidence, knowledge)
    if graph["issues"]:
        raise ValueError(f"검증된 매핑에서 관계를 구성할 수 없습니다. {graph['issues']}")
    outcomes = evaluate(graph, {})
    result = {"mapped": mapped, "holds": holds, "candidates": candidates,
              "requests": [], "hypotheses": [], "baseline": [], "knowledge": knowledge}
    for outcome in outcomes.values():
        for key in ("requests", "hypotheses", "baseline"):
            result[key].extend(outcome[key])
        holds.extend(row for row in outcome["holds"] if "id" in row)
    for gid, field in groups.items():
        if gid not in represented:
            reason = ("분야를 확정할 수 없는 표본입니다." if field is None
                      else "표본의 카탈로그 근거에 연결된 역할 매핑이 없습니다.")
            holds.append({"group_id": gid, "field": field, "reason": reason})

    valid_requests = {row["id"] for row in result["requests"]}
    discarded_requests = request_needs.keys() - valid_requests
    discarded_needs = {request_needs[key] for key in discarded_requests}
    knowledge["edges"] = [row for row in knowledge["edges"] if row["id"] not in discarded_requests]
    knowledge["concepts"] = [row for row in concepts if row["id"] not in discarded_needs]
    used_entities = {edge[key] for edge in knowledge["edges"]
                     for key in ("subject", "object", "product") if key in edge}
    knowledge["entities"] = [row for row in knowledge["entities"] if row["id"] in used_entities]
    return result


def reinforce(industry: dict, mapping: dict, evidence: dict, edits: list[dict]) -> dict:
    """Apply publicly supported additions as an atomic bundle per mapping candidate."""
    updated = deepcopy(industry)
    candidates = {row["id"]: row for row in mapping["candidates"]}
    counts = Counter(row.get("candidate_id") for row in edits
                     if isinstance(row, dict) and _text(row.get("candidate_id")))
    applied, holds = [], []
    for edit in edits:
        candidate_id = edit.get("candidate_id") if isinstance(edit, dict) else None
        candidate_id = candidate_id if _text(candidate_id) else None
        candidate = candidates.get(candidate_id)
        reason = edit.get("reason") if candidate else None
        try:
            if not candidate or not _text(candidate.get("field")):
                raise ValueError("적용 분야를 확인할 수 있는 매핑 후보가 필요합니다.")
            if counts[candidate_id] != 1 or not _text(reason):
                raise ValueError("후보마다 보강 사유를 포함한 항목을 한 번 등록하세요.")
            changes, item_ids = _reinforcement_bundle(updated, candidate, evidence, edit)
        except ValueError as error:
            holds.append({"candidate_id": candidate_id, "reason": str(error)})
        else:
            updated.update(changes)
            applied.append({"candidate_id": candidate_id, "reason": reason, "item_ids": item_ids})
    return {"industry": updated, "applied": applied, "holds": holds}


def _reinforcement_bundle(industry, candidate, evidence, edit):
    draft, existing = {}, {}
    item_ids = {}
    role_id = candidate.get("role_id")
    for section in ("concepts", "edges"):
        rows = edit.get(section, [])
        if not isinstance(rows, list):
            raise ValueError("개념과 관계는 배열로 등록하세요.")
        if not rows:
            continue
        existing[section] = {row["id"]: row for row in industry.get(section, [])}
        draft[section] = []
        for row in rows:
            row_id = row.get("id") if isinstance(row, dict) else None
            if not _text(row_id) or row_id in item_ids:
                raise ValueError("보강 항목에는 고유한 ID가 필요합니다.")
            item_ids[row_id] = section
            original = existing[section].get(row_id)
            if original is not None:
                if any(value != original.get(key) for key, value in row.items()
                       if key not in {"source_ids", "ai_generated"}):
                    raise ValueError(f"기존 산업 구조의 의미를 바꾸려는 항목입니다. {row_id}")
                row = {**original, "source_ids": row.get("source_ids")}
            else:
                if {"state", "status", "decision"} & row.keys() or row.get("usable") is False:
                    raise ValueError(f"검토 상태는 보강 입력으로 등록할 수 없습니다. {row_id}")
                row = {**row, "ai_generated": True}
            if section == "concepts":
                linked = row_id == role_id and row.get("kind") == "role"
            else:
                linked = (row_id == candidate.get("edge_id")
                          or (role_id and role_id in (row.get("subject"), row.get("object"))))
            if not linked:
                raise ValueError(f"매핑 후보의 역할 또는 관계에 연결되지 않았습니다. {row_id}")
            draft[section].append(row)

    if not item_ids:
        raise ValueError("보강할 개념이나 관계를 등록하세요.")
    validated = derive_industry(evidence, draft, previous=industry)
    for hold in validated["holds"]:
        if hold["id"] in item_ids:
            raise ValueError(f"{hold['reason']} ({hold['id']})")

    changes = {}
    for section in draft:
        accepted = {row["id"]: row for row in validated[section]}
        additions, replacements = [], {}
        for row in draft[section]:
            row_id = row["id"]
            accepted_row = accepted.get(row_id)
            if accepted_row is None:
                raise ValueError(f"공개 근거로 검증할 수 없습니다. {row_id}")
            fields = _fields(accepted_row)
            if fields and candidate["field"] not in fields:
                raise ValueError(f"매핑 후보와 보강 항목의 적용 분야가 다릅니다. {row_id}")
            original = existing[section].get(row_id)
            if original is None:
                additions.append(accepted_row)
            else:
                replacements[row_id] = {**original, "source_ids": accepted_row["source_ids"]}
        changes[section] = [replacements.get(row["id"], row)
                            for row in industry.get(section, [])] + additions
    return changes, list(item_ids)
