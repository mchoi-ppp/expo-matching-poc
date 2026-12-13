"""Link-driven SVG inspection of recorded relationships."""

from collections import defaultdict

from pipeline_web import STATUSES, _read
from web import _details, _e, _link, _links, _section

MODES = {"all": "전체", "areas": "영역 ↔ 영역", "membership": "영역 ↔ 업체", "companies": "업체 ↔ 업체"}
KINDS = {"area": "비즈니스 영역", "actor": "문서상 업체·브랜드", "company": "업체", "brand": "브랜드",
         "partner_type": "상대 업체 유형"}
RELATIONS = {"observed": "문서에 기록된 관계", "hypothesis": "AI 가설", "mapping": "분류 · AI 해석",
             "generic": "공개 자료의 일반 관계", "documented_request": "문서에 기록된 요청"}
PREDICATES = {"includes_actor": "영역 소속", "documented_relationship": "공개 문서 관계",
              "area_relation": "영역 간 관계", "potential_partner_type": "협력 가능 업체 유형"}
ACTORS = {"actor", "company", "brand"}


def _graph(run):
    graph = _read(run.directory, "graph.json")
    nodes = {row["id"]: row for row in graph["nodes"]}
    edges = {row["id"]: row for row in graph["edges"]}
    if len(nodes) != len(graph["nodes"]) or len(edges) != len(graph["edges"]):
        raise ValueError("그래프 식별자가 중복되었습니다.")
    for edge in edges.values():
        if edge["subject"] not in nodes or edge["object"] not in nodes:
            raise ValueError("관계에 연결된 노드를 찾을 수 없습니다.")
    return nodes, edges, graph.get("holds", [])


def _classify(edge, nodes):
    subject = nodes[edge["subject"]]["kind"]
    obj = nodes[edge["object"]]["kind"]
    if subject == obj == "area":
        return "areas"
    if (subject == "area" and obj in ACTORS) or (obj == "area" and subject in ACTORS):
        return "membership"
    if subject in ACTORS and (obj in ACTORS or obj == "partner_type"):
        return "companies"
    return ""


def _node_label(node):
    return node.get("name") or node["id"]


def _relation(edge):
    return RELATIONS.get(edge.get("relation_kind"), "기록된 관계")


def _edge_label(edge, nodes):
    sep = " – " if edge.get("direction") == "undirected" else " → "
    return sep.join(_node_label(nodes[edge[key]]) for key in ("subject", "object"))


def _href(run, mode, *, node="", edge=""):
    args = {"mode": mode}
    if node:
        args["node"] = node
    if edge:
        args["edge"] = edge
    return run.url(graph=True, fragment="relationship" if edge else "graph-board", **args)


def _node_rows(nodes):
    lanes = defaultdict(list)
    for key, row in nodes.items():
        kind = row["kind"]
        lane = 0 if kind == "area" else 2 if kind == "partner_type" else 1
        lanes[lane].append((key, row))
    return {lane: sorted(items, key=lambda item: (item[1].get("case_id") is not None, _node_label(item[1])))
            for lane, items in sorted(lanes.items())}


