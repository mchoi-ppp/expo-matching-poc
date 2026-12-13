"""Read-only pages for inspecting the recorded pipeline runs."""

import json
import re
import sqlite3
from functools import cached_property
from hashlib import sha256
from pathlib import Path

from catalog import read_catalog
from store import snapshot
from web import _crop_name, _details, _e, _link, _links, _page, _public_url, _section, _url

STAGES = (
    ("카탈로그", "01-catalog.json"),
    ("업체 데이터 분석", "02-analysis.json"),
    ("조사 질문", "03-questions.json"),
    ("공개 근거", "04-evidence.json"),
    ("산업 구조", "05-industry.json"),
    ("업체 매핑", "06-mapping.json"),
    ("보강 결과", "07-reinforcement.json"),
)
FILES = {name: i for i, (_, name) in enumerate(STAGES, 1)}
RUN_NAMES = {"food": "펫푸드", "supplies": "용품 확장"}
REGISTRATIONS = {"scope.json", "sources.json", "industry.json", "mappings.json", "reinforcements.json"}
STATUSES = {"complete": "검증 통과", "waiting": "입력 대기", "blocked": "선행 단계 대기",
            "invalid": "검증 실패", "pending": "미실행", "empty": "결과 없음"}
CHECKS = {
    "groups": "그룹", "documents": "페이지", "issues": "검증 이슈", "clues": "인용 단서", "gaps": "정보 공백",
    "baseline": "기존 가설", "questions": "조사 질문", "originals": "공개 원문", "claims": "채택 주장",
    "links": "질문과 출처 연결", "holds": "보류", "areas": "영역", "concepts": "개념", "edges": "관계",
    "cases": "공개 사례", "mapped": "매핑", "candidates": "보강 후보", "requests": "명시 요청",
    "hypotheses": "조건부 가설", "applied": "반영한 보강",
}
LEGACY = Path(__file__).resolve().parent.parent / "poc-catalog-analysis/review/full/assets/data.js"


def _safe_file(directory, name):
    if directory.is_symlink():
        raise ValueError("연결 디렉터리에서 실행 자료를 읽을 수 없습니다.")
    file = directory / name
    if file.is_symlink():
        raise ValueError("연결 파일에서 실행 자료를 읽을 수 없습니다.")
    return file


def _read(directory, name, expected=None):
    raw = _safe_file(directory, name).read_bytes()
    if expected and sha256(raw).hexdigest() != expected:
        raise ValueError(f"{name}의 SHA-256이 실행 기록과 다릅니다.")
    return json.loads(raw)


def _object(value):
    if not isinstance(value, dict):
        raise ValueError("저장된 산출물 형식을 확인하세요.")
    return value


def _run_names(root):
    names = list(RUN_NAMES)
    if root.is_dir():
        names += sorted(p.name for p in root.iterdir() if p.name not in RUN_NAMES
                        and not p.is_symlink() and p.is_dir()
                        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", p.name)
                        and (p / "status.json").is_file())
    return names


