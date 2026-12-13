# 산업 지식 파이프라인과 확장 검증 구현 계획

> **For agentic workers** 실행 승인 후 `superpowers:subagent-driven-development` 또는 `superpowers:executing-plans`를 사용한다. 검증 결과와 함께 작업별 `- [ ]`를 갱신한다.

**목표**　공개 자료에서 만든 공통 역할을 펫푸드 업체에 적용하고, 반려동물 용품을 추가해 역할과 근거를 재사용할 수 있는지 검증한다.

**구조**　기존 카탈로그·출처·관계·검토 로직을 사용한다. 로컬 실행기가 단계 산출물을 차례로 받아 검증하고, 공개 지식과 업체 매핑과 보강 결과를 각각 보관한다. 조사와 해석은 기존처럼 AI 조사 세션에서 정리해 입력으로 등록한다.

**기술**　Python 3.10 이상, 표준 라이브러리, JSON, 기존 SQLite 저장 및 `unittest`.

**설계**　[2026-12-14 승인된 파이프라인·시각화 설계](../specs/2026-12-14-industry-knowledge-pipeline-design.md)

**상태**　A 방식으로 6개 작업의 구현·독립 검토와 전체 통합 검토를 완료했다. 펫푸드와 용품 확장 실행이 각각 7단계를 완료했고 전체 테스트 78개가 통과했다. [실제 실행과 검증 기록](../../../poc-industry-knowledge/local/pipeline/acceptance.md)

## 공통 제약

- 검증 범위는 펫푸드 → 반려동물 용품이다. 첫 실행의 신규 구조와 매핑 범위에서 용품을 제외한다. 기존 카탈로그를 읽고 다른 산업 자료는 가져오지 않는다.
- 기존 `poc-catalog-analysis/`, `poc-industry-knowledge/local/knowledge.sqlite3`, 사람의 판정, 기존 `app.py` 동작과 검토 화면을 보존한다. 신규 결과는 별도 경로에 출력한다.
- 해석은 검증된 참조·위치·시점과 연결하고 AI 생성 여부·출처 유형·사람 판정을 각각 기록한다. 유효한 미검토 항목은 허용한다.
- 공개 원문은 기존 50건 상한을 따른다. 외부 검색에는 공개 업체명과 산업 용어만 쓰고, 링크·인용 위치·요약을 보존한다.
- 시각화는 승인된 설계의 표·차트·그래프 요구를 데이터 계약과 연결한다. 화면 개발, 실명 추천·주선, 별도 유료 API는 작업 범위 밖이다.

## 우선 검증할 실패 사례

| 조건 | 기대 결과 | 작업 |
| --- | --- | --- |
| 두 그룹의 원문 항목 ID가 같다 | 그룹 ID를 포함해 정확한 단서와 질문에 연결 | 1 |
| 이전 조사 질문에만 연결된 주장 또는 사용 불가 주장 | 현재 산업 구조의 근거에서 제외하고 이유 표시 | 2 |
| 업체가 참조하는 공통 역할이 누락되거나 분야 범위가 다르다 | 업체의 자체 역할을 만들어 채우지 않고 미매핑 상태 기록 | 3 |
| 검토 후보 없이 공통 역할을 덮어쓰거나 카탈로그 문구로 일반화 | 기존 구조를 유지하고 보류 사유 기록 | 4 |
| 확장과 재실행 과정에서 앞선 근거가 바뀌거나 산출물이 빠졌다 | 이전 결과를 보존하고 의존 단계의 처리 상태를 실제와 일치시킴 | 5·6 |

## 파일 배치와 실행 계약

이하 파일은 `poc-industry-knowledge/` 기준이다. 운영 공통 로직과 펫 실험의 입력을 다음처럼 구분한다.

| 파일 | 책임 |
| --- | --- |
| `pipeline_catalog.py` | 1–3단계. 기존 카탈로그 확인, 범위별 분석 단서, 공개 조사 질문 |
| `pipeline_knowledge.py` | 4–5단계. 공개 주장 등록, 독립 산업 구조 검증 |
| `pipeline_mapping.py` | 6–7단계. 공통 역할에 매핑, 보강과 영향 비교 |
| `pipeline.py` | 순서·대기 상태·산출물 저장, 확장 실행 및 결과 집계 |
| `inputs/pet/pipeline/{food,supplies}/` | 펫 실험의 단계별 등록 입력 |
| `local/pipeline/` | 실행별 산출물, 근거 링크, SQLite 및 검증 결과 |
| `tests/test_pipeline_*.py` | 단계 테스트와 실제 입력 검증 |

