"""Server-rendered local workspace for tracing and reviewing evidence."""

import json
import re
import sqlite3
from hashlib import sha256
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from audit import summarize
from reasoning import support_ids
from store import decide, snapshot


_PORT = 8765
_STYLE = Path(__file__).with_name("style.css")
_CROPS = _STYLE.resolve().parent.parent / "poc-catalog-analysis" / "review" / "full" / "assets" / "evidence"
_STATES = ("미검토", "승인", "보류", "반려")
_COVERAGE = {"complete": "근거 모두 연결", "partial": "근거 일부 연결", "missing": "연결된 근거 없음"}
_KINDS = {"claim": "공개 주장", "concept": "개념", "entity": "주체", "edge": "관계", "proposal": "가설"}


def _e(value):
    return escape("" if value is None else str(value))


def _url(path, **query):
    return path + ("?" + urlencode(query) if query else "")


def _link(url, label):
    return f'<a href="{_e(url)}">{_e(label)}</a>'


def _page(title, body, active=""):
    navigation = "".join(
        f'<a href="{path}"' + (' aria-current="page"' if path == active else "") + f'>{label}</a>'
        for path, label in (("/", "그룹"), ("/review", "검토 목록"), ("/summary", "분야별 집계"),
                            ("/pipeline", "파이프라인"))
    )
    return f"""<!doctype html>
<html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_e(title)} · 산업 지식 검토</title><link rel="stylesheet" href="/style.css">
<body><a class="skip" href="#main">본문으로 이동</a>
<header><a class="brand" href="/">산업 지식 검토</a><nav aria-label="주 메뉴">{navigation}</nav></header>
<main id="main"><h1>{_e(title)}</h1>{body}</main></body></html>"""


def _details(row, labels):
    fields = "".join(f"<dt>{label}</dt><dd>{_e(row[key])}</dd>" for key, label in labels
                     if row.get(key))
    return f"<dl>{fields}</dl>" if fields else ""


def _section(title, content, empty="기록이 없습니다."):
    return f"<section><h2>{_e(title)}</h2>" + (content or f"<p>{_e(empty)}</p>") + "</section>"


def _crop_name(citation):
    ref = citation.get("ref")
    if citation.get("usable") is not True or not isinstance(ref, str) or not ref:
        return ""
    name = sha256(ref.encode()).hexdigest()[:20] + ".jpg"
    return name if citation.get("preview") == f"assets/evidence/{name}" else ""


def _crop_file(data, name):
    if not re.fullmatch(r"[a-f0-9]{20}\.jpg", name):
        return None
    if not any(_crop_name(citation) == name
               for fact in data["graph"]["catalog"]["facts"].values()
               for citation in fact.get("evidence", [])):
        return None
    root = _CROPS.resolve()
    path = root / name
    return path if not path.is_symlink() and path.is_file() else None


def _public_url(value):
    if not isinstance(value, str) or any(char.isspace() or ord(char) < 32 for char in value):
        return ""
    try:
        url = urlsplit(value)
        if url.scheme in ("http", "https") and url.hostname and url.username is None:
            return value
    except ValueError:
        pass
    return ""


