"""Connect curated interpretations to catalog citations and public claims."""

_ACTORS = {"company", "brand", "actor"}
_COMPANY = {"company"}
_PRODUCT = {"product"}
_RELATIONS = {
    "operates": (_COMPANY, {"brand"}),
    "manufactures": (_COMPANY, _PRODUCT),
    "imports": (_COMPANY, _PRODUCT),
    "sells": (_COMPANY, _PRODUCT),
    "offers": (_ACTORS, {"product", "capability", "term"}),
    "has_role": (_ACTORS, {"role"}),
    "typically_needs": ({"role"}, {"need", "capability"}),
    "requests": (_ACTORS, {"need", "cooperation"}),
    "partnered_with": (_ACTORS, _ACTORS),
}
_PRODUCT_ROLES = {"manufactures", "imports", "sells"}


def resolve(graph: dict, term: str, context: str) -> str | None:
    """Use a context label to disambiguate, never infer synonyms from links."""
    key = term.strip().casefold()
    if not key:
        return None
    matches = []
    for concept in graph["concepts"].values():
        aliases = concept.get("aliases")
        names = [concept.get("name"), *(aliases if isinstance(aliases, list) else [])]
        if any(isinstance(name, str) and key == name.strip().casefold() for name in names):
            matches.append(concept)
    if len(matches) > 1:
        matches = [c for c in matches if context and c.get("context") == context]
    if len(matches) == 1 and matches[0]["usable"]:
        return matches[0]["id"]
    return None


def _evidence_issue(row, catalog, claims):
    gid = row.get("group_id")
    if gid is not None and gid not in catalog["groups"]:
        return "그룹을 찾을 수 없습니다."
    fact_ids = row.get("fact_ids", [])
    source_ids = row.get("source_ids", [])
    if not fact_ids and not source_ids:
        return "연결 근거가 없습니다."
    for fid in fact_ids:
        fact = catalog["facts"].get((gid, fid), {})
        if not any(q["usable"] for q in fact.get("evidence", [])):
            return f"카탈로그 인용을 확인할 수 없습니다. {fid}"
    for sid in source_ids:
        if not claims.get(sid, {}).get("usable"):
            return f"공개 주장을 사용할 수 없습니다. {sid}"
    return ""


def _edge_issue(edge, nodes):
    predicate = edge.get("predicate")
    if predicate not in _RELATIONS:
        return "정의되지 않은 관계입니다."
    for key, kinds in zip(("subject", "object"), _RELATIONS[predicate]):
        node = nodes.get(edge.get(key))
        if not node or not node["usable"] or node["kind"] not in kinds:
            return f"주체 또는 대상의 유형과 근거를 확인하세요. {key}"
        if node.get("group_id") is not None and node["group_id"] != edge.get("group_id"):
            return "관계와 주체 또는 대상의 그룹이 다릅니다."
    if predicate in _PRODUCT_ROLES | {"has_role"} and not edge.get("period"):
        return "역할의 시점이 없습니다."
    if predicate == "has_role":
        product_id = edge.get("product")
        product = nodes.get(product_id) if isinstance(product_id, str) else None
        if (not product or not product["usable"] or product["kind"] != "product"
                or product.get("group_id") not in (None, edge.get("group_id"))):
            return "역할이 적용되는 제품의 ID, 그룹 또는 근거를 확인하세요."
    return ""


def _classification_issue(row, graph):
    gid = row.get("group_id")
    if gid not in graph["catalog"]["groups"]:
        return "분류할 그룹을 찾을 수 없습니다."
    if row.get("reason") and not any(row.get(k) for k in ("field", "role", "edge_id")):
        return ""
    role = graph["concepts"].get(row.get("role"))
    if not row.get("field") or not role or role["kind"] != "role" or not role["usable"]:
        return "분야 또는 역할을 확인할 수 없습니다."
    edge = graph["edges"].get(row.get("edge_id"))
    if (not edge or not edge["usable"] or edge.get("group_id") != gid
            or role.get("group_id") not in (None, gid) or edge.get("field") != row["field"]
            or edge["predicate"] not in _PRODUCT_ROLES | {"offers", "has_role"}
            or edge.get("object" if edge["predicate"] == "has_role" else "role") != role["id"]):
        return "같은 그룹에서 해당 분야·역할의 근거 관계를 확인할 수 없습니다."
    return ""


def assemble(catalog: dict, sources: dict, knowledge: dict) -> dict:
    """Keep invalid rows for review. Proposals are evaluated separately."""
    claims = sources["claims"]
    seen = set(claims)
    graph = {"catalog": catalog, "sources": sources, "issues": [],
             "classifications": [], "proposals": knowledge.get("proposals", [])}
    for section in ("concepts", "entities", "edges", "proposals"):
        rows = {}
        for row in knowledge.get(section, []):
            key = row.get("id")
            if not isinstance(key, str) or not key.strip() or key in seen:
                raise ValueError(f"누락 또는 중복된 검토 ID입니다. {key}")
            seen.add(key)
            rows[key] = {"ai_generated": True, **row}
        if section != "proposals":
            graph[section] = rows

    def check(row, reason):
        if row.get("conflict"):
            reason = "근거가 충돌합니다."
        row["usable"] = not reason
        if reason:
            graph["issues"].append({"id": row.get("id", row.get("edge_id", row.get("group_id"))),
                                    "group_id": row.get("group_id"), "reason": reason})

    concepts = graph["concepts"]
    for concept in concepts.values():
        name = concept.get("name")
        aliases = concept.get("aliases", [])
        kind = concept.setdefault("kind", "term")
        reason = _evidence_issue(concept, catalog, claims)
        if (not isinstance(name, str) or not name.strip()
                or kind not in {"term", "role", "product", "capability", "need", "cooperation"}):
            reason = "개념 이름 또는 유형을 확인하세요."
        elif not isinstance(aliases, list) or any(not isinstance(alias, str) for alias in aliases):
            reason = "개념의 별칭을 문자열 배열로 기록하세요."
        elif kind == "term" and not (concept.get("context") and concept.get("definition")):
            reason = "용어의 맥락 또는 뜻이 없습니다."
        check(concept, reason)
        for relation in ("related", "broader"):
            for target in concept.get(relation, []):
                if target not in concepts:
                    graph["issues"].append({"id": concept["id"], "reason": f"{relation} 대상 누락 {target}"})

    for entity in graph["entities"].values():
        reason = ""
        if not entity.get("name") or entity.get("kind") not in _ACTORS | _PRODUCT:
            reason = "주체 또는 제품의 이름과 유형을 확인하세요."
        elif entity.get("group_id") not in catalog["groups"]:
            reason = "주체 또는 제품의 소속 그룹을 확인하세요."
        check(entity, reason)

    nodes = {**concepts, **graph["entities"]}
    intents = {}
    for row in knowledge.get("request_intents", []):
        gid, fid = row.get("group_id"), row.get("fact_id")
        if isinstance(gid, str) and isinstance(fid, str):
            intents.setdefault((gid, fid), []).append(dict(row))
    for edge in graph["edges"].values():
        check(edge, _edge_issue(edge, nodes) or _evidence_issue(edge, catalog, claims))
        if edge.get("predicate") == "requests":
            gid = edge.get("group_id")
            edge["intent_assessments"] = [
                row for fid in edge.get("fact_ids", [])
                for row in intents.get((gid, fid), [])
            ]
    for raw in knowledge.get("classifications", []):
        row = {"ai_generated": True, **raw}
        check(row, _classification_issue(row, graph))
        row["usable"] = row["usable"] and bool(row.get("edge_id"))
        graph["classifications"].append(row)
    return graph
