# 산업 지식 연결 PoC 구현 계획

> **For agentic workers** 실행을 요청받은 뒤 `superpowers:subagent-driven-development` 또는 `superpowers:executing-plans`를 사용한다. 작업별로 `- [ ]`를 갱신한다.

**목표**　기존 88개 그룹에서 카탈로그와 공개 지식을 함께 볼 때 추가로 설명할 수 있는 협업 조건과 보류 사유를 검토할 수 있게 한다.

**구조**　담당자가 요청할 때 AI가 공개 자료와 카탈로그 해석을 정리한다. 로컬 도구는 원문 위치와 연결 조건을 검사하고 SQLite에 근거·관계·판정을 저장한다. 담당자는 브라우저에서 근거를 따라가고 판정을 바꿀 수 있다.

**기술 제안**　Python 표준 라이브러리의 `json`, `sqlite3`, `http.server`, `unittest`와 HTML·CSS·SVG를 사용한다. 별도 유료 API를 연결하지 않고 조사 세션에서 만든 JSON을 가져온다.

**설계**　[2026-12-13 승인된 설계와 완료 기준](../specs/2026-12-13-pet-industry-knowledge-design.md) · [개발 요구사항](../../REQUIREMENTS.md)

**상태**　작업별 구현·독립 검토와 전체 통합 검토를 완료했다. 실제 공개 자료를 반영한 자동 감사와 전체 테스트 53개가 통과했다.

## 공통 제약

- 기존 `poc-catalog-analysis/`는 읽기 전용이다. 모든 새 코드·입력·결과는 `poc-industry-knowledge/`에 둔다.
- 산업 공통 규칙과 산업별 용어·회차별 참가 표기를 분리한다. 펫 산업은 첫 사례다.
- 원문·공개 자료·AI 해석의 출처, AI 생성 여부, 사람의 검토 상태를 각각 보존한다.
- 검색에 보내는 정보는 공개 업체명과 필요한 용어로 한정한다. 원본·개인 연락처는 외부 검색에 보내지 않는다. 기존 API 예산은 승계하지 않는다.
- 업체 유형과 협업 조건까지만 제시한다. 실명 추천, 순위, 미팅 주선, 사업 성과나 타 산업 확장성 검증은 제외한다.
- 수치와 기술 선택은 첫 PoC에 한정한다. 제품화 시 품질 기준과 함께 다시 논의한다.

## 실행 중 정한 사항

- 조사 세션에서 정리한 주장·인용 위치·적용 판단을 JSON으로 가져왔다. 로컬 도구가 자료 적용과 연결 상태를 검사한다. 주장의 의미나 출처 적합성이 잘못 입력되면 원문을 대조하고 해당 근거를 정정해야 한다.
- 요청 분류에는 대상과 내용을 뒷받침하는 원문 조각과 별도의 의도 판단을 요구했다. 공개 근거를 가설에 쓸 때는 관계별 적용 범위를 기록했다.
- 현재 작업 폴더에는 Git 저장소가 없다. 새 PoC 폴더에서 구현하고, 파일 변경분으로 작업별 독립 검토를 진행했다. 기존 카탈로그는 실행 전후의 파일 해시를 대조했다.

## 검토에서 놓치기 쉬운 사례

1. 그룹이 달라도 추출 항목 번호가 같을 수 있다. 같은 위치의 인용문 두 개도 모두 보존한다. 작업 1에서 확인한다.
2. 번역본과 재게시본을 합산하면 원문 수와 근거 수가 부풀려진다. 작업 2에서 확인한다.
3. 같은 이름의 브랜드와 법인, 여러 뜻을 가진 표현은 맥락이 없으면 연결을 보류한다. 작업 3에서 확인한다.
4. 한 출처가 반려돼도 독립적인 설명은 유지하고, 바뀐 근거에 옛 승인을 적용하지 않는다. 작업 4·5에서 확인한다.
5. 한 그룹이 여러 분야에 걸쳐도 대표 사례 수가 늘지 않아야 한다. 작업 6에서 확인한다.