`python3 -B pipeline.py --inputs DIR --output DIR [--previous DIR]`로 실행한다. 각 입력 디렉터리에는 `scope.json`과 해당 단계에서 요구하는 등록 파일을 둔다. 기존 카탈로그 경로는 이전 PoC의 출력 경로를 기본값으로 사용한다. 별도 입력 경로는 임시 테스트에서 `run`에 넘긴다. 실행기는 `01-catalog.json`, `02-analysis.json`, `03-questions.json`, `04-evidence.json`, `05-industry.json`, `06-mapping.json`, `07-reinforcement.json`, `status.json`을 기록한다. 새 구조를 반영한 경우 보강 기록에서 다음 구조와 재매핑 결과를 구분한다. `--previous`는 완료된 이전 실행을 읽기 전용으로 사용한다. 용품 입력의 `scope.fields`는 추가 범위를 담는다. 두 번째 실행에서는 첫 실행의 단서·질문·채택 근거를 이어 쓰고, 용품의 산출물을 더해 누적 결과를 만든다.

상태 파일의 `stages` 배열은 단계별 `status`(`complete`, `waiting`, `blocked`, `invalid`), `inputs`(파일/선행 산출물 이름과 SHA-256), `output`, `checks`, `issues`를 기록한다. 참조만 저장하는 카탈로그 단서는 `group_id`, `fact_id`, 인용 위치의 `ref`를 사용한다. 입력 없이 다음 단계를 건너뛰지 않으며, 광범위한 재구성 프레임워크와 새 UI는 추가하지 않는다.

현재 폴더에는 Git 저장소가 없다. 작업별로 파일 변경분과 검증 결과를 남기며 저장소 초기화와 커밋은 하지 않는다.

### 작업 1. 1–3단계 카탈로그와 조사 질문

**파일**　`pipeline_catalog.py`, `tests/test_pipeline_catalog.py`

**인터페이스**　`catalog_manifest(path: Path) -> dict`는 `path, sha256, groups, documents, issues`를 반환한다. `analyze(manifest: dict, scope: dict) -> dict`는 `groups, clues, gaps, baseline`을 반환한다. `derive_questions(analysis: dict, scope: dict) -> dict`는 `questions` 배열을 반환한다. `scope.json`에는 `fields`, 검증 표본인 `samples`(`group_id, field`), `topics`(`id, field, question, evidence_type, fields, priority`)가 있다. 미확정 표본의 `field`는 `null`로 두고 분야별 대표 표본 수에 포함하지 않는다. `topics.fields`는 매칭할 기존 추출 항목 종류이며 빈 배열은 업계 공통 질문이다.

- [x] 가상 입력에서 두 그룹의 `f1`이 다른 인용을 갖도록 두고 `test_questions_preserve_group_context`를 작성한다. 방향이 다른 두 분야로 구분한 그룹에서 첫 분야만 선택하는 질문을 만든다. 아래 계약과 미확정 그룹 보존을 확인한다.

```python
self.assertEqual(analysis["clues"][0]["fact_id"], "f1")
self.assertEqual({(x["group_id"], x["ref"]) for x in analysis["clues"]},
                 {("g1", "rp1"), ("g2", "rp2")})
self.assertEqual(questions["questions"][0]["clue_refs"],
                 [{"group_id": "g1", "fact_id": "f1", "ref": "rp1"}])
```

- [x] `python3 -B -m unittest discover -s tests -p test_pipeline_catalog.py -v`에서 모듈 부재로 실패함을 확인한다.
- [x] `catalog.py`의 읽기·인용 대조를 재사용한다. 입력 지문을 대조하고, 검증 표본 안에서 분야별 비교 단서와 누락 사유를 추린다. 업체명·유사 문구만으로 역할을 단정하지 않는다.
- [x] 각 질문에 `id, field, question, evidence_type, priority, clue_refs`를 담는다. 공통 질문은 단서 배열이 비어 있고 근거 범위를 명시한다. 나머지 질문의 단서가 없으면 조사 이유를 공백 기록과 연결한다. 원문 내용을 외부 조사 요청에 복사하지 않는다.
- [x] 같은 명령에서 `OK`를 확인하고 적용한 범위를 기록한다.

