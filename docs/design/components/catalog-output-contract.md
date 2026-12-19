---
title: 카탈로그 산출물 계약
covers:
  - poc-catalog-analysis/review_full.py
  - poc-catalog-analysis/review_group_api.py
  - poc-catalog-analysis/review_pipeline.py
  - poc-industry-knowledge/catalog.py
  - poc-industry-knowledge/web.py
  - poc-industry-knowledge/build_cloudflare.py
reviewed_hash: a4bcfda8132692fd
---

# 카탈로그 산출물 계약

`poc-catalog-analysis`(생산자)가 쓰는 파일을 `poc-industry-knowledge`(소비자)가 읽습니다. 한쪽을 바꾸면 다른 쪽이 조용히 깨질 수 있어, 서로가 기대하는 모양을 여기에 적습니다. 이 문서는 생산자와 소비자의 코드를 모두 `covers`에 둡니다. 어느 쪽을 고쳐도 경고가 나옵니다.

## 계약 대상

| 경로 (`poc-catalog-analysis/review/full/` 기준) | 생산자 | 소비자 |
|---|---|---|
| `assets/data.js` | `review_full.report` | `catalog.read_catalog`, `pipeline.py`, `app.py`, `pipeline_web.py`, `cloudflare.py`가 경로를 지정 |
| `assets/evidence/<20자리 hex>.jpg` | `review_pipeline.add_preview` | `web._crop_file`, `build_cloudflare.build`(번들에 포함) |

소비자는 `data.js`의 경로를 `pipeline.py`(`_CATALOG`), `app.py`(`_CATALOG`), `pipeline_web.py`(`LEGACY`), `cloudflare.py`(`_CROPS`, `LEGACY`)에 각각 따로 적어 두었습니다. 경로를 바꾸면 이 파일들도 함께 바꿔야 합니다.

## `data.js`의 모양

파일은 JavaScript 할당 두 개로 이루어지며, 순서와 형태가 고정입니다.

```
window.REVIEW_IMAGES = [ ... ];
window.REVIEW_GROUPS = [ ... ];
```

소비자(`catalog._read_assignments`)는 JavaScript를 실행하지 않고, 정규식으로 이 두 할당을 찾아 JSON으로 읽습니다. 다음은 모두 오류입니다.

- 두 할당 외의 내용이 뒤따름, 순서가 바뀌거나 한쪽이 없음
- 값이 JSON 배열이 아님, 세미콜론이 없음
- `NaN`, `Infinity` 같은 JSON이 아닌 상수
- 같은 그룹 ID가 두 번 나옴, 같은 `(그룹 ID, 사실 ID)`가 두 번 나옴

생산자는 이를 `b'window.REVIEW_IMAGES = ' + json_bytes(images) + b';\nwindow.REVIEW_GROUPS = ' + json_bytes(groups) + b';\n'`로 씁니다. `json_bytes`는 `ensure_ascii=False`, `indent=2`입니다.

### `REVIEW_IMAGES` 항목 (소비자가 읽는 필드)

| 필드 | 내용 |
|---|---|
| `id` | 이미지 ID. `img-` 뒤에 파일명 해시 12자리 |
| `modes.standard.pages[]` | 페이지 보고서. `id`, `path`, `width`, `height`, `sha256`, `parsed`, `text`, `structure[]` 등 |
| `modes.standard.pages[].structure[]` | 파싱 요소. `ref`, `image_id`, `page_id`, `text`, `category`, `location`, `element_id` |

생산자는 이 밖에 `filename`, `series`, `order`, `thumbnail`, `original`, `orientation_status`, `reused`, `memberships`, `coordinate_checks`를 씁니다. 소비자 코드는 읽지 않습니다.

소비자는 `structure[]` 요소 중 `image_id`와 `page_id`가 부모 이미지·페이지와 같은 것만 인용 검증에 씁니다. `category`가 `table`이고 `text`에 `<table`이 있으면 태그를 제거한 글자로 비교합니다.

### `REVIEW_GROUPS` 항목

| 필드 | 내용 |
|---|---|
| `id` | 그룹 ID. `co-` 뒤에 정규화한 업체명 해시 12자리. 고유해야 함 |
| `name`, `aliases`, `image_ids` | 업체명, 파일 계열 이름, 소속 이미지 |
| `status` | `확정`, `검토 필요`, `후보` |
| `memberships[]` | 이미지·페이지별 귀속 행. 아래 참고 |
| `result` | `status`가 `확정`인 그룹에만 있음 |
| `result.companies[]` | 업체 하나. `id`, `name`, `facts[]`, `hypotheses[]` |
| `result.openai`, `issues`, `attempted`, `processed` | 구조화 응답의 모델·경로와 처리 상태 |

