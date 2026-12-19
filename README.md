# Expo Matching PoC

박람회 참가 업체의 니즈를 파악하고, 적합한 업체 간 비즈니스 미팅을 주선하기 위한 솔루션의 PoC(개념 검증) 프로젝트입니다.

현재는 펫 산업을 대상으로 **카탈로그에서 업체 정보를 추출하고, 공개 산업 지식과 연결해 잠재 니즈와 협력 가능한 업체 유형을 설명하는 과정**을 검증합니다. 특정 업체 간 매칭과 미팅 주선은 향후 구현 범위입니다.

## 주요 기능

| 구성 요소 | 구현 내용 |
| --- | --- |
| 카탈로그 분석 | 이미지 전처리, 문서 인식, 업체·브랜드별 정보 구조화, 원문 인용과 위치 연결 |
| 분석 결과 검토 | 원본·페이지·근거 발췌 이미지와 추출 결과 조회, 검토 CSV를 통한 판정 기록 |
| 산업 지식 연결 | 공개 자료의 주장, 산업 용어, 업체 역할·니즈·관계를 기존 카탈로그 데이터와 연결 |
| 협업 가설 검토 | 협력 가능한 업체 유형과 조건, 근거, 불확실성, 보류 사유 확인 |
| 로컬 검토 도구 | 그룹 검색, 근거별 승인·보류·반려 및 의견 저장, 분야별 집계 |
| 단계별 파이프라인 | 조사 입력 검증, 산업 구조 구성, 업체 연결, 보강 전후 비교와 관계 그래프 조회 |

카탈로그 분석 결과에는 이미지 261장, 전처리된 273페이지, 업체·브랜드 등을 묶은 88개 그룹이 포함되어 있습니다. 그룹 수가 실제 박람회 참가 업체 수를 의미하지는 않습니다. 산업 지식 검토 도구는 88개 그룹을 조회하며, 별도 파이프라인은 펫푸드와 용품 분야의 등록 표본을 처리합니다.

## 저장소 구성

```text
.
├── docs/                           # 전체에 걸친 문서 (요구사항, 개발 흐름, 설계 규칙, PoC 간 계약)
│   ├── REQUIREMENTS.md             # 개발 요구사항과 현재 상태
│   ├── development-workflow.md     # 개발 흐름 체크리스트
│   └── design/                     # 설계 문서 규칙과 PoC 간 계약
├── poc-catalog-analysis/
│   ├── docs/design/                # 이 PoC의 설계 문서
│   ├── data/                       # 카탈로그 원본 이미지
│   ├── review/                     # 샘플·전체 분석 결과와 정적 검토 화면
│   ├── review_pipeline.py          # 샘플 이미지 처리
│   ├── review_full.py              # 전체 이미지 처리와 보고서 생성
│   ├── review_api.py               # 문서 인식·정보 추출 API 연동
│   ├── review_group_api.py         # 업체 그룹별 정보 구조화
│   └── review_local_ocr.swift      # macOS Vision을 사용하는 로컬 문자 인식
└── poc-industry-knowledge/
    ├── docs/                       # 이 PoC의 설계 문서(design)와 기능 문서(features)
    ├── inputs/pet/                 # 공개 자료·산업 지식·검증 기준 입력
    ├── app.py                      # DB 갱신·자동 감사·웹 서버 실행
    ├── pipeline.py                 # 7단계 파이프라인 실행
    ├── pipeline_web.py             # 단계별 결과와 관계 그래프 화면
    ├── schema.sql                  # SQLite 데이터 구조
    ├── tests/                      # 산업 지식·파이프라인·검토 화면 테스트
    └── local/                      # 로컬 DB와 실행 결과 (Git 제외)
```

## 빠르게 실행하기

### 1. 저장소 내려받기

이 저장소는 Private이므로 접근 권한이 있는 GitHub 계정의 인증이 필요합니다. 원본과 전체 페이지 이미지가 포함되어 있어 내려받는 용량이 큽니다.

```sh
git clone https://github.com/mchoi-ppp/expo-matching-poc.git
cd expo-matching-poc
```

### 2. 산업 지식 검토 도구 실행