> 검증 기록　실제 그룹 88개와 페이지 273개를 읽었다. 중복 질문과 모호한 인용 참조를 배제하는 보강 후 전체 57개 테스트 통과. 독립 재검토 승인.

### 작업 2. 4–5단계 출처를 공통 산업 구조로 연결

**파일**　`pipeline_knowledge.py`, `tests/test_pipeline_knowledge.py`

**인터페이스**　`register_evidence(questions: dict, rows: list[dict]) -> dict`는 `originals, claims, links, holds`를 반환한다. `claims`는 채택된 주장 ID, `links`는 주장 ID에서 연결된 질문 ID 목록으로 가는 사전이다. 보류 행은 해당 ID와 사유를 갖는다. `sources.json`의 주장마다 `question_ids`를 명시한다. `derive_industry(evidence: dict, draft: dict, previous: dict | None = None) -> dict`는 `areas, concepts, edges, cases, holds`를 반환한다. `industry.json`은 같은 배열 이름으로 정리된 입력이다. 분야 노드는 `id, name, field, source_ids`를 가진다. 역할과 일반 관계는 `graph.py`의 기존 유형과 `source_ids`를 쓰고, 필요하면 적용 분야 `fields`를 부여한다. 공개 사례는 `case_id`와 공개 주장 ID를 참조한다.

- [x] `test_unlinked_or_disallowed_source_cannot_define_a_role`에서 현재 질문에 맞는 주장, 다른 질문의 주장, 사용 불가 주장을 넣는다.

```python
self.assertEqual(set(evidence["claims"]), {"linked"})
self.assertEqual({x["id"] for x in evidence["holds"]}, {"old", "denied"})
self.assertEqual({x["id"] for x in industry["concepts"]}, {"manufacturer"})
self.assertEqual({x["id"] for x in industry["holds"]}, {"unsupported-role"})
```

- [x] `python3 -B -m unittest discover -s tests -p test_pipeline_knowledge.py -v`에서 모듈 부재로 실패함을 확인한다.
- [x] `sources.index_sources`를 재사용한다. 질문이 여러 건인 같은 원문을 중복 집계하지 않는다. 채택된 주장·질문 연결과 보류 사유를 저장한다.
- [x] 비어 있는 카탈로그를 주고 `graph.assemble`의 관계·근거 검사를 재사용한다. 5단계에는 업체 그룹 참조를 허용하지 않는다. 일반 관계와 실제 공개 사례를 나눠 기록한다. 명시적 영역 간 일반 관계 입력이 있다면 공개 근거와 범위를 확인해 `edges`에 `predicate: area_relation`으로 따로 보관한다.
- [x] 확장 시 이전에 검증된 역할 ID를 이어 쓴다. 같은 내용의 중복 입력은 하나로 합치고 서로 다른 의미가 같은 ID에 들어오면 보류를 기록한다. 같은 명령에서 `OK`를 확인한다.

> 검증 기록　조사 질문에 연결된 공개 주장으로 독립 구조를 검증했다. 관계의 적용 범위와 관련 개념 참조 보강 후 전체 62개 테스트 통과. 독립 재검토 승인.

### 작업 3. 6단계 업체 매핑과 보류

**파일**　`pipeline_mapping.py`, `tests/test_pipeline_mapping.py`

**인터페이스**　`map_catalog(catalog: dict, analysis: dict, evidence: dict, industry: dict, draft: dict) -> dict`는 `mapped, holds, candidates, requests, hypotheses, baseline, knowledge`를 반환한다. `mappings.json`의 `mappings`에는 `id, group_id, field, role_id, fact_id, ref, reason`을 쓴다. 보강이 필요한 행에는 희망 역할 또는 관계를 설명하는 `gap`을 붙일 수 있다. 그 경우 매핑 행의 `id`를 보강 후보 ID로 쓴다. 별도의 `proposals`와 `request_intents`는 기존 해석 계약을 따른다. `knowledge`는 `graph.assemble`의 입력 계약을 사용한다.