class Evidence:
    """Keep the displayed links and their evidence cards in the same order."""

    def __init__(self, data, group_id=None):
        self.data = data
        self.group_id = group_id
        self.facts = data["graph"]["catalog"]["facts"]
        self.claims = data["graph"]["sources"]["claims"]
        self.cards = {}

    def facts_for(self, group_id, fact_ids):
        links = []
        for key in fact_ids:
            fact = self.facts.get((group_id, key))
            if not fact:
                continue
            prefix = "evidence-" if self.group_id else f"evidence-catalog:{quote(group_id, safe='')}:"
            anchor = prefix + quote(key, safe="")
            if (group_id, key) not in self.cards:
                citations = []
                for citation in fact.get("evidence", []):
                    if not citation.get("usable"):
                        continue
                    crop = _crop_name(citation)
                    image = ""
                    if crop:
                        path = "/evidence/" + crop
                        image = (f'<a href="{path}"><img src="{path}" loading="lazy" '
                                 'alt="인용문이 실린 카탈로그 원문 부분 이미지"></a>')
                    citations.append(
                        f'<blockquote>{_e(citation.get("quote"))}</blockquote>'
                        + _details(citation, (("image_id", "이미지"), ("page_id", "페이지"), ("ref", "원문 위치")))
                        + image
                    )
                self.cards[group_id, key] = (
                    anchor,
                    f'<article id="{_e(anchor)}"><h3>카탈로그 · {_e(fact.get("field", key))}</h3>'
                    + _details(fact, (("value", "추출 내용"), ("status", "추출 상태")))
                    + ("".join(citations) or "<p>대조가 완료된 인용이 없습니다.</p>") + "</article>"
                )
            links.append(_link("#" + quote(anchor), fact.get("value") or key))
        return links

    def claims_for(self, source_ids):
        links = []
        fact_ids = {key for _, key in self.facts}
        for key in source_ids:
            claim = self.claims.get(key)
            if not claim:
                continue
            anchor = "evidence-" + ("public:" if key in fact_ids else "") + quote(key, safe="")
            title = claim.get("title", key)
            if (None, key) not in self.cards:
                url = _public_url(claim.get("url"))
                state = self.data.get("decisions", {}).get(key, "미검토")
                author = "AI 정리" if claim.get("ai_generated") else "공개 출처 기록"
                review = _link(_url("/review", item=key), f"검토 상태 · {state}")
                self.cards[None, key] = (
                    anchor,
                    f'<article id="{_e(anchor)}"><h3>공개 자료 · {_e(title)}</h3>'
                    f'<p>{_e(author)} · {review}</p>'
                    + _details(claim, (("claim", "저장된 설명"), ("publisher", "발행처"), ("location", "원문 위치"),
                                      ("scope", "적용 범위"), ("published_at", "발행일"),
                                      ("checked_at", "확인일"), ("as_of", "기준일"), ("event_date", "사례 일자"),
                                      ("reason", "제외 사유")))
                    + (f"<p>{_link(url, '공개 원문 열기')}</p>" if url else "") + "</article>"
                )
            links.append(_link("#" + quote(anchor), title))
        return links

    def first_href(self, group_id, keys):
        for key in keys:
            card = self.cards.get((group_id, key))
            if card:
                return "#" + quote(card[0])
        return ""

    def render(self):
        return _section("근거 자료", '<div class="evidence">' + "".join(
            markup for _, markup in self.cards.values()
        ) + "</div>") if self.cards else ""


def _links(links):
    return "<ul>" + "".join(f"<li>{link}</li>" for link in links) + "</ul>" if links else ""


def _classifications(data, group_id, evidence):
    graph = data["graph"]
    rows = []
    for row in graph.get("classifications", []):
        if row.get("group_id") != group_id:
            continue
        role = graph.get("concepts", {}).get(row.get("role"), {})
        edge = graph.get("edges", {}).get(row.get("edge_id"), {})
        if not row.get("usable"):
            if row.get("reason"):
                rows.append(f"<li>미확정 · {_e(row['reason'])}</li>")
            continue
        path = support_ids(graph, row["edge_id"])
        decisions = data.get("decisions", {})
        blocking = any(decisions.get(key) in ("보류", "반려") for key in [row["edge_id"], *path["item_ids"]])
        status = " · 근거 재검토" if blocking else ""
        origin = "AI 분류" if row.get("ai_generated") else "저장된 분류"
        review = _link(_url("/review", item=row["edge_id"]), decisions.get(row["edge_id"], "미검토"))
        catalog = evidence.facts_for(group_id, [fid for gid, fid in path["fact_keys"] if gid == group_id])
        public = evidence.claims_for(path["item_ids"])
        rows.append(f"<li>{_e(row['field'])} · {_e(role.get('name', row['role']))}{status}"
                    f" <small>{origin} · {review}</small>"
                    + _details(edge, (("period", "표기 시점"),)) + _links(catalog + public) + "</li>")
    return _section("분야와 역할", "<ul>" + "".join(rows) + "</ul>" if rows else "", "분야·역할이 미확정입니다.")


def _trace_branch(y, href, label):
    line = f"M24 {y} H96 L155 50"
    visible = (f'<path class="trace-line" d="{line}" fill="none" stroke="currentColor" stroke-width="3"/>'
               f'<circle cx="24" cy="{y}" r="6" fill="currentColor"/>')
    if not href:
        return visible
    return (
        f'<a href="{_e(href)}" aria-label="{label}">'
        f'<path d="{line}" fill="none" stroke="transparent" stroke-width="24"/>{visible}</a>'
    )