---

## 파일과 실행 기준

이하 파일과 명령은 프로젝트 루트에서 `cd poc-industry-knowledge`를 실행한 위치를 기준으로 한다.

| 파일 | 책임 |
| --- | --- |
| `catalog.py` | 기존 검토 자료를 실행 없이 읽고 원문 위치를 대조 |
| `sources.py`, `research.md` | AI 조사 지침, 원문·주장별 근거 검증 |
| `graph.py` | 용어, 주체, 관계 정의와 실제 연결 |
| `reasoning.py` | 요청·협업 가설·보류와 근거 경로 판정 |
| `store.py`, `schema.sql` | 로컬 저장, 판정 이력, 갱신 |
| `audit.py`, `app.py` | 완료 기준 집계와 명령 실행 |
| `web.py`, `style.css` | 한 명이 사용하는 검토 화면과 근거 그림 |
| `inputs/pet/`, `local/` | 실제 조사 입력과 로컬 산출물. 테스트는 임시 디렉터리만 사용 |
| `tests/test_*.py` | 작업별 자동 검사. 가상 자료와 실제 자료를 구분 |

각 작업에서 먼저 실패를 확인하고 최소 구현 후 같은 검사를 다시 실행한다. 이 작업 폴더에는 Git 저장소가 없다. 각 작업을 마치면 이 문서에 검사 결과를 남긴다. 추후 Git 저장소에서 실행한다면 해당 작업의 소스와 테스트만 지정해 커밋한다.

### 작업 1. 기존 그룹과 인용 근거 읽기

**생성**　`catalog.py`, `tests/test_catalog.py`

**입출력**　`read_catalog(path: Path) -> dict`가 `../poc-catalog-analysis/review/full/assets/data.js`를 읽는다. 결과 키는 `groups`, `facts`, `baseline`이다. 각 항목은 그룹 ID와 항목 ID의 쌍으로 찾는다.

- [x] 실제 저장 결과로 다음 검사를 작성한다.

```python
def test_snapshot(self):
    c = read_catalog(Path("../poc-catalog-analysis/review/full/assets/data.js"))
    self.assertEqual((len(c["groups"]), len(c["facts"]), len(c["baseline"])), (88, 703, 69))
    self.assertEqual(sum(g["participant_label"] for g in c["groups"].values()), 25)
    self.assertEqual(len(c["facts"]["co-48c5e1d53055", "f5"]["evidence"]), 2)
    self.assertEqual(Counter(h["coverage"] for h in c["baseline"]),
                     {"complete": 45, "partial": 20, "missing": 4})
```

- [x] `python3 -B -m unittest discover -s tests -p test_catalog.py -v`에서 `catalog` 모듈 부재로 실패함을 확인한다.
- [x] `catalog.py`에서 두 대입문 `window.REVIEW_IMAGES`, `window.REVIEW_GROUPS`의 JSON만 읽는다. 그룹 중복과 예상 밖의 실행문은 거절한다. `memberships`의 문서 역할과 참가 표기를 구분한다.
- [x] `result.companies[].facts`의 인용마다 이미지·페이지·ref·문구를 해당 그룹의 문서와 `modes.standard.pages[].structure`에 대조한다. 누락·불일치는 표시한다. 기존 가설의 `facts`와 `unlinked`로 연결 상태를 계산한다.
- [x] 같은 명령에서 `OK`를 확인하고 변경 기록을 남긴다.

> 검증 기록　모듈 부재로 실패 확인 후 4개 검사 통과. 88개 그룹과 인용 1,238개를 저장된 파싱 요소와 대조했다. 독립 검토 승인.

### 작업 2. 조사 요청과 공개 자료의 채택 범위

**생성**　`research.md`, `sources.py`, `tests/test_sources.py`

