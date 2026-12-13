"""Evaluate curated request and hypothesis paths against scoped evidence."""

_CHANGES = {"신규", "조건 구체화", "추가 설명 없음", "보류"}
_BLOCKED = {"보류", "반려"}
_ROLE_RELATIONS = {"offers", "has_role", "manufactures", "imports", "sells"}
_ROLE_FIELDS = {"제공 역량", "제품·서비스", "사업 정보"}
_PROPOSAL_TEXT = ("condition", "need", "partner", "plan", "reason", "uncertainty", "question", "delta")


def _items(graph):
    return {
        **graph["sources"]["claims"], **graph["concepts"], **graph["entities"], **graph["edges"],
        **{proposal["id"]: proposal for proposal in graph["proposals"]},
    }


def _support(items, item_id):
    dependencies = {}
    fact_keys = {}

    def visit(key):
        if key in dependencies or not isinstance(key, str) or not key:
            return
        dependencies[key] = None
        row = items.get(key, {})
        if row.get("group_id"):
            for fid in row.get("fact_ids", []):
                fact_keys[row["group_id"], fid] = None
        source_ids = row.get("source_ids", [])
        if isinstance(source_ids, list):
            for sid in source_ids:
                visit(sid)
        if row.get("predicate"):
            for field in ("subject", "object", "role"):
                visit(row.get(field))
            if row["predicate"] == "has_role":
                visit(row.get("product"))
        visit(row.get("edge_id"))

    visit(item_id)
    return {"item_ids": [key for key in dependencies if key != item_id], "fact_keys": list(fact_keys)}


def support_ids(graph: dict, item_id: str) -> dict:
    """Get review item IDs and scoped fact keys that contribute to a revision."""
    return _support(_items(graph), item_id)


def _has_text(value):
    return isinstance(value, str) and bool(value.strip())


def _confirmed(fact):
    return (fact.get("status") == "확인" and _has_text(fact.get("value"))
            and any(quote["usable"] for quote in fact.get("evidence", [])))


def _path_issue(row, path, items, graph, decisions):
    gid = row.get("group_id")
    ids = [row["id"], *path["dependency_ids"]]
    for item_id in ids:
        if decisions.get(item_id) in _BLOCKED:
            return f"관련 검토 항목이 {decisions[item_id]} 상태입니다. {item_id}"
        related = items.get(item_id)
        if related is None:
            return f"참조한 근거 또는 연결이 없습니다. {item_id}"
        if related.get("group_id") not in (None, gid):
            return f"근거 또는 주체가 다른 그룹에 속합니다. {item_id}"
        if related.get("conflict"):
            return f"근거가 충돌합니다. {item_id}"
        if related.get("usable") is False:
            reason = related.get("reason") or next(
                (issue["reason"] for issue in graph["issues"] if issue["id"] == item_id),
                "근거의 적용 범위나 원문 위치를 확인하세요.",
            )
            return f"{reason} {item_id}"
    facts = graph["catalog"]["facts"]
    for fid in path["fact_ids"]:
        if not _confirmed(facts.get((gid, fid), {})):
            return f"확인 상태와 인용 위치를 대조할 수 있는 카탈로그 근거가 필요합니다. {fid}"
    return ""


def _direct_support(facts, edge, fields):
    gid = edge["group_id"]
    return any(facts.get((gid, fid), {}).get("field") in fields for fid in edge.get("fact_ids", []))


def _request_issue(edge, facts):
    if not all(_has_text(edge.get(key)) for key in ("target", "content")):
        return "카탈로그에 적힌 요청 대상과 내용을 확인하세요."
    gid = edge["group_id"]
    direct_facts = [
        (fid, facts[gid, fid]) for fid in edge.get("fact_ids", [])
        if facts[gid, fid].get("field") == "명시된 니즈"
    ]
    if not direct_facts:
        return "요청 대상과 내용에 해당하는 카탈로그 인용을 연결하세요."
    for fid, fact in direct_facts:
        assessments = [row for row in edge.get("intent_assessments", []) if row["fact_id"] == fid]
        if len(assessments) != 1:
            return f"인용 항목별로 요청 의도를 한 번 기록하세요. {fid}"
        assessment = assessments[0]
        if assessment.get("intent") != "명시 요청":
            return f"명시된 요청으로 확인되지 않은 원문입니다. {assessment.get('intent', '')} {fid}"
        for key in ("target", "content"):
            excerpt = assessment.get(f"{key}_quote")
            if (assessment.get(key) != edge[key] or not _has_text(excerpt)
                    or not any(q["usable"] and excerpt in q.get("quote", "")
                               for q in fact["evidence"])):
                return f"요청 대상과 내용을 해당 항목의 확인된 원문 문구에 각각 연결하세요. {fid}"
    return ""


