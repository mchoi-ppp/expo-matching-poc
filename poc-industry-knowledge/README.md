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
- [개발 요구사항](../docs/REQUIREMENTS.md) · [승인된 설계](../docs/superpowers/features/2026-12-13-pet-industry-knowledge/02-spec.md) · [구현 계획](../docs/superpowers/features/2026-12-13-pet-industry-knowledge/03-plan.md)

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
- [파이프라인 설계 및 시각화 데이터 계약](../docs/superpowers/features/2026-12-14-industry-knowledge-pipeline/02-spec.md#시각화-설계)

### 웹에서 검증하기

이 폴더에서 `python3 -B app.py serve`를 실행하고 [파이프라인 검증](http://127.0.0.1:8765/pipeline)을 연다. 기본 포트를 사용 중이면 `--port 8766`처럼 다른 로컬 포트를 선택할 수 있다.

- **단계별 검증**에서 펫푸드와 용품 확장 실행을 바꿔 볼 수 있다. 각 단계에서 입력 해시·사용한 이전 산출물·검증 상태를 확인한다. 조사 질문에서 카탈로그 단서로, 공개 주장 또는 역할에서 관련 근거와 매핑으로 이동할 수 있다.
- **관계 그래프**에서 영역 간 관계, 영역 소속, 업체 관계를 선택한다. 노드에서는 직접 연결을 강조하고 연결선에서는 원문·시점·관계 상태를 확인한다. 가설은 상대 업체 유형과 조건으로 표시한다.

이 화면은 저장된 실행 결과를 읽는다. 포함된 용품 확장 결과에는 문서에 기록된 몬지–밀레펫 사례와 LEFU의 협력 업체 유형 가설이 있다. 영역 간 관계는 해당 표본에서 근거가 확인되지 않아 비어 있다.

## 외부 접속과 판정 저장

외부 검토 화면(`https://<GATEWAY_HOST>/industry/`, 호스트는 `.env`에 지정)은 기존 카탈로그와 같은 Cloudflare Access 로그인 보호를 사용한다. 접속 권한은 Cloudflare Access 정책에서 관리하며 GitHub 저장소 접근 권한과는 별개다.

Python Worker와 SQLite 기반 Durable Object에서 실행하므로 로컬 PC가 꺼져 있어도 조회와 판정·의견 저장이 가능하다. 외부에서 저장한 검토 DB는 Cloudflare에 영구 보관되며, 로컬 `local/knowledge.sqlite3`와는 별개다. 로컬과 클라우드 사이의 자동 동기화는 없다.

### 배포하기

먼저 앞의 명령으로 로컬 검토 DB와 `food`, `supplies` 파이프라인 결과를 준비한다. Node.js와 Wrangler의 Cloudflare 로그인 및 Workers 배포 권한이 필요하다.

배포 대상(계정 ID, 게이트웨이 Worker 이름, 게이트웨이 호스트)과 Access 토큰 검증 값(팀 도메인, 애플리케이션 AUD 태그)은 저장소에 두지 않고 `.env`에서 읽는다. 값이 하나라도 없으면 배포하지 않고 멈춘다. `.env.example`을 `.env`로 복사해 값을 채운다. `.env`는 Git에서 제외되며, 같은 이름의 환경 변수가 있으면 환경 변수가 우선한다.

```sh
# poc-industry-knowledge/에서 실행
cp .env.example .env   # 처음 한 번만, 이후 값을 채운다
python3 -B deploy_cloudflare.py
```

- `build_cloudflare.py`는 현재 DB의 일관된 백업, 파이프라인 결과, 조사 입력과 근거 이미지를 `.wrangler/cloud/`에 준비한다. 이 폴더는 Git에서 제외된다.
- 비공개 `poc-industry-knowledge` Worker에 Python 코드를 배포한다. 공개 주소와 미리보기 주소는 비활성화하고 기존 Worker의 서비스 바인딩으로만 호출한다.
- `GATEWAY_WORKER_NAME`으로 지정한 기존 Worker의 카탈로그 자산을 `keep_assets`로 보존하면서 `/industry/` 요청을 연결한다. 기존 설정은 `.wrangler/cloud/gateway-settings-before.json`에 보관한다.
- 게이트웨이는 요청 호스트가 `ALLOWED_HOST`와 같고, `Cf-Access-Jwt-Assertion` 토큰의 서명(RS256), 발급자(`ACCESS_TEAM_DOMAIN`), 대상(`ACCESS_AUD`), 만료가 모두 맞을 때만 `/industry/`를 통과시킨다. 배포 스크립트가 `.env` 값으로 이 세 바인딩을 설정하며, 하나라도 없으면 `/industry/`는 403으로 닫힌다. 서명 키는 Access 팀 도메인의 공개 키 목록에서 가져오고, 가져오지 못하면 503이다.
- `ACCESS_TEAM_DOMAIN`은 Zero Trust 대시보드의 팀 도메인(`<팀>.cloudflareaccess.com`), `ACCESS_AUD`는 해당 Access 애플리케이션 개요의 "Application Audience (AUD) Tag"다.
- 클라우드 검토 DB는 최초 접속 시 준비된다. 이후 재배포가 클라우드의 판정과 의견을 초기 DB로 덮어쓰지 않는다. 카탈로그·조사 자료 자체를 바꾸는 경우에는 클라우드 DB 갱신을 별도로 계획해야 한다.

### 클라우드 실행 검증

```sh
python3 -B build_cloudflare.py
npx --yes wrangler dev --config .wrangler/cloud/wrangler.json --port 8787 --local --persist-to .wrangler/cloud/storage
```

로컬 Workers 런타임에서 [검토 화면](http://127.0.0.1:8787/)을 확인할 수 있다. 이 명령은 비공개 백엔드를 직접 실행하므로, 응답 HTML의 `/industry/` 접두 경로는 실제 배포된 게이트웨이를 통해 확인한다. 검증용 저장소는 `.wrangler/cloud/storage`이며 실제 클라우드 DB와 분리된다.

```sh
python3 -B -W error::ResourceWarning -m unittest discover -s tests -v
node --test tests/gateway.test.mjs
```
