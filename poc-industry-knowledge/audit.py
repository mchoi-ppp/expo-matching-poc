"""Summarize automatic acceptance checks for a saved knowledge snapshot."""

from collections import Counter, defaultdict

from reasoning import evaluate, support_ids


_BLOCKED = {"보류", "반려"}
_ROLE_FACT_FIELDS = {"제공 역량", "제품·서비스", "사업 정보"}
_ENRICHED = {"신규", "조건 구체화"}
_REVIEW_STATES = ("미검토", "승인", "보류", "반려")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _available(row, decisions):
    return (row.get("usable", True) and not row.get("conflict")
            and decisions.get(row["id"]) not in _BLOCKED)


def _declared_role(edge):
    return edge.get("object" if edge.get("predicate") == "has_role" else "role")


def _confirmed_facts(facts):
    return {
        key for key, fact in facts.items()
        if fact.get("status") == "확인" and _text(fact.get("value"))
        and any(q.get("usable") and all(_text(q.get(k)) for k in ("image_id", "page_id", "ref", "quote"))
                for q in fact.get("evidence", []))
    }


def _trace(graph, row, items, available, facts, claims):
    support = support_ids(graph, row["id"])
    gid = row.get("group_id")
    identifiers = [row["id"], *support["item_ids"]]
    if any(key not in available or items[key].get("group_id") not in (None, gid)
           for key in identifiers):
        return None
    if any(key not in facts or key[0] != gid for key in support["fact_keys"]):
        return None
    source_ids = [key for key in support["item_ids"] if key in claims]
    field = row.get("field")
    if field and any(claims[key]["field"] not in ("공통", field) for key in source_ids):
        return None
    return {
        "group_id": gid,
        "fact_ids": [fid for _, fid in support["fact_keys"]],
        "source_ids": source_ids,
        "original_ids": list(dict.fromkeys(claims[key]["original_id"] for key in source_ids)),
        "concept_ids": [key for key in support["item_ids"] if key in graph["concepts"]],
    }


def _representatives(candidates):
    """Assign at most one field to each group, moving earlier matches as needed."""
    owner = {}

    def assign(field, visited):
        groups = candidates[field]
        for gid in groups:
            if gid not in owner:
                owner[gid] = field
                return True
        for gid in groups:
            if gid not in visited:
                visited.add(gid)
                if assign(owner[gid], visited):
                    owner[gid] = field
                    return True
        return False

    for field in candidates:
        assign(field, set())
    by_field = {field: gid for gid, field in owner.items()}
    return {field: by_field[field] for field in candidates if field in by_field}