def _hypotheses(rows, group_id, selected, evidence):
    if not rows:
        return _section("보강 가설", "", "현재 근거를 연결한 가설이 없습니다.")
    row = next((r for r in rows if r["id"] == selected), rows[0])
    options = [
        _link(_url("/group", id=group_id, hypothesis=h["id"]) + "#hypotheses", h.get("plan", h["id"]))
        for h in rows if h["id"] != row["id"]
    ]
    catalog = evidence.facts_for(group_id, row.get("fact_ids", []))
    public = evidence.claims_for(row.get("source_ids", []))
    catalog_branch = _trace_branch(
        25, evidence.first_href(group_id, row.get("fact_ids", [])), "카탈로그 근거로 이동",
    )
    public_branch = _trace_branch(
        75, evidence.first_href(None, row.get("source_ids", [])), "공개 자료 근거로 이동",
    )
    plot = f"""<svg viewBox="0 0 360 100" role="group" aria-labelledby="trace-title">
<title id="trace-title">카탈로그 역량과 공개 산업 조건이 협업 가설에서 만나는 경로</title>
{catalog_branch}{public_branch}
<path d="M155 50 H336 M325 39 L336 50 L325 61" fill="none" stroke="currentColor" stroke-width="3"/></svg>"""
    change = row.get("change", "가설")
    maker = "AI 해석" if row.get("ai_generated", True) else "저장된 해석"
    review = _link(_url("/review", item=row["id"]), row.get("state", "미검토"))
    description = _details(row, (("plan", "협업 방식"), ("partner", "상대 업체 유형"),
                                 ("need", "잠재 니즈"), ("delta", "기존 가설과 차이"), ("reason", "연결 설명"),
                                 ("uncertainty", "한계"), ("question", "확인 질문")))
    return (
        '<section id="hypotheses"><h2>보강 가설</h2>'
        + (f"<h3>다른 가설</h3>{_links(options)}" if options else "")
        + f'<article><p class="status">{_e(change)} · {_e(maker)} · {review}</p>'
        + '<div class="trace"><div><h3>카탈로그 역량</h3>' + _links(catalog)
        + "<h3>공개 자료의 산업 조건</h3>" + _links(public)
        + f'</div>{plot}<div><h3>협업 조건</h3><p>{_e(row.get("condition"))}</p></div></div>'
        + description + "</article></section>"
    )


def _terms(data, group_id, selected, evidence):
    concepts = data["graph"].get("concepts", {})
    terms = {key: row for key, row in concepts.items()
             if row.get("kind", "term") == "term" and row.get("usable", True)}
    if not terms:
        return ""
    options = "".join(f'<option value="{_e(key)}"' + (" selected" if key == selected else "")
                      + f'>{_e(row.get("name", key))}</option>'
                      for key, row in sorted(terms.items(), key=lambda item: item[1].get("name", item[0])))
    form = (
        '<form class="filter" action="/group#terms" method="get">'
        f'<input type="hidden" name="id" value="{_e(group_id)}">'
        '<label for="term">용어</label><select id="term" name="term">'
        f'<option value="">용어 선택</option>{options}</select><button>뜻 보기</button></form>'
    )
    details = ""
    if selected in terms:
        row = terms[selected]
        related = {}
        for field in ("related", "broader"):
            ids = row.get(field)
            if isinstance(ids, list):
                related.update((key, concepts[key].get("name") or key)
                               for key in ids if isinstance(key, str) and key in concepts)
        proof = support_ids(data["graph"], selected)
        citations = evidence.facts_for(group_id, [fid for gid, fid in proof["fact_keys"] if gid == group_id])
        citations += evidence.claims_for(proof["item_ids"])
        state = data.get("decisions", {}).get(selected, "미검토")
        review = _link(_url("/review", item=selected), state)
        details = f'<article><h3>{_e(row.get("name", selected))}</h3><p>검토 상태 · {review}</p>' + _details(
            {**row, "aliases": ", ".join(row.get("aliases", [])),
             "related": ", ".join(related.values())},
            (("definition", "뜻"), ("context", "구별하는 맥락"), ("aliases", "원래 표현"), ("related", "관련·구별 용어")),
        ) + _links(citations) + "</article>"
    return f'<section id="terms"><h2>용어집</h2>{form}{details}</section>'