`memberships[]` 행은 `image_id`, `filename`, `page_id`, `company_id`, `company_name`, `role`, `status`, `evidence_reference`, `reviewer_note`입니다. 소비자는 `role`이 `참가업체`인 행이 있으면 그룹의 `participant_label`을 참으로 둡니다. `role`이 `문서에 표시된 관련 업체`인 행은 그 행의 `evidence_reference`와 같은 요소만 근거로 인정합니다. `role` 값은 `참가업체`, `주요 업체/브랜드`, `제품/브랜드 관련`, `문서에 표시된 관련 업체`, `공용 자료`입니다.

`facts[]`는 `id`(`f1`, `f2`, ... 또는 `missing-N`), `field`, `value`, `status`, `reason`, `candidate`, `evidence[]`입니다. `field`는 `업체명`, `브랜드명`, `사업 정보`, `연락처`, `제품·서비스`, `제공 역량`, `명시된 니즈` 중 하나입니다. `status`는 `확인`, `미기재`, `판독 불가`, `해석 불확실`입니다.

`evidence[]`는 `ref`, `image_id`, `page_id`, `category`, `api_page`, `element_id`, `location`, `quote`, `preview`입니다. `ref`는 `standard/<이미지 ID>/<페이지 ID>/<요소 ID>` 형식이고, 소비자가 `structure[].ref`와 맞춰 봅니다.

`hypotheses[]`는 `partner`, `plan`, `facts[]`(연결된 사실), `reason`, `uncertainty`, `questions`, `unlinked`(연결하지 못한 사실 수)입니다. 소비자는 `facts`가 비면 `missing`, `unlinked`가 0이 아니면 `partial`, 그 외는 `complete`로 분류합니다.

## 근거 이미지 이름 규칙

`evidence[].preview`는 `assets/evidence/<이름>.jpg`이고, 이름은 `sha256(ref)`의 앞 20자리 hex입니다. 소비자(`web._crop_name`)는 같은 식으로 이름을 다시 계산해 `preview`와 일치할 때만 그 파일을 내줍니다. `_crop_file`은 이름이 `[a-f0-9]{20}.jpg` 형식이고, 어떤 사실의 근거 하나가 가리키는 이름이어야 하며, 심볼릭 링크가 아닌 일반 파일일 때만 응답합니다. 해시 길이나 입력(`ref`)을 바꾸면 모든 근거 이미지가 사라집니다.

## 소비자가 의존하는 불변 조건

- `data.js`는 한 번의 `report`로 통째로 다시 쓰입니다. 일부만 갱신하지 않습니다.
- 인용문 `quote`는 공백을 뺀 NFC 정규화 글자로 해당 요소 `text`에 포함돼야 합니다. 생산자의 `evidence`(`review_pipeline.py`)와 소비자의 `_check_citation`(`catalog.py`)이 같은 방식으로 비교합니다. 한쪽의 정규화를 바꾸면 반대쪽에서 근거가 `mismatch`가 됩니다.
- `result.companies[].facts[]`의 사실 ID는 그룹 안에서 고유해야 합니다.
- 파이프라인 1단계 결과에는 `data.js`의 SHA-256이 기록됩니다. `pipeline_web.py`의 `ancestor_catalog`는 그 값이 현재 파일의 해시와 같을 때만 `data.js`를 읽고, 다르면 빈 카탈로그(`groups`, `facts`가 비어 있음)를 돌려줍니다. `data.js`를 다시 만들면 파이프라인 1단계도 다시 실행해야 근거가 이어집니다.

## 계약을 바꿀 때

1. 생산자와 소비자를 한 변경으로 함께 고칩니다.
2. 이 문서의 해당 표를 먼저 고칩니다.
3. `python3 scripts/check_design_docs.py`로 경고를 확인하고, 검토 후 `--stamp`합니다.

## 확인이 필요한 점

- 위 내용은 생산자와 소비자의 코드를 읽어 적었고, 두 쪽을 연결하는 테스트는 없습니다. `data.js`는 약 12.5MB입니다.
- 소비자 중 `pipeline.py`, `app.py`, `pipeline_web.py`, `cloudflare.py`는 경로 상수만 이 계약과 관련돼 있어 `covers`에 넣지 않았습니다. 경로를 바꾸면 직접 찾아 고쳐야 합니다.