class Run:
    def __init__(self, root, inputs, name):
        self.root, self.inputs, self.name = root, inputs, name
        self.directory = root / name
        self.cache = {}
        try:
            data = _object(_read(self.directory, "status.json"))
        except FileNotFoundError:
            data = {"stages": []}
        stages = data.get("stages")
        if not isinstance(stages, list):
            raise ValueError("실행 상태의 단계 목록을 확인하세요.")
        self.stages = {}
        for row in stages:
            _object(row)
            stage = row.get("stage")
            if type(stage) is not int or not 1 <= stage <= 7 or stage in self.stages:
                raise ValueError("실행 상태에 잘못되거나 중복된 단계가 있습니다.")
            self.stages[stage] = row

    def artifact(self, stage):
        if stage not in self.cache:
            row = self.stages.get(stage, {})
            name = STAGES[stage - 1][1]
            if row.get("status") != "complete":
                self.cache[stage] = None
            else:
                if row.get("output") != name:
                    raise ValueError(f"{stage}단계에서 기록한 산출물 이름이 다릅니다.")
                try:
                    self.cache[stage] = _object(_read(self.directory, name, row.get("output_sha256")))
                except FileNotFoundError:
                    self.cache[stage] = None
        return self.cache[stage]


    def other(self, stage):
        """Read another stage for optional cross-links."""
        try:
            return self.artifact(stage) or {}
        except (OSError, ValueError):
            return {}

    def stage_state(self, stage):
        state = self.stages.get(stage, {}).get("status", "pending")
        if state == "complete":
            try:
                return state if self.artifact(stage) else "empty"
            except (OSError, ValueError):
                return "invalid"
        return state if state in STATUSES else "invalid"

    def url(self, stage=None, *, graph=False, fragment="", **params):
        args = {"run": self.name}
        if stage:
            args["stage"] = stage
        return _url("/pipeline/graph" if graph else "/pipeline", **args, **params) + (
            "#" + fragment if fragment else "")

    def record(self, stage, key, label):
        return _link(self.url(stage, record=key, fragment=_anchor(key)), label)

    @cached_property
    def claims(self):
        return _object(self.other(4).get("claims", {}))

    @cached_property
    def group_names(self):
        return {row["group_id"]: row.get("name") or row["group_id"]
                for row in self.other(2).get("groups", [])}

    def group(self, group_id):
        return self.group_names.get(group_id, group_id)

    @cached_property
    def catalog(self):
        # Finished runs include a read-only catalog snapshot. Partial runs can
        # reference the original catalog only when its recorded hash matches.
        try:
            db = _safe_file(self.directory, "knowledge.sqlite3")
            if db.is_file() and self.stage_state(7) == "complete":
                return snapshot(db)["graph"]["catalog"]
        except (OSError, ValueError, KeyError, sqlite3.Error):
            pass
        return self.ancestor_catalog

    @cached_property
    def ancestor_catalog(self):
        try:
            if self.other(1).get("sha256") == sha256(LEGACY.read_bytes()).hexdigest():
                return read_catalog(LEGACY)
        except (OSError, ValueError):
            pass
        return {"groups": {}, "facts": {}}

    @cached_property
    def structure(self):
        return self.other(7).get("industry") or self.other(5)

    def concept_link(self, key):
        for section in ("areas", "concepts", "edges", "cases"):
            for row in self.structure.get(section, []):
                if row["id"] == key:
                    initial = self.other(5).get(section, [])
                    stage = 5 if any(item["id"] == key for item in initial) else 7
                    return self.record(stage, f"concept:{key}" if stage == 5 else f"final:{key}",
                                       row.get("name", key))
        return _e(key)

    def claim_links(self, ids):
        return [self.record(4, f"claim:{key}", self.claims.get(key, {}).get("title", key))
                for key in ids]

    def source_card(self, key):
        row = self.claims.get(key)
        if not row:
            return f"<p>채택된 공개 주장 없음 · {_e(key)}</p>"
        url = _public_url(row.get("url"))
        return (
            f'<article><h3>공개 자료 · {_e(row.get("title", key))}</h3>'
            + _details(row, (("claim", "저장 주장"), ("publisher", "발행처"), ("location", "원문 위치"),
                             ("scope", "적용 범위"), ("published_at", "발행일"), ("checked_at", "확인일"),
                             ("event_date", "사례 시점")))
            + (f"<p>{_link(url, '공개 원문 열기')}</p>" if url else "<p>열 수 있는 공개 링크 없음</p>")
            + "</article>"
        )

    def fact_card(self, row):
        gid, fid, ref = row.get("group_id"), row.get("fact_id"), row.get("ref")
        if not gid or not fid:
            return ""
        fact = self.catalog["facts"].get((gid, fid), {})
        citations = [
            item for item in fact.get("evidence", []) if item.get("usable") and (not ref or ref == item["ref"])
            and (not row.get("image_id") or row["image_id"] == item["image_id"])
            and (not row.get("page_id") or row["page_id"] == item["page_id"])
        ]
        content = _details(row, (("ref", "원문 위치"), ("image_id", "이미지"), ("page_id", "페이지")))
        for item in citations:
            crop = _crop_name(item)
            content += f'<blockquote>{_e(item["quote"])}</blockquote>'
            if crop:
                url = "/evidence/" + crop
                content += f'<a href="{url}"><img src="{url}" loading="lazy" alt="카탈로그 인용 이미지"></a>'
        if not citations:
            content += "<p>원문 인용 결과 없음. 저장된 참조 범위만 표시합니다.</p>"
        return f'<article><h3>카탈로그 · {_e(self.group(gid))} · {_e(fid)}</h3>{content}</article>'

    @cached_property
    def previous(self):
        wanted = next((x.get("sha256") for x in self.stages.get(1, {}).get("inputs", [])
                       if x.get("name") == "previous/status.json"), None)
        if wanted:
            for candidate in _run_names(self.root):
                if candidate == self.name:
                    continue
                try:
                    _read(self.root / candidate, "status.json", wanted)
                    return candidate
                except (OSError, ValueError):
                    continue
        return None