def render_group(data: dict, group_id: str, *, hypothesis="", term="") -> str:
    """Render a single group and the paths used for its current results."""
    group = data["graph"]["catalog"]["groups"][group_id]
    result = data["results"].get(group_id, {})
    evidence = Evidence(data, group_id)
    classification = _classifications(data, group_id, evidence)
    requests = []
    for row in result.get("requests", []):
        proof = evidence.facts_for(group_id, row.get("fact_ids", []))
        review = _link(_url("/review", item=row["id"]), row.get("state", "미검토"))
        interpretation = " · AI 해석" if row.get("ai_generated") else ""
        requests.append(f"<article><p>카탈로그 원문 근거{interpretation} · 검토 상태 {review}</p>"
                        + _details(row, (("target", "대상"), ("content", "요청 내용"))) + _links(proof) + "</article>")
    baseline = "".join(
        "<article>" + _details({**row, "questions": "\n".join(row.get("questions", [])),
                                "coverage": _COVERAGE.get(row.get("coverage"))},
                                (("partner", "대상"), ("plan", "기존 제안"), ("coverage", "카탈로그 근거"),
                                 ("reason", "기존 설명"),
                                 ("uncertainty", "한계"), ("questions", "확인 질문"))) + "</article>"
        for row in result.get("baseline", [])
    )
    hypotheses = _hypotheses(result.get("hypotheses", []), group_id, hypothesis, evidence)
    holds = []
    for row in result.get("holds", []):
        review = f'<p>{_link(_url("/review", item=row["id"]), "검토 항목 열기")}</p>' if row.get("id") else ""
        holds.append("<article>" + _details(row, (("plan", "검토 중인 가설"), ("reason", "보류 사유"),
                                                  ("question", "확인 질문"))) + review
                     + _links(evidence.facts_for(group_id, row.get("fact_ids", [])))
                     + _links(evidence.claims_for(row.get("source_ids", []))) + "</article>")
    terms = _terms(data, group_id, term, evidence)
    body = '<p class="lead">카탈로그와 공개 자료를 연결해 기록한 검토 초안입니다.</p>'
    if group.get("participant_label"):
        body += "<p>카탈로그에 참가업체로 표기되었습니다.</p>"
    body += (
        classification + _section("명시된 요청", "".join(requests), "원문에서 확인한 명시 요청이 없습니다.")
        + _section("기존 가설", baseline, "기존 카탈로그 분석의 가설이 없습니다.") + hypotheses
        + _section("보류", "".join(holds), "현재 보류 사유가 없습니다.") + terms + evidence.render()
    )
    return _page(group.get("name", group_id), body, "/")


def _groups(data, query):
    groups = data["graph"]["catalog"]["groups"]
    states = data["results"]
    cards = []
    for key, row in sorted(groups.items(), key=lambda item: item[1].get("name", item[0]).casefold()):
        name = row.get("name", key)
        aliases = row.get("aliases", [])
        if query.strip().casefold() not in " ".join([name, key, *aliases]).casefold():
            continue
        result = states.get(key, {})
        counts = (f"가설 {len(result.get('hypotheses', []))}건 · 보류 {len(result.get('holds', []))}건")
        cards.append(f'<li>{_link(_url("/group", id=key), name)}<span>{_e(counts)}</span></li>')
    return _page("그룹 검색", """
<p class="lead">카탈로그 그룹을 찾아 업체의 역할과 협업 조건을 검토합니다.</p>
<form class="filter" action="/" method="get"><label for="search">그룹명 또는 별칭</label>
""" + f'<input id="search" name="q" type="search" value="{_e(query)}"><button>검색</button></form>'
        f'<p class="status">전체 {len(groups)}개 그룹 중 {len(cards)}개</p>'
        + ('<ul class="records">' + "".join(cards) + "</ul>" if cards else "<p>검색 결과가 없습니다.</p>"), "/")


def _options(values, selected, all_label=None):
    empty = f'<option value="">{all_label}</option>' if all_label else ""
    return empty + "".join(
        f'<option value="{_e(value)}"' + (" selected" if value == selected else "")
        + f'>{_e(value)}</option>' for value in values
    )


def _review_title(key, row, nodes):
    for field in ("title", "name", "plan", "content"):
        if row.get(field):
            return row[field]
    endpoints = [nodes.get(row.get(field), {}).get("name") for field in ("subject", "object")]
    return " → ".join(name for name in endpoints if isinstance(name, str) and name) or key