def summarize(snapshot: dict, targets: dict) -> dict:
    """Report coverage, traceable evidence, volume targets and current review states."""
    graph, results, decisions = (snapshot[key] for key in ("graph", "results", "decisions"))
    groups, facts = (graph["catalog"][key] for key in ("groups", "facts"))
    originals = graph["sources"]["originals"]
    items = {**graph["sources"]["claims"], **graph["concepts"], **graph["entities"], **graph["edges"],
             **{row["id"]: row for row in graph["proposals"]}}
    available = {key for key, row in items.items() if _available(row, decisions)}
    claims = {
        key: claim for key, claim in graph["sources"]["claims"].items()
        if key in available and claim.get("usable") and claim.get("original_id") in originals
    }
    available -= graph["sources"]["claims"].keys() - claims.keys()
    confirmed = _confirmed_facts(facts)

    def trace(row):
        return _trace(graph, row, items, available, confirmed, claims)

    gaps = []
    fields = dict.fromkeys(targets["fields"])
    if len(groups) != targets["groups"] or not groups:
        gaps.append(f"기존 그룹은 {targets['groups']}개가 필요하며, 저장된 원본에는 {len(groups)}개가 있습니다.")
    missing, extra = groups.keys() - results.keys(), results.keys() - groups.keys()
    if missing or extra:
        gaps.append(f"원본과 결과의 그룹 ID가 다릅니다. 누락 {sorted(missing)}, 추가 {sorted(extra)}.")
    limit = min(50, targets["max_originals"])
    if len(originals) > limit:
        gaps.append(f"공개 원문 {len(originals)}건이 상한 {limit}건을 넘습니다.")

    classifications = defaultdict(lambda: defaultdict(set))
    uncertain = set()
    classified_rows = set()
    class_paths = {}
    for row in graph["classifications"]:
        gid = row.get("group_id")
        if gid not in groups:
            continue
        field, edge_id, role = (row.get(key) for key in ("field", "edge_id", "role"))
        if _text(row.get("reason")) and not any((field, edge_id, role)):
            uncertain.add(gid)
        if not row.get("usable"):
            continue
        edge = graph["edges"].get(edge_id, {})
        if (not _text(field) or edge.get("field") != field or edge.get("group_id") != gid
                or role != _declared_role(edge)
                or not any(facts.get((gid, fid), {}).get("field") in _ROLE_FACT_FIELDS
                           for fid in edge.get("fact_ids", []))):
            continue
        classified_rows.add(gid)
        path = trace(edge)
        if path and role in path["concept_ids"] and path["fact_ids"]:
            classifications[gid][field].add(role)
            if path["source_ids"]:
                class_paths.setdefault((gid, field), {**path, "edge_id": edge_id, "role_id": role})

    current = evaluate(graph, decisions)
    candidates = {field: {} for field in fields}
    hypothesis_paths = []
    enriched = set()
    hold_groups = set()
    evidence_holds = set()
    field_hypotheses = defaultdict(set)
    field_holds = defaultdict(set)
    for gid in groups:
        group_result = results.get(gid, {})
        hypotheses = group_result.get("hypotheses", [])
        omitted = [row["id"] for row in current[gid]["hypotheses"] if row not in hypotheses]
        if omitted:
            gaps.append(f"현재 근거로 확인된 가설이 저장된 결과에 없습니다. {gid} / {omitted}")
        for row in hypotheses:
            item_id, field = row.get("id"), row.get("field")
            stored = items.get(item_id)
            path = trace(stored) if stored else None
            if (row not in current[gid]["hypotheses"] or not path or not path["fact_ids"]
                    or not path["source_ids"] or not all(_text(row.get(k)) for k in ("reason", "delta"))):
                gaps.append(f"가설의 카탈로그 인용, 공개 근거 또는 비교 설명을 대조할 수 없습니다. {gid} / {item_id}")
                continue
            proof = {**path, "field": field, "hypothesis_id": item_id, "edge_id": row["edge_id"],
                     "change": row["change"], "delta": row["delta"]}
            hypothesis_paths.append(proof)
            field_hypotheses[field].add(gid)
            if field in candidates:
                role = _declared_role(graph["edges"][proof["edge_id"]])
                if row["change"] in _ENRICHED:
                    enriched.add(field)
                if role in classifications[gid].get(field, ()) and role in proof["concept_ids"]:
                    candidates[field].setdefault(gid, {**proof, "role_id": role})
        for hold in group_result.get("holds", []):
            reason = hold.get("reason")
            if hold in current[gid]["holds"] and _text(reason):
                hold_groups.add(gid)
                if not reason.startswith("관련 검토 항목이 "):
                    evidence_holds.add(gid)
                for field in ([hold["field"]] if hold.get("field") else classifications[gid]):
                    field_holds[field].add(gid)
        for field in fields:
            path = class_paths.get((gid, field))
            if path:
                candidates[field].setdefault(gid, {**path, "hypothesis_id": None})

    classified = {gid for gid, rows in classifications.items() if rows}
    unresolved = (uncertain | (classified_rows & hold_groups)) - classified
    unaccounted = groups.keys() - classified - unresolved
    if unaccounted:
        gaps.append(f"분야·역할 또는 미확정 사유가 없는 그룹이 {len(unaccounted)}개 있습니다. {sorted(unaccounted)}")
    # A verified hypothesis has priority over a classification-only trace.
    for field, paths in candidates.items():
        candidates[field] = dict(sorted(paths.items(), key=lambda item: item[1]["hypothesis_id"] is None))
    representatives = _representatives(candidates)
    uncovered = fields.keys() - representatives.keys()
    if not fields or uncovered:
        gaps.append(f"분야별로 서로 다른 대표 그룹을 배정할 수 없습니다. 미배정 분야 {sorted(uncovered)}.")
    required_enriched = targets["minimum_enriched_fields"]
    if len(enriched) < required_enriched:
        gaps.append(f"신규 설명 또는 조건 구체화가 {required_enriched}개 분야에 필요하며, {len(enriched)}개 분야에서 확인됐습니다.")
    if not evidence_holds:
        gaps.append("근거가 부족해 보류한 그룹이 한 곳 이상 필요합니다.")

    field_originals, field_cases, field_concepts = defaultdict(set), defaultdict(set), defaultdict(set)
    for claim in claims.values():
        field_originals[claim["field"]].add(claim["original_id"])
        if claim.get("case_eligible") and _text(claim.get("case_id")):
            field_cases[claim["field"]].add(claim["case_id"])
    terms = set()
    for key, concept in graph["concepts"].items():
        if concept.get("kind") != "term":
            continue
        path = trace(concept)
        if not path or not (path["fact_ids"] or path["source_ids"]):
            continue
        terms.add(key)
        term_fields = {claims[sid]["field"] for sid in path["source_ids"]}
        if path["fact_ids"] and _text(concept.get("field")):
            term_fields.add(concept["field"])
        for field in term_fields:
            field_concepts[field].add(key)

    states = Counter(row["state"] for row in snapshot["queue"].values())
    cases = set().union(*field_cases.values())
    counts = {
        "groups": len(results), "source_groups": len(groups), "classified_groups": len(classified),
        "unresolved_groups": len(unresolved), "originals": len(originals), "cases": len(cases),
        "concepts": len(terms), "hypothesis_groups": len(set().union(*field_hypotheses.values())),
        "hold_groups": len(hold_groups), "evidence_hold_groups": len(evidence_holds),
        "enriched_fields": len(enriched), "review": {state: states[state] for state in _REVIEW_STATES},
        "by_field": {
            field: {"originals": len(field_originals[field]), "cases": len(field_cases[field]),
                    "concepts": len(field_concepts[field]), "hypothesis_groups": len(field_hypotheses[field]),
                    "hold_groups": len(field_holds[field])}
            for field in dict.fromkeys(("공통", *fields, *field_originals, *field_concepts,
                                         *field_hypotheses, *field_holds))
        },
    }
    volumes = [("공통 원문", len(field_originals["공통"]), targets["common"]),
               *((f"{field} 원문", len(field_originals[field]), targets["per_field"]) for field in fields),
               ("공개 협업 사례", len(cases), targets["cases"]),
               ("용어집 핵심 개념", len(terms), targets["concepts"])]
    provisional_gaps = [
        f"{label} {actual}건 (잠정 목표 {low}~{high}건). "
        + ("현재 근거와 검토 상태에서 사용할 수 있는 항목이 목표 하한보다 적습니다."
           if actual < low else "사용 가능한 항목 수가 잠정 목표 상한보다 많습니다.")
        for label, actual, (low, high) in volumes if not low <= actual <= high
    ]
    return {
        "counts": counts, "gaps": gaps, "provisional_gaps": provisional_gaps,
        "representatives": representatives, "passed": not gaps,
        "representative_paths": {field: candidates[field][gid] for field, gid in representatives.items()},
        "hypothesis_paths": hypothesis_paths,
    }
