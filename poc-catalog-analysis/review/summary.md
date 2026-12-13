# 샘플 검토 요약

- Standard 파싱 응답 11/11페이지
- 업체 구조화 응답 10/10장

## 자동 검사

- 샘플 10/10장 · 통과
- 원본·전처리 파일 해시 · 통과
- 좌표 변환 왕복 · 통과
- 평가 CSV 필수 행과 판정값 · 통과 (113행)
- Standard OCR·출처 연결 점검 · 11페이지 검사 · 출처 연결 오류 9건

## 사람의 평가

| 검토 유형 | 판정 집계 |
| --- | --- |
| 이미지 전체 | 미검토 10건 · 정확 0건 · 오류 0건 · 판단불가 0건 |
| 사실 추출 | 미검토 97건 · 정확 0건 · 오류 0건 · 판단불가 0건 |
| 협업 가설 | 미검토 6건 · 유용 0건 · 보완필요 0건 · 근거부족 0건 |
| 누락 | 미검토 0건 · 정확 0건 · 오류 0건 · 판단불가 0건 |
| Enhanced 비교 | 미검토 0건 · 개선 0건 · 동일 0건 · 악화 0건 · 판단불가 0건 |

- 평가 기록 0/113행 · 이미지 전체 검토 0/10장
- 판정 `판단불가`는 평가한 항목 수에 포함합니다.
- 미검토 113행 · 구조화 결과 생성 대기 0장
- 회전·분할 좌표 사전 확인 2장, 3개 문구. 전처리 이미지 픽셀에서 측정한 문구 영역을 원본과 전처리 화면에서 대조했습니다.
- 실제 Upstage 근거 위치도 Chrome에서 원본·전처리 화면의 테두리와 대조했습니다.
  - `standard/img-01/p1/2` · 회전 90° · Routine Treat Ingredients · 양쪽 화면에서 일치
  - `standard/img-07/p1/2` · 분할 왼쪽 p1 · 디니어 D.NEAR · 양쪽 화면에서 일치
  - `standard/img-07/p2/1` · 분할 오른쪽 p2 · 럴퍼즈 Lullpaws · 양쪽 화면에서 일치

## 로컬 동작 확인

- Chrome에서 `file://`로 열어 10장 목록, 확대·이동, 원본과 전처리 이미지의 근거 테두리를 확인했습니다.
- 임시 API 응답으로 복수 업체, 페이지별 근거 이동, 파싱 모드 전환, 평가 CSV 수정과 요약 갱신을 확인했습니다.

## Standard 오류와 Enhanced 비교

우선 비교 후보 2장. Upstage 추가 $0.06, OpenAI 재구조화 한도 $0.147, 합계 추가 한도 $0.207입니다(세금 별도).

- **PENGINEER_2.jpg** · 원본의 제품 목록·가격표·사이즈표가 한 요소(`standard/img-04/p1/7`)에 합쳐졌고 가격표의 ‘어부바 4’가 한 행에서 ‘여부바 4’로 인식됐습니다. 비교 시 제품명 일치와 제품·사이즈·가격의 행 연결, 근거 영역이 어느 표를 가리키는지 확인합니다.
- **PET FAIR ASIA_2.jpg** · 원본 오른쪽 하단 부스 표의 행과 값은 Standard 요소 5·6에 텍스트로 담기지 않았고, 연락 담당자 ‘Cathy Li’는 요소 9에서 ‘Cathy 니’로 인식됐습니다. 비교 시 원본에서 판독 가능한 표 셀과 담당자 이름의 일치, 연결된 근거 영역을 확인합니다.

아래는 모델이 제기한 검토 후보와 프로그램이 발견한 출처 연결 문제입니다. OCR 오류 여부는 원본과 대조해 판정합니다.

- **CROFF_2.jpg** · Enhanced 재파싱 $0.03, OpenAI 별도
  - 자동 · 구조·읽기 순서 오류 · 브로셔가 3단 구성으로 보이며, 본문과 브랜드/회사 정보가 좌우 및 하단에 분산되어 있어 요소 순서를 그대로 읽으면 문맥이 분절될 수 있음.
  - 자동 · 업체 귀속 오류 · 법무법인 보근, 채석현 대표, 악어 삼촌은 회사/브랜드/인물 관계가 섞여 등장하므로 업체 사실로 혼동하지 않도록 주의 필요.
