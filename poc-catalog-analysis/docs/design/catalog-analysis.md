---
title: 카탈로그 분석 (poc-catalog-analysis)
covers:
  - poc-catalog-analysis/review_pipeline.py
  - poc-catalog-analysis/review_api.py
  - poc-catalog-analysis/review_full.py
  - poc-catalog-analysis/review_group_api.py
  - poc-catalog-analysis/review_local_ocr.swift
reviewed_hash: e11c2afccd808f47
---

# 카탈로그 분석 (C4 2단계)

`poc-catalog-analysis`는 `data/`의 스캔 이미지(JPEG 261장)를 읽어 업체별 사실과 근거를 뽑고, 사람이 검토할 정적 화면(`review/full/`)을 만듭니다. 산업 지식 쪽(`poc-industry-knowledge`)은 이 결과를 입력으로 읽습니다. 그 경계는 [components/catalog-output-contract.md](../../../docs/design/catalog-output-contract.md)에 따로 적습니다.

## 실행 단위

모두 로컬에서 실행하는 Python 스크립트이고, 서버나 배포 단위는 없습니다.

| 파일 | 역할 | 외부 호출 |
|---|---|---|
| `review_pipeline.py` | 10장 샘플 검토. 공용 함수(`atomic_write`, `collect_parse`, `evidence`, `add_preview`)와 상수(`FIELDS`, `CSV_FIELDS`, `VERDICTS`)의 원본 | 없음 |
| `review_api.py` | Upstage 파싱과 OpenAI 구조화 요청, 비용 장부(`cost_totals`), 예산 확보 | Upstage, OpenAI |
| `review_full.py` | 261장 전체 준비, 업체 귀속(`grouping.csv`), 보고서 생성 | `parse`, `structure`, `run` 명령일 때만 |
| `review_group_api.py` | 확정된 업체 그룹마다 OpenAI 구조화 요청, 결과를 근거와 대조 | OpenAI |
| `review_local_ocr.swift` | macOS Vision으로 이미지 방향 후보를 읽어 JSON 줄로 출력 | 없음 (로컬) |

## 데이터 흐름

```mermaid
flowchart LR
    data["data/*.jpg<br/>(261장)"]
    swift["review_local_ocr.swift"]
    full["review_full.py<br/>prepare · parse · structure · report"]
    api["review_api.py"]
    group["review_group_api.py"]
    sample["review_pipeline.py<br/>(공용 함수)"]
    upstage["Upstage<br/>document-digitization"]
    openai["OpenAI<br/>Responses API"]
    out["review/full/<br/>data.js · evidence · CSV · summary.md"]

    data --> swift
    swift -->|"--ocr 파일"| full
    data --> full
    full --> api
    full --> group
    group --> api
    api --> sample
    group --> sample
    full --> sample
    api -->|"페이지 이미지"| upstage
    api -->|"요소 + 이미지"| openai
    full -->|"report"| out
```

단계는 이 순서입니다. 뒤 단계는 앞 단계의 파일을 읽으므로 각 단계를 따로 다시 실행할 수 있습니다.

1. `prepare [--ocr 파일]`: 원본을 `assets/images/<이미지 ID>/`에 연결하거나 복사하고, 회전·분할·축소한 페이지 이미지(`p1.jpg`, `p2.jpg`)와 `manifest.json`, `local-ocr.json`을 씁니다. 마지막에 `report`를 이어서 실행합니다.
2. `parse --budget-usd N`: 페이지마다 Upstage에 보내 `assets/raw/standard/<이미지 ID>/<페이지 ID>/`에 요청과 응답을 저장합니다.
3. `structure --budget-usd N`: `grouping.csv`로 확정된 업체 그룹마다 OpenAI에 보내 `assets/raw/standard/<그룹 ID>/<revision>-full/`에 저장하고, 그룹별 마커를 `assets/group-results/<그룹 ID>.json`에 둡니다.
4. `run`은 2와 3을 잇습니다. `report`는 저장된 응답만으로 화면과 CSV를 다시 만들며 API를 호출하지 않습니다.

## 설계 결정