def _anchor(key):
    return "record-" + sha256(key.encode()).hexdigest()[:16]


def _clue_key(row):
    return "clue:" + "/".join(str(row.get(key, "")) for key in ("group_id", "fact_id", "ref"))


def _row(key, label, content):
    return key, label, content


def _records(title, rows, selected, empty="결과 없음"):
    if not rows:
        return _section(title, f'<p class="pw-empty">{_e(empty)}</p>')
    content = "".join(
        f'<details id="{_anchor(key)}"{" open" if key == selected else ""}>'
        f'<summary>{_e(title)}</summary><div class="pw-detail">{body}</div></details>'
        for key, title, body in rows
    )
    return _section(title, f'<div class="pw-details">{content}</div>')


def _input_links(run, row):
    links = []
    for entry in row.get("inputs", []):
        name, digest = entry["name"], entry.get("sha256", "")
        label = _e(name)
        if name in FILES:
            label = _link(run.url(FILES[name]), name)
        elif name.startswith("previous/") and run.previous and name[9:] in FILES:
            label = _link(_url("/pipeline", run=run.previous, stage=FILES[name[9:]]), name)
        elif name == "previous/status.json" and run.previous:
            label = _link(_url("/pipeline", run=run.previous), name)
        elif name in REGISTRATIONS:
            label = _link(run.url(row["stage"], input=name, fragment="stage-inputs"), name)
        links.append(f'<li>{label} <code title="{_e(digest)}">{_e(digest[:12])}</code></li>')
    return "<ul>" + "".join(links) + "</ul>" if links else "<p>기록된 입력 없음</p>"


def _registration(run, row, name):
    entry = next((x for x in row.get("inputs", []) if x.get("name") == name), None)
    if name not in REGISTRATIONS or not entry:
        raise ValueError("이 단계에 기록된 등록 입력을 선택하세요.")
    try:
        data = _read(run.inputs / run.name, name, entry["sha256"])
    except FileNotFoundError:
        return "<p>결과 없음. 이 실행의 입력 파일을 현재 등록 경로에서 찾지 못했습니다.</p>"
    except (OSError, ValueError) as error:
        return f'<p class="pw-issue">검증 실패 · {_e(error)}</p>'
    return f'<h3>{_e(name)}</h3><pre>{_e(json.dumps(data, ensure_ascii=False, indent=2))}</pre>'


def _mapping_rows(run, data, key, prefix="mapping"):
    rows = []
    for i, row in enumerate(data.get(key, [])):
        gid, role = row.get("group_id"), row.get("role_id")
        label = f'{run.group(gid) or row.get("id") or "항목"} · {role or row.get("reason", key)}'
        links = [run.concept_link(role)] if role else []
        links += run.claim_links(row.get("source_ids", []))
        if row.get("fact_id") and row.get("ref"):
            links.append(run.record(2, _clue_key(row), "분석 단계의 인용 단서"))
        rows.append(_row(f'{prefix}:{row.get("id") or gid or i}', label,
                         _details(row, (("field", "분야"), ("reason", "판단 이유"), ("gap", "추가 확인"),
                                        ("partner", "협력 업체 유형"), ("condition", "가설 조건"),
                                        ("uncertainty", "불확실성"), ("question", "확인 질문"),
                                        ("period", "시점"), ("state", "검토 상태")))
                         + _links(links) + run.fact_card(row)))
    return rows