- **LEFU_4.jpg** · Enhanced 재파싱 $0.03, OpenAI 별도
  - 자동 · 누락 · 업체명/법인명, 연락처, 제품 설명 외의 사업자 정보가 문서에 기재되어 있지 않음.
  - 자동 · 인식 오류 · 페이지 내 일부 제품명과 번호가 OCR에서 줄바꿈/순서가 섞여 인식됨. 예: p1/28의 '无添加鸭肉薄竖切条 5'.
  - 자동 · 출처 연결 오류 · 乐夫 · 반려동물 간식 유통사/수입사 가설의 근거 사실 누락
- **PENGINEER_2.jpg** · Enhanced 재파싱 $0.03, OpenAI 별도
  - 자동 · 출처 연결 오류 · 요소 또는 인용문 검증 실패 · standard/img-04/p1/7
  - 자동 · 출처 연결 오류 · 어부바 · 제품·서비스의 값 또는 인용 근거 확인 필요
  - 자동 · 출처 연결 오류 · 어부바 · 제공 역량의 값 또는 인용 근거 확인 필요
- **PET FAIR ASIA_2.jpg** · Enhanced 재파싱 $0.03, OpenAI 별도
  - 자동 · 누락 · 부스 가격표와 일부 안내 표는 이미지로만 제공되어 텍스트 판독이 어려워 세부 가격/조건을 확정하지 못했습니다. (p1, 이미지 영역)
  - 자동 · 인식 오류 · 연락처 이미지에서 이름이 'Cathy 니'로 인식되었으나, 이미지상 실제 표기는 Cathy Li로 보입니다. 다만 본 답변에서는 인쇄 텍스트 기반으로 Cathy Li로 정규화했습니다. (p1, 연락처 영역)
- **PlaqueOff_2.jpg** · Enhanced 재파싱 $0.03, OpenAI 별도
  - 자동 · 누락 · 업체 연락처, 주소, 사업자 정보는 문서에 인쇄되어 있지 않아 확인할 수 없습니다.
  - 자동 · 업체 귀속 오류 · 논문 인용의 저자/학술지 정보는 Swedencare의 법인 정보가 아니라 제품 근거 자료로만 해석해야 합니다.
- **경기도 펫산업_7.jpg** · Enhanced 재파싱 $0.06, OpenAI 별도
  - 자동 · 출처 연결 오류 · 요소 또는 인용문 검증 실패 · standard/img-07/p2/7
  - 자동 · 출처 연결 오류 · Lullpaws · 제품·서비스의 값 또는 인용 근거 확인 필요
  - 자동 · 출처 연결 오류 · Lullpaws · 반려동물 추모/기념 상품 유통사 가설의 근거 사실 누락
- **미니 어덜트 멸치.jpg** · Enhanced 재파싱 $0.03, OpenAI 별도
  - 자동 · 인식 오류 · 상단 슬로건이 OCR에서 "FELD THE"로 인식되었으나 이미지상 "FEED THE"로 보임. ref: standard/img-08/p1/2
  - 자동 · 인식 오류 · 제품명 일부가 OCR에서 "미니 어덜트 멸치"로 보이나 이미지와 문맥상 동일하나 세부 표기 확인이 필요함. ref: standard/img-08/p1/4
  - 자동 · 출처 연결 오류 · 요소 또는 인용문 검증 실패 · standard/img-08/p1/25
  - 자동 · 출처 연결 오류 · Monge & C. S. p.a. Inc. · 제공 역량의 값 또는 인용 근거 확인 필요

Standard 오류가 자동으로 발견되지 않아도 수동 검토에서 문제를 찾으면 이미지 전체 행이나 누락 행에 유형과 원문 위치를 적습니다.
Enhanced 비교는 같은 페이지, 같은 위치의 문구를 골라 일치한 구절 수, 올바르게 묶이거나 정렬된 요소 수, 올바른 근거 링크 수를 각각 기록합니다.