**입출력**　`index_sources(rows: list[dict]) -> dict`는 `sources.json`의 주장 목록을 받아 `originals`와 주장 ID별 `claims`를 돌려준다. `original_id`는 원문, `id`는 해당 출처의 주장, `allowed`는 근거 사용 가능 여부다. `research.md`는 작업 3·4의 해석 입력까지 이어지는 조사 지침이다.

- [x] `test_sources.py`에서 기준 자료 한 건을 복제해 아래 검사를 작성한다. `self.row`는 발행처·제목·주소·발행일 또는 확인일·적용 지역과 대상·인용 위치·사용 가능 여부·주장이 있는 가상 입력이다.

```python
def test_original_and_limits(self):
    rows = [dict(self.row, id=str(i), original_id=str(i)) for i in range(50)]
    copies = rows + [dict(rows[0], id="translation", allowed=False)]
    result = index_sources(copies)
    self.assertEqual(len(result["originals"]), 50)
    self.assertTrue(result["claims"]["0"]["usable"])
    self.assertFalse(result["claims"]["translation"]["usable"])
    with self.assertRaises(ValueError):
        index_sources(copies + [dict(self.row, id="extra", original_id="51")])
```

- [x] `python3 -B -m unittest discover -s tests -p test_sources.py -v`에서 `sources` 부재를 확인한다.
- [x] `research.md`에 공통 자료 → 분야별 공백 → 주체·관계가 불분명한 업체 순으로 질문을 좁히는 조사 절차를 쓴다. 공식 회차 목록, 조사 범위가 드러나는 연구, 당사자 발표, 분야별 정의를 용도별로 구분한다. 충분한 근거가 모이면 멈춘다.
- [x] `sources.py`에서 번역·재게시·요약을 원문 ID로 묶는다. 같은 원문을 독립 근거로 중복 계산하지 않는다. 보완 자료 포함 50건을 넘으면 저장 전에 거절한다. 사용 조건이 불분명하면 링크와 위치만 남기고 추론에서 제외한다. 시점이 불명확하면 현재 상태를 주장할 수 없다.
- [x] 같은 명령에서 `OK`를 확인하고 변경 기록을 남긴다.

> 검증 기록　6개 공개 자료 검사와 전체 10개 검사 통과. 적용 시점이 없는 현재 상태 주장을 제외하도록 수정하고 독립 재검토를 마쳤다.

### 작업 3. 용어와 업체를 산업 개념에 연결

**생성**　`graph.py`, `tests/test_graph.py`　**수정**　`research.md`

**입출력**　`assemble(catalog: dict, sources: dict, knowledge: dict) -> dict`는 작업 1·2 결과와 `knowledge.json`을 결합한다. 결과에 원자료와 `concepts`, `entities`, `edges`, `proposals`, `issues`를 둔다. `resolve(graph: dict, term: str, context: str) -> str | None`은 뜻이 하나로 좁혀질 때만 개념 ID를 반환한다.

- [x] 가상 입력에 한영 동의어, OEM·ODM, 서로 다른 두 뜻의 동음어와 같은 이름의 브랜드·법인을 넣는다. 작업 1·2의 가상 결과와 이 입력을 `assemble`에 넣어 `self.graph`를 만든다.

```python
def test_context(self):
    g = self.graph
    self.assertEqual(resolve(g, "위탁생산", "주문자 설계"), "oem")
    self.assertEqual(resolve(g, "OEM", "주문자 설계"), "oem")
    self.assertEqual(resolve(g, "ODM", "제조사 설계"), "odm")
    self.assertIsNone(resolve(g, "동음어", ""))
    self.assertEqual(set(g["entities"]), {"brand-1", "company-1"})
```