def _catalog_rows(run, output, selected):
    docs = [_row(f"page:{r['image_id']}/{r['page_id']}", f'{r.get("filename") or r["image_id"]} · {r["page_id"]}',
                 _details(r, (("image_id", "이미지"), ("page_id", "페이지"))))
            for r in output.get("documents", [])]
    groups = []
    for gid in output.get("groups", []):
        g = run.ancestor_catalog["groups"].get(gid, {})
        body = _details(g, (("name", "저장 명칭"), ("id", "그룹 ID"), ("status", "그룹 상태")))
        if gid in run.group_names:
            body += _links([run.record(2, "group:" + gid, "표본 분석 열기")])
        groups.append(_row("catalog:" + gid, g.get("name") or gid, body or f"<p>{_e(gid)}</p>"))
    return (_records("카탈로그 그룹", groups, selected)
            + _records("페이지", docs, selected)
            + _issue_rows("카탈로그 검증 이슈", output.get("issues", []), selected))


def _issue_rows(title, rows, selected):
    return _records(title, [
        _row(f"{title}:{i}", r.get("reason") or r.get("id") or "확인 필요",
             _details(r, (("id", "항목"), ("group_id", "그룹"), ("fact_id", "추출 항목"), ("ref", "인용 위치"),
                          ("status", "상태"), ("reason", "사유"))))
        for i, r in enumerate(rows)
    ], selected)


def _analysis_rows(run, output, selected):
    questions = (run.other(3)).get("questions", [])
    clues = []
    for clue in output.get("clues", []):
        key = _clue_key(clue)
        fact = run.catalog["facts"].get((clue["group_id"], clue["fact_id"]), {})
        forwarded = [run.record(3, f"question:{q['id']}", q["question"])
                     for q in questions if any(_clue_key(ref) == key for ref in q.get("clue_refs", []))]
        title = f"{run.group(clue['group_id'])} · {fact.get('value') or clue.get('field') or clue['fact_id']}"
        clues.append(_row(key, title, run.fact_card(clue)
                          + ("<h3>이 단서를 사용한 조사 질문</h3>" + _links(forwarded) if forwarded else "")))
    groups = [
        _row("group:" + row["group_id"], f'{run.group(row["group_id"])} · {row.get("field") or "분야 미확정"}',
             _details(row, (("group_id", "그룹 ID"), ("field", "선정 분야")))
             + _links([run.record(2, key, label) for key, label, _ in clues
                       if key.startswith("clue:" + row["group_id"] + "/")]))
        for row in output.get("groups", [])
    ]
    baseline = [
        _row(f"baseline:{i}", r.get("plan") or "기존 가설",
             _details(r, (("partner", "협력 유형"), ("reason", "이유"), ("uncertainty", "불확실성"))))
        for i, r in enumerate(output.get("baseline", []))
    ]
    return (_records("분석 표본", groups, selected) + _records("카탈로그 인용 단서", clues, selected)
            + _issue_rows("정보 공백", output.get("gaps", []), selected)
            + _records("기존 비교 가설", baseline, selected))


def _question_rows(run, output, selected):
    evidence = run.other(4)
    rows = []
    for q in output.get("questions", []):
        links = [run.record(2, _clue_key(ref), f'{run.group(ref["group_id"])} · {ref["fact_id"]}')
                 for ref in q.get("clue_refs", [])]
        claims = [key for key, ids in evidence.get("links", {}).items() if q["id"] in ids]
        rows.append(_row(f'question:{q["id"]}', q["question"],
                         _details(q, (("id", "질문 ID"), ("field", "분야"), ("evidence_type", "필요한 근거"),
                                      ("priority", "우선순위")))
                         + ("<h3>카탈로그 단서</h3>" + _links(links) if links
                            else "<p>연결된 카탈로그 단서 없음 · 업계 공통 질문 또는 별도 공백</p>")
                         + _links(run.claim_links(claims))
                         + "".join(_details(gap, (("reason", "정보 공백"), ("group_id", "관련 그룹")))
                                   for gap in q.get("gaps", []))))
    return _records("질문별 조사 범위", rows, selected)


def _evidence_rows(run, output, selected):
    questions = {r["id"]: r["question"] for r in run.other(3).get("questions", [])}
    rows = []
    for key, claim in run.claims.items():
        used = [run.record(3, f"question:{qid}", questions.get(qid, qid))
                for qid in output.get("links", {}).get(key, [])]
        used += [run.concept_link(r["id"]) for k in ("areas", "concepts", "edges", "cases")
                 for r in run.structure.get(k, []) if key in r.get("source_ids", [])]
        rows.append(_row(f"claim:{key}", claim.get("title", key), run.source_card(key) + _links(used)))
    return (_records("채택 공개 주장", rows, selected)
            + _issue_rows("공개 근거 보류", output.get("holds", []), selected))