## 비용과 요청 설정

- 응답 사용량 기준 · Upstage Standard $0.1100 / Enhanced $0.0000 / OpenAI $0.1127 (세금 별도)
- 사용량 미확인 요청 예약액 $0.0100. 최종 청구 내역은 각 서비스에서 확인합니다.
- Standard 11페이지 정가 $0.11. Enhanced 재파싱은 1페이지 $0.03, 2페이지 $0.06이며 OpenAI 재구조화는 별도입니다.
- Upstage `document-parse-260930`, `mode=standard`, `ocr=force`, `coordinates=true`, `output_formats=["text","html","markdown"]`. 업로드한 각 JPEG의 좌상단을 기준으로 정규화한 좌표를 사용합니다.
- OpenAI `gpt-5.4-mini-2026-03-17`, Responses API, `detail=high`, `store=false`, `service_tier=default`, `reasoning.effort=low`, `max_output_tokens=8000`, JSON Schema strict. 정가 입력/캐시/출력은 100만 토큰당 $0.75/$0.075/$4.50입니다.
- 실행 시 요청 옵션과 각 이미지 해시, 서비스 응답의 모델·사용량·본문은 `assets/raw/`에 기록됩니다.
- 공식 문서 확인일 2026-12-05. [Upstage API 및 응답](https://console.upstage.ai/api/parse/document-parsing) · [좌표 기준](https://console.upstage.ai/docs/capabilities/parse/understanding-output#four-decimal-format-coordinates) · [Upstage 요금](https://www.upstage.ai/pricing/api) · [OpenAI 모델·요금](https://developers.openai.com/api/docs/models/gpt-5.4-mini) · [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create).
- 2026-12-05 사용자 승인 범위는 Standard 샘플 10장과 OpenAI 구조화, 위 모델 버전, 합산 $1.00(세금 별도)입니다. 이 작업 환경에서는 두 API 키를 설정한 뒤 `/opt/anaconda3/bin/python review_pipeline.py run --budget-usd 1.00`을 실행합니다.
- Enhanced 비교는 대상과 비용을 승인한 뒤 `run --budget-usd <누적상한> --enhanced <image_id>`로 실행합니다. 누적상한에는 이미 사용한 Standard·OpenAI 비용을 포함합니다.

## 검토 파일 사용법

1. `index.html`을 브라우저에서 엽니다. 전체 이미지를 읽으며 업체와 브랜드·제품 관계, 사업 정보·역량·니즈·연락처 누락, 업체 간 혼입, 페이지 순서를 점검합니다.
2. 항목별 근거를 눌러 원문 일치, 값의 뒷받침 여부, 업체 귀속과 해석을 확인합니다. 협업 가설의 근거 정확성, 파트너 유형·방식의 연결, 구체성, 확인 질문을 각각 검토합니다.
3. `review.csv`의 `verdict`, `corrected_value`, `reviewer_note`를 수정합니다. 누락은 `item_type=omission`으로 새 행을 추가합니다. `company_id`는 업체를 모를 때 비워두고, `evidence_reference`에 페이지와 원본 위치 또는 요소 참조를 적습니다.

아래 행은 CSV 작성 예시입니다. 따옴표 안 원문과 위치를 실제 검토 내용으로 바꾸고 ID를 고유하게 지정합니다.

```csv
img-07/omission/m01,img-07,,omission,m01,,"p2 상단 오른쪽",오류,"누락된 원문 문구","누락 유형과 주변 맥락"
```

사실·전체 이미지·누락은 `미검토`, `정확`, `오류`, `판단불가`를 사용합니다. 가설은 `미검토`, `유용`, `보완필요`, `근거부족`을 사용합니다.

```sh
python3 review_pipeline.py summary
```

샘플 재생성과 API 실행 명령은 `python3 review_pipeline.py --help`에서 확인할 수 있습니다. 이미지 전처리와 근거 미리보기 생성에는 Python Pillow가 필요합니다.