- [x] `python3 -B -m unittest discover -s tests -p test_graph.py -v`에서 `graph` 부재를 확인한다.
- [x] `research.md`에 AI가 그룹별로 주체·분야·역할·근거를 연결하거나 미확정 사유를 남기도록 명시한다. 용어는 원래 표현·약어와 원명·한영 표기·업계 표현·뜻·맥락·출처를 기록한다. 유의어는 같은 뜻과 범위가 확인될 때만 합친다.
- [x] `graph.py`에서 ID와 표시명을 분리한다. 공통 관계별 시작·끝 유형을 검사한다. 업체→브랜드 운영, 업체→제품 제조·수입·판매, 역할→일반적 니즈와 실제 거래를 구분한다. 관련어와 상하위어는 별도 관계로 둔다.
- [x] 산업별 개념과 회차별 참가·문서 관계를 입력에서 읽는다. 한 주체의 여러 역할에 제품·시점·근거를 붙인다. 같은 이름만으로 합치지 않는다. 주체 불명·충돌·누락은 영향받는 연결에만 표시한다.
- [x] 같은 명령에서 `OK`를 확인하고 변경 기록을 남긴다.

> 검증 기록　분야·역할·제품 일치와 잘못된 용어 입력을 검증했다. 그래프 검사 8개와 전체 18개 통과. 독립 검토와 재검토 승인.

### 작업 4. 협업 설명과 추론 보류 구분

**생성**　`reasoning.py`, `tests/test_reasoning.py`　**수정**　`research.md`

**입출력**　`evaluate(graph: dict, decisions: dict) -> dict`는 작업 3의 그래프와 유효한 판정을 받아 그룹 ID별 `requests`, `baseline`, `hypotheses`, `holds`를 돌려준다. 판정 키는 검토 항목 ID이고 값은 `미검토·승인·보류·반려` 중 하나다.

- [x] 작업 1에서 확인한 실제 그룹과 가상 공개 조건을 연결한다. LEFU에 근거가 독립적인 가설 두 개를 두고 하나의 공개 근거만 보류한다. 별도 입력에서는 공개 근거가 없거나 과거 가설만 있는 경우를 확인한다.

```python
def test_scope_and_dependency(self):
    before = evaluate(self.graph, {})
    for gid in ("co-3e87da816d13", "co-f698b953921b"):
        self.assertFalse(before[gid]["requests"])
    gid = "co-48c5e1d53055"
    self.assertEqual(len(before[gid]["hypotheses"]), 2)
    after = evaluate(self.graph, {"source-a": "보류"})
    self.assertEqual([h["id"] for h in after[gid]["hypotheses"]], ["independent"])
    self.assertTrue(after[gid]["holds"])
    for g in (self.no_public_support, self.only_baseline):
        self.assertFalse(evaluate(g, {})[gid]["hypotheses"])
```

- [x] `python3 -B -m unittest discover -s tests -p test_reasoning.py -v`에서 `reasoning` 부재를 확인한다.
- [x] `research.md`에 AI가 `knowledge.json`의 `proposals`에 내놓을 내용을 정의한다. 각 제안에는 ID, 그룹·주체, 근거가 있는 역할이나 역량, 공개 주장 ID, 두 근거가 만나는 조건, 잠재 니즈, 협력 유형·방식, 연결 이유, 불확실성, 확인 질문과 기존 설명 대비 차이를 담는다.
- [x] `reasoning.py`에서 추출 상태 `확인`과 의미상의 근거 적합성을 분리한다. 소비자 할인·과거 제휴는 해당 맥락에 남긴다. 일반적 교류 희망은 원문 범위로 표시한다. 대상과 내용이 명시된 요청과 별도 가설은 함께 허용한다.
- [x] 카탈로그와 공개 근거 양쪽의 주체·역할·조건이 맞는 경로만 가설로 제시한다. 기존 AI 가설은 비교에만 쓴다. AI가 기록한 차이를 신규·조건 구체화·추가 설명 없음·보류로 구분하고 근거와 이유를 함께 보여준다. 단순 재서술은 보강 실적으로 세지 않는다.
- [x] 근거 누락·주체 불명·충돌·보류·반려는 해당 경로에만 보류 사유와 필요한 정보를 남긴다. 근거가 갖춰진 미검토 항목은 활용하고 승인받은 가설도 가설로 유지한다.
- [x] 같은 명령에서 `OK`를 확인하고 변경 기록을 남긴다.