def _review_item(data, key, item):
    graph = data["graph"]
    records = {"claim": graph["sources"]["claims"], "concept": graph["concepts"], "entity": graph["entities"],
               "edge": graph["edges"], "proposal": {row["id"]: row for row in graph["proposals"]}}
    row = records[item["kind"]][key]
    nodes = {**records["concept"], **records["entity"]}
    title = _review_title(key, row, nodes)
    evidence = Evidence(data)
    proof = support_ids(graph, key)
    citations = []
    for gid, fid in proof["fact_keys"]:
        citations.extend(evidence.facts_for(gid, [fid]))
    claims = [sid for sid in proof["item_ids"] if sid in graph["sources"]["claims"]]
    if item["kind"] == "claim":
        claims = [key]
    citations.extend(evidence.claims_for(claims))
    if item["kind"] == "edge":
        row = {**row, **{k: nodes.get(row.get(k), {}).get("name", row.get(k)) for k in ("subject", "object")}}
    generated = row.get("ai_generated", item["kind"] == "proposal")
    interpretation = "AI 생성" if generated else "저장된 출처 기록"
    history = "".join(
        f'<li><strong>{_e(entry["state"])}</strong> · {_e(entry["recorded_at"])}'
        + (" · 이전 근거 버전" if entry["revision"] != item["revision"] else "")
        + f'<p>{_e(entry["note"])}</p></li>' for entry in item["history"]
    )
    group = graph["catalog"]["groups"].get(item["group_id"])
    group_link = ""
    if group:
        group_link = f'<p>{_link(_url("/group", id=item["group_id"]), group["name"] + " 그룹 열기")}</p>'
    body = (
        f'<p>{_link("/review", "검토 목록")}</p><article>'
        f'<p class="status">{_e(_KINDS[item["kind"]])} · {_e(interpretation)} · {_e(item["state"])}</p>'
        + group_link + _details(
            {**row, "review_reason": item["reason"]},
            (("review_reason", "검토 사유"), ("definition", "뜻"), ("context", "맥락"), ("subject", "주체"),
             ("object", "대상"), ("field", "분야"), ("period", "시점"), ("condition", "조건"),
             ("delta", "기존 가설과 차이"), ("uncertainty", "한계"), ("question", "확인 질문")),
        ) + _links(citations) + "</article>" + evidence.render()
        + '<section><h2>판정 기록</h2><form class="decision" action="/decisions" method="post">'
        f'<input type="hidden" name="item" value="{_e(key)}">'
        f'<input type="hidden" name="revision" value="{_e(item["revision"])}">'
        '<label for="state">판정</label><select name="state" id="state" required>'
        + _options(_STATES[1:], item["state"], "판정 선택") + '</select>'
        '<label for="note">의견</label>'
        f'<textarea id="note" name="note" rows="4">{_e(item["note"])}</textarea>'
        '<button>판정 저장</button></form></section>'
        + _section("판정 이력", f"<ul>{history}</ul>" if history else "")
    )
    return _page(title, body, "/review")


def _review(data, state, reason):
    graph = data["graph"]
    groups = graph["catalog"]["groups"]
    names = {**graph["sources"]["claims"], **graph["concepts"], **graph["entities"], **graph["edges"],
             **{row["id"]: row for row in graph["proposals"]}}
    nodes = {**graph["concepts"], **graph["entities"]}
    queue = data["queue"]
    holds = [(gid, row["reason"]) for gid, result in data["results"].items() for row in result.get("holds", [])]
    reasons = sorted({row["reason"] for row in queue.values() if row["reason"]} | {why for _, why in holds})
    form = (
        '<form class="filter" method="get" action="/review">'
        '<label for="state">검토 상태</label><select id="state" name="state">'
        + _options(_STATES, state, "모든 상태") + '</select>'
        '<label for="reason">보류·검토 사유</label><select id="reason" name="reason">'
        + _options(reasons, reason, "모든 사유") + "</select><button>적용</button></form>"
    )
    items = []
    for key, row in queue.items():
        if (state and state != row["state"]) or (reason and reason != row["reason"]):
            continue
        kind = _KINDS[row["kind"]]
        title = _review_title(key, names[key], nodes)
        group = groups.get(row["group_id"], {}).get("name", "")
        summary = " · ".join(part for part in (row["state"], kind, group, row["reason"]) if part)
        items.append(f'<li>{_link(_url("/review", item=key), title)}<span>{_e(summary)}</span></li>')
    group_holds = [
        f'<li>{_link(_url("/group", id=gid), groups[gid].get("name", gid))}<span>{_e(why)}</span></li>'
        for gid, why in holds if not reason or why == reason
    ]
    body = (
        '<p class="lead">근거 충돌과 누락을 먼저 표시합니다. 각 항목에서 근거와 판정 이력을 확인할 수 있습니다.</p>'
        + f'<p>{_link("/summary", "분야별 집계 보기")}</p>{form}'
        + _section("판정 가능한 항목",
                   f'<p class="status">{len(items)}건</p><ul class="records">{"".join(items)}</ul>' if items else "",
                   "조건에 맞는 항목이 없습니다.")
        + _section("그룹 결과의 보류 사유",
                   f'<p class="status">{len(group_holds)}건 · 사유 필터 적용</p>'
                   f'<ul class="records">{"".join(group_holds)}</ul>' if group_holds else "")
    )
    return _page("검토 목록", body, "/review")


