# 카탈로그 분석 PoC

`data/`의 카탈로그 이미지에서 업체 정보와 니즈를 추출하고, `review/`에 원문 근거와 분석 결과를 저장한다.

기존 요약 문서의 명령은 프로젝트 루트에서 `cd poc-catalog-analysis`를 실행한 뒤 사용한다.

- [샘플 검토 화면](review/index.html) · [샘플 분석 요약](review/summary.md)
- [전체 검토 화면](review/full/index.html) · [전체 분석 요약](review/full/summary.md)

## 설계 문서

- [개요와 구성도](docs/design/catalog-analysis.drawio) — 구성요소별 문서와 업체 귀속 규칙, 저장 형식이 여기서 이어진다.
- 산업 지식 쪽이 읽는 산출물의 계약: [catalog-output-contract.drawio](../docs/design/catalog-output-contract.drawio)

## 운영 절차

아래는 코드(`review_full.py`)가 하는 일을 기준으로 적었다. 실제 API 호출로 확인한 절차는 아니다.

### 준비

- `poc-catalog-analysis`에서 실행한다. Pillow가 설치된 Python이 필요하다(코드의 안내는 `/opt/anaconda3/bin/python`).
- API를 부르는 명령에는 환경 변수 `UPSTAGE_API_KEY`(파싱), `OPENAI_API_KEY`(구조화)가 필요하다. 키는 파일에 적지 않는다.
- 입력은 `data/`의 이미지 261장이어야 한다. 개수가 다르면 `prepare`가 중단된다.

### 순서

```sh
# 1. 이미지 방향 후보 판독 (선택, 로컬, macOS). 폴더를 인자로 받아 JSON 줄을 출력한다.
#    (이 호출 방식은 코드의 인자 처리에서 추정한 것이며 실행해 보지 않았다.)
swift review_local_ocr.swift data > local-ocr.jsonl

# 2. 준비. 이미지 전처리와 보고서 생성까지 한다. API는 부르지 않는다.
python review_full.py prepare --ocr local-ocr.jsonl

# 3. Upstage 파싱 (유료). 상한은 0 초과 12 이하 USD.
python review_full.py parse --budget-usd 5

# 4. grouping.csv에서 그룹 상태를 확인하고 필요하면 고친 뒤, OpenAI 구조화 (유료)
python review_full.py structure --budget-usd 12

# 5. 평가 CSV를 고친 뒤 화면과 요약 갱신 (API 호출 없음)
python review_full.py report
```

- `parse`와 `structure`를 한 번에 하려면 `run --budget-usd N`을 쓴다.
- 상한은 이미 쓴 금액까지 포함한 누적 한도다. 상한을 넘길 요청은 보내지 않는다.
- `structure`는 `grouping.csv`에서 상태가 `확정`인 그룹만 처리한다. `후보`나 `검토 필요` 그룹은 CSV의 `status`를 고쳐 `확정`으로 올려야 한다.
- 같은 입력으로 다시 실행하면 기존 응답을 쓰므로 추가 요금이 없다.
- `report`는 언제든 다시 실행해도 된다. 사람이 고친 `grouping.csv`와 `review.csv`의 행은 보존된다.

### 문제가 생겼을 때

| 증상 | 의미와 대응 |
|---|---|
| "먼저 prepare 명령으로 전체 이미지를 준비하세요" | `assets/manifest.json`이 없다. `prepare`부터 실행한다. |
| `Resource temporarily unavailable` 같은 OS 오류 | `assets/raw/.run.lock`을 다른 실행이 잡고 있다(비차단 잠금 실패). 끝나기를 기다린다. |
| "응답 미확인 요청이 있습니다" | 요청은 기록됐지만 응답이 저장되지 않았다. 코드는 이중 청구를 막으려고 자동으로 다시 보내지 않는다. 제공자의 요청·청구 내역을 확인한 뒤 처리 방법을 정한다. |
| "크레딧 부족으로 키 사용 중지" | Upstage가 크레딧 부족(HTTP 403)으로 거절했다. 충전 후 다시 실행하면 거절된 시도를 `*.rejected-*` 폴더로 옮기고 다시 요청한다. |
| "승인 상한 … 확보할 수 없습니다" | 남은 상한으로 이번 요청의 최대 비용을 감당할 수 없다. `--budget-usd`를 올릴지 사람이 판단한다. |
| "파싱을 요청한 페이지와 현재 전처리 파일이 다릅니다" | 기존 응답은 다른 이미지로 받은 것이다. `prepare`를 다시 한 경우 확인이 필요하다. |
| 그룹이 `구조화 검토 필요` | 응답이 업체 하나로 합쳐지지 않았다. 오류 내용은 `assets/group-results/<그룹 ID>.json`의 `error`에 있다. |

### 10장 샘플

`review_pipeline.py`가 같은 형태의 명령(`prepare`, `report`, `summary`, `run --budget-usd N [--enhanced 이미지ID…]`)을 가진다. 결과는 `review/`에 쓰인다.