def _structure_rows(run, data, selected, prefix="concept", *, subset=None):
    sections = []
    for key, title in (("areas", "비즈니스 영역"), ("concepts", "공통 및 분야별 개념"),
                       ("edges", "산업 관계"), ("cases", "공개 관계 사례")):
        rows = []
        for r in data.get(key, []):
            if subset is not None and r["id"] not in subset:
                continue
            mappings = [m for m in run.other(6).get("mapped", []) if m.get("role_id") == r["id"]]
            body = _details(r, (("id", "식별자"), ("kind", "개념 유형"), ("predicate", "관계 유형"),
                                ("definition", "정의"), ("context", "사용 맥락"), ("field", "분야"),
                                ("subject", "시작"), ("object", "대상"), ("case_id", "공개 사례 ID")))
            body += _links(run.claim_links(r.get("source_ids", [])) + [
                run.record(6, f'mapping:{m["id"]}', f'{run.group(m["group_id"])} 매핑') for m in mappings
            ])
            rows.append(_row(f'{prefix}:{r["id"]}', r.get("name") or r.get("case_id") or r["id"], body))
        if rows or subset is None:
            sections.append(_records(title, rows, selected))
    return "".join(sections)


def _mapping_stage(run, data, selected):
    return "".join(_records(title, _mapping_rows(run, data, key, key if key != "mapped" else "mapping"), selected)
                   for key, title in (("mapped", "공통 역할 매핑"), ("holds", "매핑 보류"),
                                      ("candidates", "산업 지식 보강 후보"), ("requests", "명시 요청"),
                                      ("hypotheses", "AI 협업 가설")))


def _reinforcement_rows(run, output, selected):
    added = set()
    applied = []
    for r in output.get("applied", []):
        cid = r["candidate_id"]
        added.update(r.get("item_ids", []))
        links = [run.record(6, f"candidates:{cid}", "보강 전 매핑 후보")]
        links += [run.concept_link(i) for i in r.get("item_ids", [])]
        applied.append(_row(f"applied:{cid}", cid, _details(r, (("reason", "반영 이유"),)) + _links(links)))
    compare = output.get("mapping_comparison", {})
    metrics = _metrics({"유지된 매핑": len(compare.get("unchanged_mappings", [])),
                        "달라진 매핑": len(compare.get("affected_mappings", []))})
    expansion = ""
    if run.previous:
        try:
            delta = _object(_read(run.directory, "compare.json"))
            expansion = _section("이전 실행과 비교",
                                 _metrics({"재사용한 구조 항목": len(delta.get("reused", [])),
                                           "추가한 구조 항목": len(delta.get("added", [])),
                                           "이전 매핑 유지": len(delta.get("unchanged_mappings", []))})
                                 + _links([run.concept_link(i) for i in delta.get("reused", []) + delta.get("added", [])]))
        except (OSError, ValueError):
            expansion = _section("이전 실행과 비교", "<p>비교 결과 없음 · compare.json을 읽을 수 없습니다.</p>")
    return (_section("보강 전후", metrics + _links([_link(run.url(6), "보강 전 매핑 확인"),
                                                  _link(run.url(graph=True), "최종 관계 그래프")]))
            + expansion
            + _records("반영한 보강", applied, selected, "결과 없음 · 이 실행에서 반영한 보강이 없습니다.")
            + _structure_rows(run, output.get("industry", {}), selected, "final", subset=added)
            + _issue_rows("보강 보류", output.get("holds", []), selected)
            + _records("보강 후 매핑", _mapping_rows(run, output.get("remapping", {}), "mapped", "final-mapping"),
                       selected)
            + _records("보강 후 남은 보류", _mapping_rows(run, output.get("remapping", {}), "holds", "final-hold"),
                       selected)
            + _records("보강 후 AI 협업 가설", _mapping_rows(run, output.get("remapping", {}), "hypotheses",
                                                          "final-hypothesis"), selected))


def _metrics(checks):
    return '<dl class="pw-metrics">' + "".join(
        f"<div><dt>{_e(CHECKS.get(key, key))}</dt><dd>{_e(value)}</dd></div>"
        for key, value in checks.items() if isinstance(value, int)
    ) + "</dl>" if checks else ""