def _summary(data, report):
    counts = report["counts"]
    columns = (("originals", "공개 원문"), ("cases", "협업 사례"), ("concepts", "핵심 개념"),
               ("hypothesis_groups", "가설 그룹"), ("hold_groups", "보류 그룹"))
    categories = "".join(f'<th scope="col">{label}</th>' for _, label in columns)
    rows = []
    groups = data["graph"]["catalog"]["groups"]
    for field, metrics in counts["by_field"].items():
        path = report["representative_paths"].get(field)
        representative = "—"
        if path:
            gid = path["group_id"]
            params = {"id": gid}
            if path.get("hypothesis_id"):
                params["hypothesis"] = path["hypothesis_id"]
            representative = _link(_url("/group", **params), groups[gid].get("name", gid))
        rows.append(f'<tr><th scope="row">{_e(field)}</th>'
                    + "".join(f"<td>{metrics[k]}</td>" for k, _ in columns) + f"<td>{representative}</td></tr>")
    reviews = _links([_link(_url("/review", state=state), f"{state} {number}건")
                      for state, number in counts["review"].items()])
    status = "자동 연결 기준 충족" if report["passed"] else "자동 연결 기준 미충족"
    gaps = _section("자동 감사에서 확인한 편차",
                    _links([_e(row) for row in report["gaps"] + report["provisional_gaps"]]), "기록된 편차가 없습니다.")
    body = (
        f'<p class="lead">{status} · 카탈로그 그룹 {counts["groups"]}개 · 저장된 공개 원문 {counts["originals"]}건</p>'
        '<p>분야별 수는 현재 사용할 수 있는 근거를 집계합니다. 하나의 자료나 그룹이 여러 분야에 포함될 수 있습니다.</p>'
        '<div class="table"><table><caption>분야별 현재 근거와 결과</caption><thead><tr><th scope="col">분야</th>'
        + categories + '<th scope="col">대표 그룹</th></tr></thead>'
        + f'<tbody>{"".join(rows)}</tbody></table></div>'
        + _section("검토 항목의 현재 상태", reviews) + gaps
    )
    return _page("분야별 집계", body, "/summary")