> 검증 기록　전체 27개 검사 통과. 실제 초안에서 네 분야의 가설 4건, 명시 요청 2건을 확인했다. 카탈로그 의도와 공개 근거 적용 범위 보강 후 독립 재검토 승인.

### 작업 5. 로컬 저장과 검토 이력

**생성**　`schema.sql`, `store.py`, `tests/test_store.py`

**입출력**　`refresh(db: Path, catalog: Path, inputs: Path) -> None`은 작업 1~4를 실행한다. `snapshot(db: Path) -> dict`는 `graph`, `results`, `decisions`, `queue`를 읽는다. `decide(db: Path, item: str, revision: str, state: str, note: str) -> None`은 판정과 의견을 저장한다.

- [x] 임시 DB와 입력 파일에 가상 근거 한 건을 넣고 같은 입력과 변경된 입력을 차례로 반영한다.

```python
def test_revision(self):
    refresh(self.db, self.catalog, self.inputs)
    rev = snapshot(self.db)["queue"]["source-a"]["revision"]
    decide(self.db, "source-a", rev, "승인", "시점 확인")
    refresh(self.db, self.catalog, self.inputs)
    self.assertEqual(snapshot(self.db)["decisions"]["source-a"], "승인")
    self.change_claim_text("source-a", "다른 적용 조건")
    refresh(self.db, self.catalog, self.inputs)
    self.assertEqual(snapshot(self.db)["decisions"]["source-a"], "미검토")
    with self.assertRaises(ValueError):
        decide(self.db, "source-a", rev, "승인", "이전 버전")
```

- [x] `python3 -B -m unittest discover -s tests -p test_store.py -v`에서 `store` 부재를 확인한다.
- [x] `schema.sql`에 그룹·개념·주체, 방향이 있는 관계, 문서·인용과 관계별 근거, 검토 항목·판정 이력, 결과를 정의한다. 외래 키로 경로를 보존하고 기존 분석 경로에는 쓰지 않는다.
- [x] `store.py`에서 내용과 의존 근거를 포함한 버전으로 판정을 찾는다. 변경된 항목은 미검토로 두고 과거 의견을 이력에 보존한다. 오래된 버전의 판정 요청을 거절한다.
- [x] 갱신과 판정 시 한 트랜잭션에서 관련 결과를 다시 계산한다. 실패 시 직전 결과를 유지한다. 검토 목록은 출처 충돌·누락·주체 혼동·모호한 표현을 우선한다.
- [x] 같은 명령에서 `OK`를 확인하고 변경 기록을 남긴다.

> 검증 기록　SQLite 임시 DB에서 판정 유지·근거 변경·롤백·외래 키를 확인했다. 실제 그룹 88개를 복원했고 전체 검사 33개 통과. 독립 재검토 승인.

### 작업 6. 완료 기준 집계와 로컬 실행

**생성**　`audit.py`, `app.py`, `tests/test_audit.py`

**입출력**　`summarize(snapshot: dict, targets: dict) -> dict`는 작업 5의 결과와 `inputs/pet/targets.json`에 적힌 분야·잠정 목표를 읽어 `counts`, `gaps`, `representatives`, `passed`를 돌려준다. `app.py`의 `main(argv: list[str]) -> int`가 `refresh`와 `audit`를 제공한다.

- [x] 나머지 조건을 충족한 가상 자료로 중복 대표와 응답 부족을 검사한다.

```python
def test_distinct_groups(self):
    s = self.snapshot_with_representatives([["a"], ["a"], ["c"], ["d"]])
    self.assertFalse(summarize(s, self.targets)["passed"])
    s = self.snapshot_with_representatives([["a", "b"], ["a"], ["c"], ["d"]])
    self.assertEqual(set(summarize(s, self.targets)["representatives"].values()),
                     {"a", "b", "c", "d"})
    self.assertFalse(summarize(self.only_one_enriched_field, self.targets)["passed"])
```