def _svg(run, mode, nodes, edges, area_counts, selected, selected_edge):
    lanes = _node_rows(nodes)
    if not lanes:
        return ""
    coords = {}
    height = max(154, 60 + 69 * max(len(items) for items in lanes.values()))
    width = 78 + 310 * (len(lanes) - 1) + 216
    related = set()
    if selected:
        related.add(selected)
        for edge in edges.values():
            if selected in (edge["subject"], edge["object"]):
                related.update((edge["subject"], edge["object"]))
    for lane_index, rows in enumerate(lanes.values()):
        x = 39 + lane_index * 310
        top = (height - len(rows) * 69) // 2 + 8
        for i, (key, _) in enumerate(rows):
            coords[key] = x, top + i * 69
    edges_html = []
    parallel = defaultdict(list)
    for key, edge in edges.items():
        parallel[tuple(sorted((edge["subject"], edge["object"])))].append(key)
    for key, edge in edges.items():
        start, end = edge["subject"], edge["object"]
        ax, ay = coords[start]
        bx, by = coords[end]
        peers = parallel[tuple(sorted((start, end)))]
        offset = (peers.index(key) - (len(peers) - 1) / 2) * 13
        ay += 24 + offset
        by += 24 + offset
        if ax == bx:
            ax += 216
            bx += 216
            side = ax + 31 + abs(offset)
            d = f"M {ax} {ay} C {side} {ay} {side} {by} {bx+2} {by}"
        else:
            if ax < bx:
                ax += 216
                bx -= 2
            else:
                bx += 218
            travel = abs(ax - bx) * .44
            sign = 1 if ax < bx else -1
            d = f"M {ax} {ay} C {ax + sign*travel} {ay} {bx - sign*travel} {by} {bx} {by}"
        state = "is-selected" if key == selected_edge else "is-related" if selected in (start, end) else (
            "is-muted" if selected else "")
        kind = edge.get("relation_kind")
        kind = kind if kind in RELATIONS else "generic"
        label = f"{_edge_label(edge, nodes)} · {_relation(edge)}"
        marker = "" if edge.get("direction") == "undirected" else ' marker-end="url(#pw-arrow)"'
        edges_html.append(
            f'<a href="{_e(_href(run, mode, node=selected, edge=key))}" data-edge="{_e(key)}" '
            f'class="pw-edge {kind} {state}" aria-label="{_e(label)}">'
            f'<title>{_e(label)}</title><path class="pw-edge-hit" d="{d}"/>'
            f'<path class="pw-edge-line" d="{d}"{marker}/></a>'
        )
    nodes_html = []
    for key, node in nodes.items():
        x, y = coords[key]
        kind = KINDS.get(node["kind"], "주체")
        label = _node_label(node)
        detail = f"소속 그룹 {area_counts.get(key, 0)}개" if node["kind"] == "area" else kind
        state = "is-selected" if key == selected else "is-related" if key in related else (
            "is-muted" if selected else "")
        cls = node["kind"] if node["kind"] in KINDS else "actor"
        short = label if len(label) <= 16 else label[:15] + "…"
        nodes_html.append(
            f'<a href="{_e(_href(run, mode, node=key))}" data-node="{_e(key)}" '
            f'class="pw-node {cls} {state}" aria-label="{_e(label)} · {_e(kind)}">'
            f'<title>{_e(label)}</title><rect x="{x}" y="{y}" width="216" height="48" rx="8"/>'
            f'<text x="{x+13}" y="{y+20}" class="pw-node-name">{_e(short)}</text>'
            f'<text x="{x+13}" y="{y+37}" class="pw-node-type">{_e(detail)}</text></a>'
        )
    return (
        '<div class="pw-svg"><svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {width} {height}" aria-label="선택 가능한 관계 그래프">'
        '<defs><marker id="pw-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto">'
        '<path d="M 0 0 L 8 4 L 0 8 z" class="pw-arrow"/></marker></defs>'
        + "".join(edges_html) + "".join(nodes_html) + "</svg></div>"
    )


def _inspect(run, mode, nodes, edges, selected, edge_id):
    if edge_id:
        e = edges[edge_id]
        source_type = {"public": "공개 자료", "catalog": "카탈로그",
                       "public+catalog": "공개 자료와 카탈로그"}
        attributes = {
            **e, "evidence_type": source_type.get(e.get("evidence_type"), "기록 없음"),
            "predicate": PREDICATES.get(e.get("predicate"), e.get("predicate")),
            "product_label": nodes.get(e.get("product"), {}).get("name"),
        }
        body = (
            f'<p class="pw-status">{_e(_relation(e))}</p><p><strong>{_e(_edge_label(e, nodes))}</strong></p>'
            + _details(attributes, (("predicate", "관계 유형"), ("period", "관측 시점"), ("field", "분야"),
                          ("evidence_type", "출처 유형"), ("review_state", "검토 상태"),
                          ("product_label", "제품 범위"), ("condition", "가설 조건"),
                          ("uncertainty", "불확실성")))
            + _links([_link(_href(run, mode, node=e[k]), _node_label(nodes[e[k]])) for k in ("subject", "object")])
        )
        if e.get("role"):
            body += f'<p>참조한 역할 · {run.concept_link(e["role"])}</p>'
        proof = "".join(run.fact_card(r) for r in e.get("fact_refs", []))
        proof += "".join(run.source_card(i) for i in e.get("source_ids", []))
        return _section("선택 관계와 근거", body + (proof or "<p>연결된 근거 없음</p>"))
    if selected:
        n = nodes[selected]
        connected = [e for e in edges.values() if selected in (e["subject"], e["object"])]
        body = (
            f"<p><strong>{_e(_node_label(n))}</strong> · {_e(KINDS.get(n['kind'], n['kind']))}</p>"
            + _details(n, (("field", "분야"), ("case_id", "문서 사례"), ("definition", "정의"), ("scope", "범위")))
            + _links([_link(_href(run, mode, node=selected, edge=e["id"]),
                            f"{_edge_label(e, nodes)} · {_relation(e)}") for e in connected])
            + ("<p>이 노드와 직접 연결된 관계 없음</p>" if not connected else "")
            + "".join(run.source_card(i) for i in n.get("source_ids", []))
        )
        return _section("선택 노드와 연결", body)
    return _section("관계 살펴보기", "<p>노드나 연결선을 선택하면 적용 범위와 근거를 볼 수 있습니다.</p>")