**Python 3.10 이상**이 필요합니다. 이 도구와 산업 지식 파이프라인은 Python 표준 라이브러리만 사용합니다. 저장된 입력으로 실행하므로 API 키와 별도 패키지 설치가 필요하지 않습니다.

저장소 루트에서 다음 명령을 실행합니다.

```sh
cd poc-industry-knowledge
python3 -B app.py refresh --inputs inputs/pet
python3 -B app.py audit --inputs inputs/pet
python3 -B app.py serve --inputs inputs/pet
```

`refresh`는 카탈로그와 조사 입력으로 `local/knowledge.sqlite3`를 생성·갱신합니다. `audit`는 저장된 근거와 PoC 검증 기준을 대조하며, 통과하면 종료 코드 0을 반환합니다.

브라우저에서 [산업 지식 검토 화면](http://127.0.0.1:8765/)을 엽니다. 그룹별 설명과 근거를 조회하고, 검토 목록에서 판정과 의견을 저장할 수 있습니다. 서버는 `Ctrl+C`로 종료합니다. 포트가 사용 중이면 `serve` 명령에 `--port 8766`을 추가합니다.

각 명령의 `--db 경로` 옵션으로 별도 검토 DB를 사용할 수 있습니다. 같은 DB를 갱신할 때 근거가 바뀌지 않은 항목의 판정은 유지됩니다.

외부에서는 Cloudflare 검토 화면(`https://<게이트웨이 호스트>/industry/`)에 로그인해 조회와 판정·의견 저장을 할 수 있습니다. 클라우드 DB는 로컬 DB와 별도로 유지됩니다. [배포 구성과 실행 방법](poc-industry-knowledge/README.md#외부-접속과-판정-저장)을 참고하세요.

### 3. 단계별 파이프라인 실행

`poc-industry-knowledge/`에서 실행합니다. 앞서 서버를 실행했다면 종료하거나 별도 터미널을 사용합니다.

```sh
python3 -B pipeline.py --inputs inputs/pet/pipeline/food --output local/pipeline/food
python3 -B pipeline.py --inputs inputs/pet/pipeline/supplies --output local/pipeline/supplies --previous local/pipeline/food
```

펫푸드 표본을 먼저 처리한 뒤, 그 결과의 지식과 근거를 이어 받아 용품 표본으로 확장합니다. 실행 중 외부 검색이나 AI API 호출은 하지 않습니다. 사전에 등록한 JSON 입력을 검증하고 연결합니다.

| 단계 | 산출물 |
| --- | --- |
| 1. 카탈로그 확인 | `01-catalog.json` |
| 2. 업체 데이터 분석 | `02-analysis.json` |
| 3. 조사 질문 도출 | `03-questions.json` |
| 4. 공개 근거 등록 | `04-evidence.json` |
| 5. 산업 구조 구성 | `05-industry.json` |
| 6. 업체와 산업 지식 연결 | `06-mapping.json` |
| 7. 지식 보강과 재연결 | `07-reinforcement.json` |

각 출력 폴더에는 단계별 입력·산출물의 해시와 상태를 기록한 `status.json`, 관계를 내보낸 `graph.json`, 확장 비교 결과인 `compare.json`, 별도 `knowledge.sqlite3`도 생성됩니다. 최종 연결 결과는 `07-reinforcement.json`의 `remapping`에 있습니다.

출력 경로는 `local/pipeline/` 또는 시스템 임시 디렉터리 아래의 새 폴더나 빈 폴더여야 합니다. 기존 결과가 있으면 덮어쓰지 않고 종료합니다. 재실행할 때는 기존 결과를 보존하고 빈 출력 경로를 지정합니다. `--previous`에는 완료된 이전 실행 폴더를 지정합니다.

검토 서버를 실행한 뒤 [단계별 검증](http://127.0.0.1:8765/pipeline)과 [관계 그래프](http://127.0.0.1:8765/pipeline/graph)를 확인할 수 있습니다. 이 화면은 저장된 실행 결과를 읽으며, 파이프라인 결과를 편집하는 기능은 포함하지 않습니다.

### 4. 저장된 카탈로그 분석 결과 보기

별도 터미널에서 **저장소 루트**를 기준으로 정적 파일 서버를 실행합니다.

```sh
python3 -m http.server 8000 --bind 127.0.0.1
```

- [전체 카탈로그 검토 화면](http://127.0.0.1:8000/poc-catalog-analysis/review/full/)
- [샘플 검토 화면](http://127.0.0.1:8000/poc-catalog-analysis/review/)
- [전체 분석 요약](poc-catalog-analysis/review/full/summary.md)

정적 검토 화면의 판정은 `review.csv`로 관리합니다. SQLite에 판정을 저장하는 산업 지식 검토 도구와는 별도입니다.

## 카탈로그 분석을 다시 실행하려면

저장된 결과를 조회하는 과정과 달리, 이미지 전처리와 카탈로그 재분석에는 **Pillow**가 필요합니다. API를 호출하는 명령에는 `UPSTAGE_API_KEY`와 `OPENAI_API_KEY` 중 해당 처리에 필요한 환경 변수를 설정해야 합니다. `.env` 파일을 자동으로 읽는 기능은 없습니다.

| 파일 | 용도와 명령 |
| --- | --- |
| `review_pipeline.py` | 샘플 준비(`prepare`), 보고서 갱신(`report`, `summary`), API 처리(`run`) |
| `review_full.py` | 전체 준비(`prepare`), 보고서 갱신(`report`), 문서 인식(`parse`), 업체별 구조화(`structure`), 통합 처리(`run`) |

`poc-catalog-analysis/`에서 각 스크립트의 `--help`로 옵션을 확인할 수 있습니다. API 처리 명령에는 `--budget-usd`가 필요하며 외부 API 사용 비용이 발생합니다. 코드의 비용 계산 기준과 모델 설정은 `review_api.py`에 정의되어 있습니다.

카탈로그 API 처리 코드는 `fcntl`을 사용하므로 macOS/Linux 환경을 전제로 합니다. `review_local_ocr.swift`는 macOS의 Vision 프레임워크를 사용합니다.

## 테스트

산업 지식 도구의 테스트는 표준 라이브러리 `unittest`로 실행합니다. 일부 웹 검증 테스트가 `local/pipeline/food`와 `local/pipeline/supplies`의 실제 결과를 읽으므로, 먼저 위의 두 파이프라인 실행을 완료해야 합니다.

```sh
# poc-industry-knowledge/에서 실행
python3 -B -W error::ResourceWarning -m unittest discover -s tests -v
```

검증 범위에는 카탈로그 인용 대조, 공개 근거 검증, 산업 지식 연결, 검토 판정 저장, 단계별 실행과 기존 결과 보존, 웹 화면과 관계 그래프가 포함됩니다.

## 현재 한계와 데이터 관리

- 추출 사실, 공개 자료의 주장, AI가 만든 협업 가설과 사람의 검토 상태를 구분해 표시합니다. 업계의 일반적인 수요나 협업 가능성이 개별 업체의 현재 의사를 증명하지는 않습니다.
- 저장된 카탈로그 분석에는 미검토 항목과 출처 연결 오류가 남아 있습니다. 자동 감사 통과가 추출 정확도, 가설의 유용성, 실제 매칭 성과를 보장하지는 않습니다.
- 현재 검증 대상은 펫 산업입니다. 다른 산업으로의 확장성과 실제 비즈니스 성과는 후속 검증이 필요합니다.
- 검토 서버는 `127.0.0.1`에서 한 명이 로컬로 사용하는 도구입니다.
- 카탈로그 원본·페이지·근거 이미지와 저장된 분석 데이터는 저장소에 포함됩니다. `poc-industry-knowledge/local/`, `.env`, 인증키와 런타임 캐시는 `.gitignore`로 제외됩니다. 새로 내려받은 환경에서는 DB와 파이프라인 결과를 직접 생성해야 합니다.

## 관련 문서

- [개발 요구사항과 현재 상태](docs/REQUIREMENTS.md)
- [카탈로그 분석 PoC](poc-catalog-analysis/README.md)
- [산업 지식 연결 PoC](poc-industry-knowledge/README.md)
- [공개 자료 조사 기준](poc-industry-knowledge/research.md)
- [산업 지식 설계](poc-industry-knowledge/docs/features/2026-12-13-pet-industry-knowledge/02-spec.md)
- [파이프라인과 시각화 설계](poc-industry-knowledge/docs/features/2026-12-14-industry-knowledge-pipeline/02-spec.md)