- **응답은 파일이 원본입니다.** 요청 옵션(`request.json`), HTTP 상태(`http.json`), 응답 본문(`response.json`)을 호출 폴더에 그대로 남기고, 보고서는 이 파일만으로 다시 만듭니다. `report`는 언제 다시 실행해도 됩니다.
- **비용 상한은 요청 전에 확보합니다.** `chargeable_post`는 락 안에서 기존 사용량과 예약액에 이번 요청의 최대 비용을 더해 상한을 넘으면 요청하지 않습니다. 응답에 사용량이 없는 요청은 `max_cost_usd`를 예약액으로 계산합니다. `review_full.py`는 `--budget-usd`가 12를 넘으면 거부합니다.
- **응답을 못 받은 요청은 재시도하지 않습니다.** `request.json`만 있고 `response.json`이 없으면 `existing`이 오류를 내고 청구 내역 확인을 요구합니다. 예외는 Upstage가 크레딧 부족(HTTP 403, `api_key_is_not_allowed`)으로 거절한 경우이며, 그 폴더를 `.rejected-<uuid>`로 옮기고 다시 요청합니다.
- **동시 실행을 막습니다.** `assets/raw/.run.lock`에 `flock`을 겁니다.
- **같은 입력이면 다시 부르지 않습니다.** 페이지는 제출한 이미지의 `sha256`이 같으면 기존 응답을 쓰고, 그룹은 입력·지시문·스키마·모델로 만든 `revision`이 같으면 기존 응답을 씁니다. 10장 샘플과 같은 이미지와 옵션이면 `sample_reuse`가 응답을 복사합니다(`reused_from` 기록, 비용 계산에서 제외).
- **모델이 만든 근거를 믿지 않습니다.** `evidence`는 모델이 돌려준 `ref`와 인용문이 실제 파싱 요소의 글자에 들어 있을 때만 근거로 인정합니다. 확인되지 않으면 값을 비우고 `status`를 `해석 불확실`로 바꾸며, 모델이 제안한 값은 `candidate`에 남깁니다.
- **사람의 수정을 보존합니다.** `grouping.csv`와 `review.csv`에서 사람이 고친 행은 `report`를 다시 실행해도 유지합니다. 평가가 있는 행의 대상 값이 바뀌면 덮어쓰지 않고 오류를 냅니다. 마지막 자동 생성 상태는 `assets/grouping-baseline.json`에 둡니다.
- **CSV 수식 주입을 막습니다.** 값이 `=`, `+`, `-`, `@`로 시작하면 앞에 `'`를 붙입니다(`make_row`).
- **좌표는 변환 행렬로 되돌립니다.** 페이지마다 `original_to_page`와 `page_to_original`을 저장하며, 이는 회전·분할·축소를 거친 페이지 이미지의 좌표를 원본 좌표로 되돌리기 위한 것입니다.

## 모델과 요금 상수 (코드에 고정)

- Upstage `document-parse-260930`, `ocr=force`, `coordinates=true`. Standard 페이지당 $0.01, Enhanced 페이지당 $0.03.
- OpenAI `gpt-5.4-mini-2026-03-17`, 입력 100만 토큰당 $0.75, 캐시 $0.075, 출력 $4.50. 요청당 입력 5만 토큰, 출력 8천 토큰을 넘지 않습니다.
- API 키는 환경 변수 `UPSTAGE_API_KEY`, `OPENAI_API_KEY`로만 읽습니다.

## 확인이 필요한 점

- 이 폴더에는 테스트와 `.gitignore` 규칙이 없습니다. 위 동작은 코드를 읽어 적은 것이며 실행으로 확인하지 않았습니다.
- `review_full.py`에 입력이 261장이어야 한다는 값, 시리즈 이름 별칭(`SERIES_BRANDS`, `NAME_ALIASES`), 책자 페이지 분할 규칙이 코드에 고정돼 있습니다. 입력이 바뀌면 코드를 고쳐야 합니다.

## 관련 문서

- 산출물 계약: [components/catalog-output-contract.md](../../../docs/design/catalog-output-contract.md)
- 산업 지식 쪽 구조: [containers.md](../../../poc-industry-knowledge/docs/design/containers.md)