def graph_page(run, params):
    state = run.stage_state(7)
    if state != "complete":
        return (f'<section><h2>최종 그래프</h2><p>{STATUSES[state]} · 7단계 산출물이 필요합니다.</p>'
                f'<p>{_link(run.url(7), "보강 결과 확인")}</p></section>')
    try:
        nodes, edges, holds = _graph(run)
    except FileNotFoundError:
        return "<section><h2>최종 그래프</h2><p>결과 없음 · graph.json이 저장되지 않았습니다.</p></section>"
    mode = params.get("mode", ["all"])[0]
    if mode not in MODES:
        raise ValueError("그래프의 관계 유형을 선택하세요.")
    selected, edge_id = (params.get(k, [""])[0] for k in ("node", "edge"))
    if (selected and selected not in nodes) or (edge_id and edge_id not in edges):
        raise ValueError("이 실행에서 선택한 노드 또는 관계를 찾을 수 없습니다.")
    modes = {key: _classify(e, nodes) for key, e in edges.items()}
    memberships = defaultdict(set)
    for key, edge in edges.items():
        if modes[key] == "membership":
            left, right = edge["subject"], edge["object"]
            area, actor = (left, right) if nodes[left]["kind"] == "area" else (right, left)
            group_id = nodes[actor].get("group_id")
            if group_id:
                memberships[area].add(group_id)
    area_counts = {area: len(groups) for area, groups in memberships.items()}
    # Keep a selected relationship inspectable when it came from a different view.
    drawing = {key: edge for key, edge in edges.items()
               if modes[key] and (mode == "all" or modes[key] == mode)}
    endpoints = {e[k] for e in drawing.values() for k in ("subject", "object")}
    visible = {key: row for key, row in nodes.items()
               if key in endpoints or (row["kind"] == "area" and mode != "companies")
               or (key == selected and key in nodes and mode != "areas")}
    empty = {
        "areas": "영역 간 연결 근거 없음 · 이번 실행에서 두 영역을 잇는 관계가 관측되지 않았습니다.",
        "membership": "영역에 매핑한 업체 결과 없음",
        "companies": "업체 간 문서 관계와 협력 유형 가설 결과 없음",
        "all": "표시할 영역 또는 업체 관계 없음",
    }
    filters = "".join(
        f'<a href="{_e(_href(run, key, node=selected))}"' + (' aria-current="page"' if mode == key else "")
        + f'>{_e(label)}</a>' for key, label in MODES.items()
    )
    options = "".join(
        f'<option value="{_e(key)}"{" selected" if selected == key else ""}>{_e(_node_label(row))}</option>'
        for key, row in sorted(nodes.items(), key=lambda item: _node_label(item[1])) if row["kind"] in ACTORS
    )
    picker = (
        '<form method="get" class="filter"><input type="hidden" name="run"'
        f' value="{_e(run.name)}"><input type="hidden" name="mode" value="{mode}">'
        '<label for="pw-actor">업체·브랜드</label><select id="pw-actor" name="node">'
        f'<option value="">전체 보기</option>{options}</select><button>강조</button></form>'
    )
    legend = (
        '<ul class="pw-legend"><li>실선 · 문서 관계 / 분류</li><li class="hypothesis">점선 · AI 가설</li>'
        '<li class="generic">파선 · 공개 자료의 일반 관계</li></ul>'
    )
    evidence_list = _links([
        _link(_href(run, mode, node=selected, edge=key),
              f"{_edge_label(e, nodes)} · {_relation(e)}") for key, e in drawing.items()
    ])
    return (
        '<p class="lead">관계를 탐색하고 선택한 업체의 직접 연결과 출처를 확인합니다.</p>'
        f'<nav class="pw-modes" aria-label="그래프 관계 유형">{filters}</nav>{picker}{legend}'
        + '<div id="graph-board">' + _section("선택한 실행의 관계", (
            (f'<p><strong>선택 · {_e(_node_label(nodes[selected]))}</strong></p>' if selected else "")
            + f'<p class="pw-graph-count">노드 {len(visible)}개 · 연결 {len(drawing)}개'
            + (f' · 내보내기 보류 {len(holds)}개' if holds else "") + '</p>'
            + (f'<p class="pw-empty">{_e(empty[mode])}</p>' if not drawing else "")
            + _svg(run, mode, visible, drawing, area_counts, selected, edge_id)
        )) + "</div>"
        + '<div id="relationship">' + _inspect(run, mode, nodes, edges, selected, edge_id) + '</div>'
        + (_section("관계 목록", evidence_list) if evidence_list else "")
    )