class ReviewHandler(BaseHTTPRequestHandler):
    def _local(self):
        host = f"127.0.0.1:{self.server.server_port}"
        return self.client_address[0] == "127.0.0.1" and self.headers.get_all("Host") == [host]

    def _send(self, status, content="", content_type="text/html; charset=utf-8", location=None):
        data = content.encode() if isinstance(content, str) else content
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; img-src 'self'; style-src 'self'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'self'")
        if location:
            self.send_header("Location", location)
        self.end_headers()
        self.wfile.write(data)

    def _error(self, status, message):
        self._send(status, _page("요청을 처리하지 못했습니다", f"<p>{_e(message)}</p>"))

    def do_GET(self):
        if not self._local():
            self._error(403, "로컬 검토 주소에서만 열 수 있습니다.")
            return
        try:
            route = urlsplit(self.path)
            if route.scheme or route.netloc:
                self._error(400, "올바른 로컬 경로를 입력하세요.")
                return
            params = parse_qs(route.query, max_num_fields=8)
        except ValueError:
            self._error(400, "검색 또는 검토 조건을 확인하세요.")
            return

        def param(key):
            return params.get(key, [""])[0]

        try:
            if route.path == "/style.css":
                self._send(200, _STYLE.read_bytes(), "text/css; charset=utf-8")
                return
            if route.path in ("/pipeline", "/pipeline/graph"):
                from pipeline_web import render_pipeline

                status, page = render_pipeline(self.server.pipeline_root, self.server.pipeline_inputs,
                                               route.path, params)
                self._send(status, page)
                return
            if route.path not in ("/", "/group", "/review", "/summary") and not route.path.startswith("/evidence/"):
                self._error(404, "요청한 경로가 없습니다.")
                return
            data = snapshot(self.server.db)
            if route.path == "/":
                self._send(200, _groups(data, param("q")))
            elif route.path == "/group":
                gid = param("id")
                if gid in data["graph"]["catalog"]["groups"]:
                    self._send(200, render_group(data, gid, hypothesis=param("hypothesis"), term=param("term")))
                else:
                    self._error(404, "요청한 그룹을 찾을 수 없습니다.")
            elif route.path == "/review":
                key = param("item")
                if not key:
                    self._send(200, _review(data, param("state"), param("reason")))
                elif key in data["queue"]:
                    self._send(200, _review_item(data, key, data["queue"][key]))
                else:
                    self._error(404, "요청한 검토 항목을 찾을 수 없습니다.")
            elif route.path == "/summary":
                self._send(200, _summary(data, summarize(data, self.server.targets)))
            else:
                path = _crop_file(data, route.path.removeprefix("/evidence/"))
                if path:
                    self._send(200, path.read_bytes(), "image/jpeg")
                else:
                    self._error(404, "대조가 완료된 카탈로그 부분 이미지가 없습니다.")
        except FileNotFoundError:
            self._error(404, "검토 자료를 열 수 없습니다. DB를 갱신하거나 원문 파일을 확인하세요.")
        except sqlite3.Error:
            self._error(500, "검토 DB를 읽을 수 없습니다.")

    def do_POST(self):
        origin = f"http://127.0.0.1:{self.server.server_port}"
        if not self._local() or self.headers.get_all("Origin") != [origin]:
            self._error(403, "같은 로컬 검토 주소에서 보낸 판정만 저장할 수 있습니다.")
            return
        if self.path != "/decisions":
            self._error(404, "요청한 경로가 없습니다.")
            return
        lengths = self.headers.get_all("Content-Length", [])
        if (len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,6}", lengths[0])
                or not 0 < int(lengths[0]) <= 65536 or self.headers.get("Transfer-Encoding")
                or self.headers.get_content_type() != "application/x-www-form-urlencoded"):
            self._error(400, "판정 저장 양식을 다시 제출하세요.")
            return
        try:
            body = self.rfile.read(int(lengths[0]))
            if len(body) != int(lengths[0]):
                raise ValueError
            form = parse_qs(body.decode(), keep_blank_values=True, strict_parsing=True,
                            errors="strict", max_num_fields=4)
            if set(form) != {"item", "revision", "state", "note"}:
                raise ValueError
            item, revision, state, note = (form[key][0] for key in ("item", "revision", "state", "note"))
            if not item or not revision or state not in _STATES[1:]:
                raise ValueError
        except ValueError:
            self._error(400, "판정과 의견을 확인하세요.")
            return
        try:
            decide(self.server.db, item, revision, state, note)
        except ValueError as exc:
            self._error(409, str(exc))
        except (OSError, sqlite3.Error):
            self._error(500, "검토 DB에 판정을 저장하지 못했습니다.")
        else:
            self._send(303, location=_url("/review", item=item))


def serve(db: Path, inputs: Path, port: int = _PORT) -> None:
    """Serve the review workspace on the IPv4 loopback interface."""
    if not db.is_file():
        raise FileNotFoundError(f"먼저 app.py refresh 명령으로 검토 DB를 만드세요. {db}")
    targets = json.loads((inputs / "targets.json").read_text(encoding="utf-8"))
    with ThreadingHTTPServer(("127.0.0.1", port), ReviewHandler) as server:
        server.db, server.targets = db, targets
        server.pipeline_root = _STYLE.with_name("local") / "pipeline"
        server.pipeline_inputs = inputs / "pipeline"
        print(f"산업 지식 검토 화면 http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