- [x] `test_mapping_uses_industry_role_and_scoped_quote`에서 존재하는 공통 역할을 참조한 두 업체, 다른 분야 역할을 참조한 업체, 없는 역할을 참조한 업체를 대조한다. `test_mapping_uses_industry_role_and_scoped_quote`에 다른 그룹의 인용을 바꿔 끼우는 입력도 포함한다.

```python
self.assertEqual({m["id"] for m in result["mapped"]}, {"good-a", "good-b"})
self.assertEqual({m["role_id"] for m in result["mapped"]}, {"manufacturer"})
self.assertEqual({m["id"] for m in result["holds"]}, {"wrong-field", "unknown", "wrong-quote"})
self.assertTrue(all("reason" in candidate for candidate in result["candidates"]))
```

- [x] `python3 -B -m unittest discover -s tests -p test_pipeline_mapping.py -v`에서 모듈 부재로 실패함을 확인한다.
- [x] 유효한 5단계 역할과 조사 근거, 표본 내의 2단계 그룹·항목·인용, 해당 분야와 적용 범위를 대조한다. 기존 `has_role`과 제품·시점 검사를 활용한다. 제품 및 카탈로그 주체는 그룹 내에 두고, 역할은 5단계 ID를 참조한다.
- [x] 역할의 의미를 확정할 수 없으면 보류 사유를 남긴다. 매핑 과정에서 확인한 새 용어 또는 관계를 검토 후보로 내보내되, 기존 역할 본문은 수정하지 않는다. 과거 가설은 비교에 사용한다. 명시 사실과 조건부 가설은 기존 `reasoning.evaluate`의 근거·판정 규칙을 따른다.
- [x] 같은 명령에서 `OK`를 확인한다. 역할의 공통 참조와 잘못된 매핑의 보류를 기록한다.

> 검증 기록　펫푸드 두 업체와 용품 한 업체가 공통 제조 역할을 참조했다. 근거가 없는 역할과 모호한 주체를 보류했다. 전체 67개 테스트 통과. 독립 검토 승인.

### 작업 4. 7단계 보강과 재매핑

**파일**　`pipeline_mapping.py`, `tests/test_pipeline_mapping.py`

**인터페이스**　`reinforce(industry: dict, mapping: dict, evidence: dict, edits: list[dict]) -> dict`는 `industry, applied, holds`를 반환한다. `reinforcements.json`의 각 행은 `candidate_id, reason` 및 `concepts`, `edges`의 추가 항목을 담는다. 6단계 후보의 ID를 실제로 참조하며, 각 추가 항목에는 4단계에서 채택한 공개 주장 ID를 붙인다. 채택 항목의 `applied`와 `holds`는 각각 `candidate_id, reason, item_ids` 또는 `candidate_id, reason`을 담는다. 6단계에서 미확정으로 남긴 새 역할을 추가했다면 그 역할을 사용한 매핑이 달라지는지 확인한다.

- [x] `test_reinforcement_can_add_supported_meaning_without_replacing_roles`에서 근거를 갖춘 후보, 근거가 없는 후보, 기존 역할 의미를 바꾸는 후보를 넣는다. 판정 상태가 없는 입력을 사용한다.

```python
self.assertEqual({x["candidate_id"] for x in updated["applied"]}, {"candidate-new"})
self.assertEqual({x["candidate_id"] for x in updated["holds"]}, {"candidate-no-proof", "candidate-replace"})
self.assertEqual(original_role, next(r for r in updated["industry"]["concepts"] if r["id"] == "manufacturer"))
self.assertIn("new-role", {r["id"] for r in updated["industry"]["concepts"]})
```

- [x] `python3 -B -m unittest discover -s tests -p test_pipeline_mapping.py -v`에서 새 테스트 실패를 확인한다.
- [x] 5단계와 같은 근거 검사로 보강을 확인한다. 근거를 갖춘 새 항목 또는 기존 의미를 유지하는 출처 보완만 반영한다. 기존 역할의 의미를 바꿔야 할 때는 원인과 영향을 보류 기록에 남긴다.
- [x] 승인된 사람 판정이 기록된 것처럼 표시하지 않는다. 같은 명령에서 `OK`를 확인한다. 기존 구조, 다음 구조, 반영·보류 이유를 대조한 결과를 남긴다.

