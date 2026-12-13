# 산업 지식 연결 PoC

공개된 산업 지식과 [카탈로그 분석 결과](../poc-catalog-analysis/review/full/assets/data.js)를 연결해 참가 업체의 잠재 니즈와 협력 가능한 업체 유형을 설명한다. 첫 적용 대상은 펫 산업이다.

기존 카탈로그의 88개 그룹을 조회할 수 있다. 각 그룹에서 원문 인용, 공개 자료, 기존 가설, 새 협업 가설 또는 보류 사유를 확인한다. 현재 네 분야의 서로 다른 네 그룹에서 공개 지식으로 협업 조건을 보강한 가설을 볼 수 있다.

## 실행하기

프로젝트 루트에서 아래 명령을 실행한다. Python 3.10 이상과 표준 라이브러리를 사용한다.

```sh
cd poc-industry-knowledge
python3 -B app.py refresh --inputs inputs/pet
python3 -B app.py audit --inputs inputs/pet
python3 -B app.py serve --inputs inputs/pet
```

브라우저에서 [로컬 검토 화면](http://127.0.0.1:8765/)을 열고 그룹을 검색한다. 그룹 화면에서 가설을 선택하면 카탈로그 인용과 공개 자료의 위치로 이동할 수 있다. 검토 목록에서 근거의 판정과 의견을 저장할 수 있다. 집계 화면은 분야별 근거 수, 결과, 판정 상태를 보여준다.

기본 DB는 `local/knowledge.sqlite3`이다. 다른 복사본에서 검토하려면 각 명령 뒤에 `--db 경로`를 붙인다. 동일한 DB를 갱신하면 근거가 바뀌지 않은 항목의 판정이 이어진다. 서버는 `Ctrl+C`로 종료한다. 로컬 DB, 원문 사본과 개인정보는 버전 관리에서 제외한다.

## 실제 입력과 검증

첫 회차의 협업 가설은 AI가 정리한 조건부 설명이다. 기본 DB의 검토 항목 418건은 모두 미검토 상태다. 84개 그룹에는 결합 근거가 충족된 가설이 없어 사유를 남겼다.

- [공개 자료의 발행처·링크·위치·주장](inputs/pet/sources.json) · [과업의 집계 기준](inputs/pet/targets.json)
- [자동 감사와 실제 근거 대조 결과](local/acceptance.md) · [조사 기준](research.md)
- [개발 요구사항](../docs/REQUIREMENTS.md) · [승인된 설계](../docs/superpowers/specs/2026-12-13-pet-industry-knowledge-design.md) · [구현 계획](../docs/superpowers/plans/2026-12-13-industry-knowledge.md)

## 단계별 파이프라인과 용품 확장 검증

등록된 조사 입력을 사용하는 별도 실행기다. 실행 중 외부 검색이나 AI API 호출은 하지 않는다. `inputs/pet/pipeline/food/`와 `supplies/`의 `scope.json`, `sources.json`, `industry.json`, `mappings.json`, `reinforcements.json`을 차례로 검증한다.

```sh
python3 -B pipeline.py --inputs inputs/pet/pipeline/food --output local/pipeline/food
python3 -B pipeline.py --inputs inputs/pet/pipeline/supplies --output local/pipeline/supplies --previous local/pipeline/food
python3 -B -W error::ResourceWarning -m unittest discover -s tests -v
```

출력 경로는 새 디렉터리여야 한다. 재실행할 때는 다른 출력 경로를 지정한다. `--previous`는 완료된 이전 실행을 읽어 근거와 구조를 이어 쓰며 이전 파일을 보존한다. 입력이 빠지면 해당 단계는 대기하고 후속 단계는 차단된다.

각 출력에는 `01-catalog.json`부터 `07-reinforcement.json`, 단계별 입력 해시와 상태를 담은 `status.json`, 관계 내보내기 `graph.json`, 확장 비교 `compare.json`, 별도 `knowledge.sqlite3`가 생긴다. `06-mapping.json`은 보강 전 결과이며 최종 매핑은 `07-reinforcement.json`의 `remapping`에 있다.

실제 표본에서 LEFU·PEALTH의 공통 제조 역할을 SINOFIZ에 재사용했다. 용품 확장의 7단계에서 KREI 근거로 위탁 제조 역할을 추가해 LEFU의 보류 매핑을 연결했다. IIPE와 매기앤보는 보류했다. 신규 매핑과 가설은 모두 미검토 상태다. 기존 검토 화면은 기본 DB를 사용하며 새 실행을 편집하는 화면은 포함하지 않는다.

- [실제 두 실행의 검증 결과와 한계](local/pipeline/acceptance.md)
- [파이프라인 설계 및 시각화 데이터 계약](../docs/superpowers/specs/2026-12-14-industry-knowledge-pipeline-design.md#시각화-설계)

### 웹에서 검증하기

이 폴더에서 `python3 -B app.py serve`를 실행하고 [파이프라인 검증](http://127.0.0.1:8765/pipeline)을 연다. 기본 포트를 사용 중이면 `--port 8766`처럼 다른 로컬 포트를 선택할 수 있다.

- **단계별 검증**에서 펫푸드와 용품 확장 실행을 바꿔 볼 수 있다. 각 단계에서 입력 해시·사용한 이전 산출물·검증 상태를 확인한다. 조사 질문에서 카탈로그 단서로, 공개 주장 또는 역할에서 관련 근거와 매핑으로 이동할 수 있다.
- **관계 그래프**에서 영역 간 관계, 영역 소속, 업체 관계를 선택한다. 노드에서는 직접 연결을 강조하고 연결선에서는 원문·시점·관계 상태를 확인한다. 가설은 상대 업체 유형과 조건으로 표시한다.

이 화면은 저장된 실행 결과를 읽는다. 포함된 용품 확장 결과에는 문서에 기록된 몬지–밀레펫 사례와 LEFU의 협력 업체 유형 가설이 있다. 영역 간 관계는 해당 표본에서 근거가 확인되지 않아 비어 있다.