def _frame(run, page, body, stage=None):
    options = "".join(
        f'<option value="{_e(name)}"{" selected" if run.name == name else ""}>'
        f'{_e(RUN_NAMES.get(name, name))}</option>' for name in _run_names(run.root)
    )
    panel = (
        '<div class="pw-toolbar"><form method="get" class="filter">'
        '<label for="pw-run">실행 결과</label><select name="run" id="pw-run">' + options + "</select>"
        + (f'<input type="hidden" name="stage" value="{stage}">' if stage else "")
        + '<button>보기</button></form><nav aria-label="파이프라인 화면">'
        + _link(run.url(1), "단계별 검증") + _link(run.url(graph=True), "관계 그래프") + "</nav></div>"
    )
    return _page(page, '<div class="pw">' + panel + body + "</div>", "/pipeline")


def _stage_page(run, stage, params):
    label, filename = STAGES[stage - 1]
    row = run.stages.get(stage, {})
    state = run.stage_state(stage)
    buttons = []
    for idx, (name, _) in enumerate(STAGES, 1):
        state_key = run.stage_state(idx)
        current = ' aria-current="step"' if idx == stage else ""
        buttons.append(
            f'<a href="{_e(run.url(idx))}"{current}>'
            f'<strong>{idx}. {_e(name)}</strong><small class="pw-{state_key}">{STATUSES[state_key]}</small></a>'
        )
    issues = [str(issue) for issue in row.get("issues", [])]
    output = None
    if state != "invalid":
        output = run.artifact(stage)
    elif row.get("status") == "complete":
        try:
            run.artifact(stage)
        except (OSError, ValueError) as error:
            issues.append(str(error))
    desired_input = params.get("input", [""])[0]
    details = _registration(run, row, desired_input) if desired_input else ""
    body = (
        '<p class="lead">실행에 사용한 입력과 7단계 산출물의 연결을 확인합니다.</p>'
        '<nav class="pw-steps" aria-label="처리 단계">' + "".join(buttons) + "</nav>"
        f'<section id="stage-result"><h2>{label}</h2><p class="pw-status pw-{state}">{STATUSES[state]}</p>'
        + (f'<p>산출물 <code>{filename}</code></p>' if output else "")
        + _metrics(row.get("checks", {}) if state == "complete" else {})
        + ("<ul>" + "".join(f"<li>{_e(i)}</li>" for i in issues) + "</ul>" if issues else "")
        + (f'<p>저장된 <code>{filename}</code>을 찾지 못했거나 내용이 비어 있습니다.</p>' if state == "empty" else "")
        + '</section><section id="stage-inputs"><h2>사용한 입력</h2>' + _input_links(run, row) + details + "</section>"
    )
    consumers = [i for i, step in run.stages.items() if i > stage and
                 any(x.get("name") == filename for x in step.get("inputs", []))]
    if consumers:
        body += _section("이 산출물을 사용한 단계",
                         _links([_link(run.url(i), f"{i}. {STAGES[i-1][0]}") for i in consumers]))
    if output:
        selected = params.get("record", [""])[0]
        renderers = {
            1: _catalog_rows, 2: _analysis_rows, 3: _question_rows, 4: _evidence_rows,
            5: _structure_rows, 6: _mapping_stage, 7: _reinforcement_rows,
        }
        body += renderers[stage](run, output, selected)
    return _frame(run, "파이프라인 검증", body)


def render_pipeline(root, inputs, route, params):
    name = params.get("run", ["supplies"])[0]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", name) or name not in _run_names(root):
        return 404, _page("실행 결과 없음", "<p>선택한 실행을 찾지 못했습니다.</p>", "/pipeline")
    selection = params.get("stage", ["1"])[0]
    if selection not in tuple(str(i) for i in range(1, 8)):
        return 400, _page("단계를 확인하세요", "<p>1에서 7 사이의 단계를 선택하세요.</p>", "/pipeline")
    try:
        run = Run(root, inputs, name)
        if route == "/pipeline/graph":
            from pipeline_diagram import graph_page

            return 200, _frame(run, "산업 관계 그래프", graph_page(run, params))
        return 200, _stage_page(run, int(selection), params)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return 400, _page("검증 실패", f"<p>{_e(error)}</p>", "/pipeline")