> 검증 기록　보강 후보를 공개 근거와 대조해 LEFU의 위탁 제조 역할을 추가했다. 누적 표본 직접 호출에서 매핑 3→4건, 기존 역할은 유지. 전체 69개 테스트 및 독립 검토 통과.

### 작업 5. 연결 실행과 검증 산출물

**파일**　`pipeline.py`, `store.py`, `tests/test_pipeline_run.py`

**인터페이스**　`run(inputs: Path, output: Path, catalog: Path, previous: Path | None = None) -> dict`는 `status.json`의 내용을 반환한다. `store.save_graph(db: Path, graph: dict) -> None`은 기존 저장 트랜잭션을 공통으로 사용한다. `graph.json`은 `nodes`와 `edges`를 담는다. 연결에는 `subject, object, predicate, source_ids, fact_refs, evidence_type, ai_generated, review_state`를 기록한다. 업체·영역·역할 식별자는 해당 단계와 동일하게 유지한다. `compare.json`은 확장 전후의 `reused, added, unchanged_mappings, affected_mappings, applied_reinforcements, holds` 목록을 담는다.

- [x] `test_missing_research_blocks_later_stages`와 `test_same_registered_inputs_regenerate_the_same_outputs`를 작성한다. 후자는 임시 디렉터리 두 곳에 같은 등록 입력을 사용해 비교한다.

```python
self.assertEqual([s["status"] for s in partial["stages"]],
                 ["complete", "complete", "complete", "waiting", "blocked", "blocked", "blocked"])
self.assertFalse((partial_dir / "06-mapping.json").exists())
self.assertEqual(a_industry, b_industry)
self.assertEqual(a_mapping, b_mapping)
self.assertNotIn(("firm-a", "firm-b"), inferred_company_edges)
```

- [x] `python3 -B -m unittest discover -s tests -p test_pipeline_run.py -v`에서 새 모듈 또는 기능 부재를 확인한다.
- [x] 단계별 최소 필수 입력을 `scope.json`, `sources.json`, `industry.json`, `mappings.json`, `reinforcements.json`으로 받는다. 등록 입력이 없으면 해당 단계만 대기, 후속 단계는 선행 미완료로 기록한다. 이미 완료된 출력 경로의 이전 결과를 덮어쓰지 않는다. 입력을 보완하고 다시 실행할 때는 빈 출력 경로를 사용한다.
- [x] `--previous`가 주어지면 이전 5·7단계의 구조와 출처·매핑을 읽어 같은 식별자가 재사용되게 한다. 원본 카탈로그가 바뀌면 이전 매핑을 이어 쓰기 전에 불일치를 보고한다. 최종 보강 구조로 6단계를 한 번 더 실행하고 반영 전후를 기록한다.
- [x] 기존 저장 함수에서 입력 읽기와 그래프 저장 부분을 분리해 재사용한다. 신규 출력에만 SQLite를 만든다. 출력은 `local/pipeline/` 또는 임시 디렉터리로 제한한다. 기존 기본 DB, 카탈로그와 등록 입력을 보존한다. 신규 파일은 사람의 판정이 기록되기 전의 미검토 결과를 저장한다. 기존 PoC의 판정 이력은 기존 DB에 남고, 새 실행의 판정 가져오기는 별도 범위로 둔다.
- [x] 파일에서 사실과 가설, 출처 종류, 사람 검토 상태를 구별한다. 영역→영역은 근거가 있는 일반 관계와 관측 사례를 구분한다. 영역→업체는 실제 매핑에서 만든다. 업체→업체는 당사자가 식별된 문서 근거를 확인한다. 실명 근거가 부족하면 유형에 연결하거나 보류한다.
- [x] 같은 명령에서 `OK`를 확인하고 전체 검증 명령 `python3 -B -W error::ResourceWarning -m unittest discover -s tests -v`를 실행한다.

> 검증 기록　실제 초안의 두 실행에서 각 7단계가 연결됐다. 공개 주장 철회가 의존 역할·매핑을 보류시키도록 수정했다. 전체 77개 테스트와 독립 재검토 통과.

### 작업 6. 실제 확장 실행과 결과 기록