- [x] `python3 -B -m unittest discover -s tests -p test_audit.py -v`에서 `audit` 부재를 확인한다.
- [x] `audit.py`에서 원본과 그룹 ID 집합을 비교하고, 각 그룹의 분야·역할 또는 미확정 이유를 검사한다. 분야별로 양쪽 근거까지 추적 가능한 후보 중 서로 다른 대표 그룹을 배정한다. 첫 후보가 겹치면 다른 조합을 찾는다.
- [x] 모든 신규 가설의 두 근거와 연결 이유를 검사한다. 펫푸드·용품·헬스케어·펫테크 네 분야 대표, 두 분야 이상에서 각각 한 건 이상의 신규 설명 또는 조건 구체화, 근거 부족 보류 한 건 이상, 원문 50건 이하를 확인한다. `counts.originals`는 원문 수이며, `representatives`는 분야별 대표 그룹 ID다. 근거 경로와 기존 설명의 차이는 사람이 대조할 수 있도록 ID를 출력한다.
- [x] 분야별 문서·사례·개념 수, 가설·보류 그룹 수와 검토 상태를 각각 센다. 공통 원문 5~10건, 분야당 3~5건, 협업 사례 5~10건, 핵심 개념 50~100개의 편차와 이유를 기록한다. 잠정 수치 미달만으로 실패시키지 않는다.
- [x] `app.py`에서 `refresh --inputs inputs/pet`은 기존 전체 결과를 읽어 `local/knowledge.sqlite3`에 저장한다. `audit --inputs inputs/pet`은 같은 DB에서 집계를 출력한다. 자동 검사 통과는 종료값 0, 미충족은 1과 사유를 돌려준다.
- [x] 같은 단위 검사에서 `OK`를 확인하고 변경 기록을 남긴다.

> 검증 기록　실제 입력 88개 그룹, 네 대표 그룹, 공개 원문 19건, 협업 5건, 용어 51개를 확인했다. 자동 감사 통과, 전체 41개 검사 통과. 독립 재검토 승인.

### 작업 7. 그룹별 검토와 근거 그림

**생성**　`web.py`, `style.css`, `tests/test_web.py`　**수정**　`app.py`

**입출력**　`render_group(snapshot: dict, group_id: str) -> str`과 `serve(db: Path, inputs: Path, port: int) -> None`은 작업 5·6의 조회·판정·집계를 사용한다. `app.py serve --inputs inputs/pet`은 `127.0.0.1:8765`에서만 요청을 받는다. 세 명령 모두 `--db`로 기본 DB 경로를 바꿀 수 있다.

- [x] 두 근거를 가진 가설과 다른 보류 건, HTML 태그가 포함된 인용문이 있는 가상 그룹으로 화면을 검사한다.

```python
def test_trace(self):
    html = render_group(self.snapshot, "demo")
    for label in ("카탈로그", "공개 자료", "기존 가설", "보강 가설", "보류", "확인 질문"):
        self.assertIn(label, html)
    self.assertIn('href="#evidence-cat1"', html)
    self.assertIn('href="#evidence-pub1"', html)
    self.assertNotIn("<script>alert(1)</script>", html)
```

- [x] `python3 -B -m unittest discover -s tests -p test_web.py -v`에서 `web` 부재를 확인한다.
- [x] `web.py`와 `style.css`에서 그룹별 분야·역할·요청·기존 가설·차이·한계와 선택한 용어의 뜻·원래 표현·구별어를 표시한다. 가설 하나를 선택하면 카탈로그 역량과 산업 조건이 만나는 경로를 SVG와 글자로 보여준다. 연결을 누르면 인용, 이미지·페이지, 공개 문서 절·표와 링크를 확인할 수 있게 한다.
- [x] 검토 목록에서 상태·보류 사유·분야별 집계로 이동하고 판정과 의견을 저장한다. 로컬 요청의 출처와 판정 버전을 검사한다. 텍스트를 이스케이프하고 검증된 카탈로그 이미지 경로만 제공한다. 공개 링크를 열지 않아도 저장한 설명과 위치를 볼 수 있게 한다.
- [x] 같은 명령에서 `OK`를 확인하고 변경 기록을 남긴다.