def _proposal_issue(proposal, edge, path, facts, claims):
    if not edge or edge.get("predicate") not in _ROLE_RELATIONS or not _has_text(edge.get("field")):
        return "같은 그룹의 분야와 역할 또는 역량이 기록된 카탈로그 관계가 필요합니다."
    if proposal.get("subject", edge["subject"]) != edge["subject"]:
        return "제안의 주체가 카탈로그 관계의 주체와 다릅니다."
    if not _direct_support(facts, edge, _ROLE_FIELDS):
        return "역할 또는 역량을 직접 뒷받침하는 카탈로그 인용을 연결하세요."
    source_ids = proposal.get("source_ids")
    if not isinstance(source_ids, list) or not source_ids:
        return "해당 역할과 조건에 적용할 공개 주장을 연결하세요."
    for sid in source_ids:
        if not isinstance(sid, str) or sid not in claims:
            return f"공개 주장 ID를 확인하세요. {sid}"
    change = proposal.get("change")
    if not _has_text(change) or change not in _CHANGES:
        return "기존 가설과 비교해 어떤 설명이 추가됐는지 구분하세요."
    if change == "보류":
        return proposal.get("reason") or "협업 가설의 근거와 적용 조건을 확인하세요."
    applicability = proposal.get("applicability")
    if not isinstance(applicability, list) or len(applicability) != len(path["source_ids"]):
        return "경로에 포함된 공개 주장마다 적용 범위와 이유를 확인하세요."
    for sid in path["source_ids"]:
        claim = claims[sid]
        if claim.get("field") not in ("공통", edge["field"]):
            return f"공개 주장의 분야가 카탈로그 관계의 분야와 다릅니다. {sid}"
        records = [row for row in applicability if isinstance(row, dict) and row.get("source_id") == sid]
        if len(records) != 1:
            return f"공개 주장마다 적용 여부를 한 번 기록하세요. {sid}"
        record = records[0]
        if (record.get("edge_id") != edge["id"] or record.get("field") != claim["field"]
                or record.get("scope") != claim["scope"] or not _has_text(record.get("reason"))):
            return f"현재 관계, 공개 주장의 분야·범위와 적용 이유를 대조하세요. {sid}"
        status = record.get("status")
        if status != "적용":
            if status in ("과거 한정", "적용 불가"):
                return f"공개 주장 적용 상태가 ‘{status}’입니다. {sid} {record['reason']}"
            return f"공개 주장 적용 여부를 확인하세요. {sid}"
    missing = [key for key in _PROPOSAL_TEXT if not _has_text(proposal.get(key))]
    if missing:
        return f"두 근거의 연결 조건과 비교 설명을 완성하세요. {', '.join(missing)}"
    return ""


def evaluate(graph: dict, decisions: dict) -> dict:
    """Return the requests, comparison, hypotheses and holds for every group."""
    catalog = graph["catalog"]
    claims = graph["sources"]["claims"]
    edges = graph["edges"]
    items = _items(graph)
    result = {gid: {"requests": [], "baseline": [], "hypotheses": [], "holds": []}
              for gid in catalog["groups"]}
    for row in catalog["baseline"]:
        result[row["group_id"]]["baseline"].append(dict(row))

    def path_for(row, edge):
        item_id = row["id"]
        support = _support(items, item_id)
        return {
            **row,
            "edge_id": edge.get("id", row.get("edge_id")),
            "subject": edge.get("subject"),
            "field": edge.get("field"),
            "state": decisions.get(item_id, "미검토"),
            "ai_generated": row.get("ai_generated", True),
            "fact_ids": [fid for gid, fid in support["fact_keys"] if gid == row["group_id"]],
            "source_ids": [sid for sid in support["item_ids"] if sid in claims],
            "dependency_ids": support["item_ids"],
        }

    def record(row, edge, collection, determine_issue):
        path = path_for(row, edge)
        reason = _path_issue(row, path, items, graph, decisions) or determine_issue(path)
        group_result = result[row["group_id"]]
        if reason:
            group_result["holds"].append({
                **path, "reason": reason,
                "question": path.get("question") or "어떤 원문 근거로 이 연결을 확인할 수 있는가?",
            })
        else:
            group_result[collection].append(path)

    for edge in edges.values():
        if edge.get("predicate") == "requests" and edge.get("group_id") in result:
            record(edge, edge, "requests", lambda _: _request_issue(edge, catalog["facts"]))
    for proposal in graph["proposals"]:
        if proposal.get("group_id") in result:
            edge_id = proposal.get("edge_id")
            edge = edges.get(edge_id, {}) if isinstance(edge_id, str) else {}
            record(proposal, edge, "hypotheses",
                   lambda path: _proposal_issue(proposal, edge, path, catalog["facts"], claims))

    classifications = {}
    for row in graph["classifications"]:
        if row.get("group_id") in result:
            classifications.setdefault(row["group_id"], []).append(row)
    for gid, group_result in result.items():
        if group_result["hypotheses"] or group_result["holds"]:
            continue
        rows = classifications.get(gid, [])
        verified = False
        issues = []
        for row in rows:
            if not row.get("usable"):
                if row.get("reason"):
                    issues.append(row["reason"])
                continue
            edge = edges[row["edge_id"]]
            issue = _path_issue(edge, path_for(edge, edge), items, graph, decisions)
            if issue:
                issues.append(issue)
            elif _direct_support(catalog["facts"], edge, _ROLE_FIELDS):
                verified = True
        if verified:
            reason = "분야·역할 분류는 있으나 카탈로그와 공개 자료가 만나는 조건을 연결하지 못했습니다."
            question = "이 업체의 역할·역량에 적용할 공개 근거와 조건은 무엇인가?"
        else:
            reason = issues[0] if issues else "분야 또는 역할을 확인할 카탈로그 관계가 부족합니다."
            question = "업체의 역할과 제품을 확인할 문구나 자료가 있는가?"
        group_result["holds"].append({"group_id": gid, "reason": reason, "question": question})
    return result