**파일**　`inputs/pet/pipeline/food/`, `inputs/pet/pipeline/supplies/`의 등록 입력 5종, `tests/test_pipeline_acceptance.py`, `README.md`, `local/pipeline/acceptance.md`

**인터페이스**　작업 5의 실행 명령과 산출물을 사용한다. 펫푸드의 제조 역할 검토 후보는 LEFU(`co-48c5e1d53055`, `f4`)와 ZIWI(`co-286c4a197f0d`, `f3`)다. 용품에서는 SINOFIZ(`co-4ff67c8eb4a6`, `f3`)를 공통 역할 후보로, 매기앤보(`co-928f3b7d32ff`)를 별도 조건 검토 후보로 삼는다. IIPE(`co-177f7f2d2b14`)처럼 단서가 부족한 그룹은 역할 보류 검증에 넣고 분야 소속을 추정하지 않는다. 표본과 제외 기준은 실행 전에 기록하고 실제 원문에서 뒷받침되지 않는 매핑은 보류한다.

- [x] `test_pet_expansion_reuses_role_and_preserves_evidence`를 임시 실행 디렉터리에 작성한다. 보강을 포함한 실제 두 실행에서 아래 값을 검증한다.

```python
self.assertGreaterEqual(len(food_subjects_of_shared_role), 2)
self.assertTrue(supplies_subjects_of_shared_role - food_subjects_of_shared_role)
self.assertTrue(supplies_only_concepts_or_edges)
self.assertEqual(food_evidence_before, retained_food_evidence_after)
self.assertTrue(expansion_report["applied_reinforcements"])
self.assertTrue(unresolved_groups)
```

- [x] `python3 -B -m unittest discover -s tests -p test_pipeline_acceptance.py -v`에서 등록 입력이 없어 실패함을 확인한다.
- [x] 각 표본의 카탈로그 위치와 공개 근거를 실제 대조한다. 공통 제조 역할을 두 분야에 적용할 근거와 분야별 표현의 한계를 확인한다. 기존 공개 원문과 인용 위치를 우선 활용하고, 필요한 공백에 한해 조사 범위 안의 공개 근거를 보완한다. 변경을 위해 의미가 다른 역할을 같은 ID로 합치거나 거래를 추정하지 않는다.
- [x] 펫푸드 실행과 용품 확장 실행을 아래처럼 실행한다. 7단계의 보강 반영 전후를 비교하고, 새 DB에서 무결성과 참조를 검사한다.

```sh
python3 -B pipeline.py --inputs inputs/pet/pipeline/food --output local/pipeline/food
python3 -B pipeline.py --inputs inputs/pet/pipeline/supplies --output local/pipeline/supplies --previous local/pipeline/food
python3 -B -W error::ResourceWarning -m unittest discover -s tests -v
```

- [x] 기존 카탈로그·기본 DB가 이 실행에서 변경되지 않았고 기존 명령과 검토 페이지의 테스트가 통과하는지 확인한다. 기존 검증 수치와 새 표본의 집계를 구분한다.
- [x] `acceptance.md`에 7단계 결과와 연결 확인, 확장 전후 재사용·추가·보류, 근거가 부족한 항목, 실행 한계를 기록한다. 단계별 표·차트와 세 가지 관계 그래프에 사용할 산출물의 대응을 명시하고 [시각화 설계](../specs/2026-12-14-industry-knowledge-pipeline-design.md#시각화-설계)와 연결한다. 목표 미충족은 그대로 표시한다.

> 검증 기록　실제 두 CLI 실행의 각 7단계와 전체 78개 테스트 통과. 공통 역할 재사용, 보강 후 재매핑, 그래프와 SQLite 무결성, 기존 3,587개 파일 해시 보존 확인. 독립 검토 승인.

## 통합 검토

이전 실행의 구조·근거·매핑을 읽어 용품을 추가했고, 위탁 제조 보강 이후 재매핑했다. 공개 근거를 철회하면 해당 근거에 의존한 역할과 매핑이 보류되는지 검증했다. 신규 실행은 미검토로 시작하고 기존 사람 판정은 기본 DB에 보존한다. 실제 사례와 조건부 가설은 그래프에서 별도 관계로 내보낸다.