> 검증 기록　전체 51개 검사 통과. 기존 가설 69건의 근거 상태와 SVG 연결을 확인했다. 로컬 HTTP와 임시 DB 판정 저장을 검증했고 독립 재검토를 마쳤다.

### 작업 8. 실제 입력으로 완료 여부 판정

**생성**　`inputs/pet/targets.json`, `inputs/pet/sources.json`, `inputs/pet/knowledge.json`, `tests/test_acceptance.py`, `local/acceptance.md`　**수정**　`README.md`

**입출력**　작업 1~7의 공개 인터페이스를 사용한다. 테스트용 가상 자료는 실제 집계에 넣지 않는다.

- [x] 임시 DB에서 실제 자료로 다음 검사를 작성한다. 설계 예시인 LEFU의 보강 결과를 정답으로 고정하지 않는다.

```python
def test_pet_evidence(self):
    refresh(self.db, self.catalog, self.inputs)
    s = snapshot(self.db)
    report = summarize(s, self.targets)
    self.assertEqual(len(s["results"]), 88)
    self.assertTrue(report["passed"], report["gaps"])
    self.assertEqual(len(set(report["representatives"].values())), 4)
    self.assertLessEqual(report["counts"]["originals"], 50)
```

- [x] `python3 -B -m unittest discover -s tests -p test_acceptance.py -v`에서 실제 조사 입력이 없어 실패함을 확인한다.
- [x] 조사 요청을 받으면 `research.md`에 따라 네 분야를 조사한다. 후보별 사용 조건과 원문 위치를 확인하고 AI 해석과 출처를 분리한다. 한영 대응어, OEM·ODM 차이, 업체·브랜드 관계, 기존 제휴·소비자 안내의 오인 가능성을 실제 자료에서 대조한다.
- [x] 기존 분석 폴더의 파일별 SHA-256을 기록한 뒤 `python3 -B app.py refresh --inputs inputs/pet`으로 DB를 생성한다. `python3 -B app.py audit --inputs inputs/pet`에서 미충족 항목과 편차를 확인한다. `python3 -B -m unittest discover -s tests -v`의 전체 결과를 기록한다.
- [x] `python3 -B app.py serve --inputs inputs/pet`으로 화면을 연다. 네 대표 그룹의 인용 위치와 최소 두 분야의 보강 전후를 확인한다. 서버를 종료하고 `local/knowledge.sqlite3`을 `local/check.sqlite3`으로 복사한다. 같은 명령에 `--db local/check.sqlite3`을 붙여 재시작한다. 근거 하나를 보류해 갱신 후 의존 설명만 보류되는지 확인한다. 기존 분석 폴더의 실행 전후 파일 해시가 같은지 대조한다.
- [x] `README.md`에는 실행법, `local/acceptance.md`에는 자동 검사와 실제 근거 대조 결과, 미달 이유를 구분해 남긴다. 둘 다 충족해야 완료로 표시한다. 근거가 모자라면 수치나 입력을 꾸미지 않고 미충족 상태를 유지한다. 로컬 DB와 원문·개인정보는 커밋에서 제외한다.

> 검증 기록　실제 입력으로 자동 감사와 전체 검사 52개 통과. 네 분야 원문·그룹 화면과 임시 DB 보류 동작을 확인했다. 기존 파일 3,586개 해시 일치. 독립 검토 승인.

## 통합 검토

명시 요청 화면에서 카탈로그 인용, AI 해석 여부, 사람의 검토 상태를 각각 표시했다. 수정 후 전체 검사 53개와 실제 자료 자동 감사를 다시 통과했다. [검증 결과](../../../poc-industry-knowledge/local/acceptance.md)

