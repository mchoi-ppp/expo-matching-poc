# 설계 문서 규칙

이 폴더는 코드와 함께 관리하는 설계 문서의 원본입니다. 설계 문서는 모두 draw.io 파일(`.drawio`) 하나로 만듭니다. 별도의 Markdown·SVG는 두지 않습니다.

## 위치

- 이 폴더(`docs/design/`): 설계 규칙과, 두 PoC 사이에 걸치는 문서만 둡니다.
- 각 PoC의 설계 문서: `<PoC 폴더>/docs/design/`에 둡니다. 동기화 검사는 이 폴더들을 모두 봅니다.

## 문서 목록

| 문서 | C4 단계 | 내용 |
|---|---|---|
| [catalog-output-contract.drawio](catalog-output-contract.drawio) | 3. Component | 카탈로그 산출물(`data.js`, 근거 이미지)의 생산자·소비자 계약 (두 PoC에 걸침) |
| [catalog-analysis.drawio](../../poc-catalog-analysis/docs/design/catalog-analysis.drawio) | 2. Container | poc-catalog-analysis 구성도와 논리 흐름 (구성요소 문서로 이어짐) |
| [review-pipeline.drawio](../../poc-catalog-analysis/docs/design/components/review-pipeline.drawio) | 3. Component | 공용 검증과 샘플 검토 |
| [review-api.drawio](../../poc-catalog-analysis/docs/design/components/review-api.drawio) | 3. Component | API 호출, 비용 장부, 예산 |
| [review-full.drawio](../../poc-catalog-analysis/docs/design/components/review-full.drawio) | 3. Component | 전체 이미지 준비·보고서·명령, 방향 판독 |
| [review-group-api.drawio](../../poc-catalog-analysis/docs/design/components/review-group-api.drawio) | 3. Component | 업체 그룹 구조화 |
| [grouping-rules.drawio](../../poc-catalog-analysis/docs/design/components/grouping-rules.drawio) | 3. Component | 업체 귀속 규칙 |
| [storage-format.drawio](../../poc-catalog-analysis/docs/design/components/storage-format.drawio) | 3. Component | 폴더와 파일 형식 |
| [poc-industry-knowledge/docs/design/overview.drawio](../../poc-industry-knowledge/docs/design/overview.drawio) | 1. Context | 시스템, 사용자, 외부 서비스 |
| [poc-industry-knowledge/docs/design/containers.drawio](../../poc-industry-knowledge/docs/design/containers.drawio) | 2. Container | 실행 단위와 데이터 흐름 |
| [cloud-review.drawio](../../poc-industry-knowledge/docs/design/components/cloud-review.drawio) | 3. Component | 검토 화면을 Cloudflare에서 돌리는 어댑터 |
| [gateway.drawio](../../poc-industry-knowledge/docs/design/components/gateway.drawio) | 3. Component | 공개 진입점과 경로 분기 |
| [cloudflare-deploy.drawio](../../poc-industry-knowledge/docs/design/components/cloudflare-deploy.drawio) | 3. Component | 번들 생성과 배포 |

## 문서 형식

각 `.drawio` 파일은 다음 페이지로 구성합니다.

- **다이어그램 페이지**(1개 이상): 모든 박스에 이름과 짧은 설명을 둡니다.
  - 판단·처리 흐름은 4컬럼입니다. 왼쪽부터 개요(가장 큰 단위의 설명), 입력, 전체 과정, 출력입니다. 판단은 육각형이고, "아니오" 분기는 오른쪽 출력(오류)으로 이어집니다.
  - 구성도는 영역별로 묶은 격자, 호출 순서는 시퀀스, 폴더·파일은 트리, 산출물 계약은 생산자→파일→소비자 배치를 씁니다.
- **상세 페이지**(마지막): 표, 목록, 설계 결정, 확인이 필요한 점처럼 도형으로 그리기 어려운 내용을 둡니다.

## 동기화 메타데이터

동기화 정보는 첫 페이지의 "동기화 메타데이터" 도형(id `meta`)의 속성에 있습니다. draw.io에서 도형을 선택하고 Ctrl+M(속성 편집)으로 봅니다.

| 속성 | 내용 |
|---|---|
| `doc_title` | 문서 제목 |
| `covers` | 이 문서가 설명하는 코드 파일. 레포 루트 기준 경로를 줄바꿈으로 구분합니다. |
| `reviewed_hash` | `covers` 파일 내용의 지문. 직접 쓰지 말고 `--stamp`로 기록합니다. |

draw.io 앱에서 저장할 때 파일 압축을 켜지 마세요(파일 > 속성 > 압축 해제). 압축하면 검사는 읽을 수 있지만 `--stamp`가 쓰지 못합니다.

## 동기화 절차

1. 코드를 수정하면 Claude Code hook이 관련 문서를 알려줍니다.
2. 문서를 코드에 맞게 고칩니다.
3. 검토가 끝나면 지문을 기록합니다.

```bash
python3 scripts/check_design_docs.py                       # 전체 상태 확인
python3 scripts/check_design_docs.py --stamp poc-industry-knowledge/docs/design/components/gateway.drawio
```

지문을 기록하지 않으면 다음 확인 때도 경고가 계속 남습니다. 이 검사는 **문서를 함께 고쳤는지**를 확인하며, 문서 내용이 코드와 정확히 맞는지는 사람이 검토해야 합니다.

## 작성 원칙

- 코드에 없는 것은 쓰지 않습니다. 계획이나 바람은 `<PoC 폴더>/docs/features/<기능>/`의 spec과 plan에 씁니다.
- 문서를 고칠 때는 draw.io 앱으로 `.drawio`를 직접 엽니다(`brew install --cask drawio`). 한 번 쓰고 끝나는 PNG·SVG 내보내기는 커밋하지 않습니다.
- 코드에 없는 내용을 상세 페이지에 쓰지 않습니다.
- 다이어그램의 요소 이름은 실제 파일명이나 클래스명과 같게 씁니다.
- 읽기용 HTML은 `python3 scripts/build_design_site.py`로 `<PoC 폴더>/docs/site/index.html`에 만듭니다. 커밋하지 않습니다(`.gitignore`의 `**/docs/site/`).
