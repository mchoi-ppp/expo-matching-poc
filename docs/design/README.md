# 설계 문서 규칙

이 폴더는 코드와 함께 관리하는 설계 문서의 원본입니다. 원본은 Markdown이고, HTML은 필요할 때만 만듭니다.

## 위치

- 이 폴더(`docs/design/`): 설계 규칙과, 두 PoC 사이에 걸치는 문서만 둡니다.
- 각 PoC의 설계 문서: `<PoC 폴더>/docs/design/`에 둡니다. 동기화 검사는 이 폴더들을 모두 봅니다.

## 문서 목록

| 문서 | C4 단계 | 내용 |
|---|---|---|
| [catalog-output-contract.md](catalog-output-contract.md) | 3. Component | 카탈로그 산출물(`data.js`, 근거 이미지)의 생산자·소비자 계약 (두 PoC에 걸침) |
| [poc-catalog-analysis/docs/design/catalog-analysis.md](../../poc-catalog-analysis/docs/design/catalog-analysis.md) | 2. Container | 스캔 이미지에서 업체별 검토 자료를 만드는 로컬 스크립트 |
| [poc-industry-knowledge/docs/design/overview.md](../../poc-industry-knowledge/docs/design/overview.md) | 1. Context | 시스템, 사용자, 외부 서비스 |
| [poc-industry-knowledge/docs/design/containers.md](../../poc-industry-knowledge/docs/design/containers.md) | 2. Container | 실행 단위와 데이터 흐름 |
| [cloud-review.md](../../poc-industry-knowledge/docs/design/components/cloud-review.md) | 3. Component | 검토 화면을 Cloudflare에서 돌리는 어댑터 |
| [gateway.md](../../poc-industry-knowledge/docs/design/components/gateway.md) | 3. Component | 공개 진입점과 경로 분기 |
| [cloudflare-deploy.md](../../poc-industry-knowledge/docs/design/components/cloudflare-deploy.md) | 3. Component | 번들 생성과 배포 |

## frontmatter 규칙

모든 설계 문서는 다음 frontmatter를 가집니다.

```yaml
---
title: 문서 제목
covers:
  - poc-industry-knowledge/cloud_review.py
reviewed_hash: <자동 기록>
---
```

- `covers`: 이 문서가 설명하는 코드 파일입니다. 경로는 레포 루트 기준입니다.
- `reviewed_hash`: `covers` 파일 내용의 지문입니다. 직접 쓰지 말고 `--stamp`로 기록합니다.

## 동기화 절차

1. 코드를 수정하면 Claude Code hook이 관련 문서를 알려줍니다.
2. 문서를 코드에 맞게 고칩니다.
3. 검토가 끝나면 지문을 기록합니다.

```bash
python3 scripts/check_design_docs.py                       # 전체 상태 확인
python3 scripts/check_design_docs.py --stamp poc-industry-knowledge/docs/design/components/gateway.md
```

지문을 기록하지 않으면 다음 확인 때도 경고가 계속 남습니다. 이 검사는 **문서를 함께 고쳤는지**를 확인하며, 문서 내용이 코드와 정확히 맞는지는 사람이 검토해야 합니다.

## 작성 원칙

- 코드에 없는 것은 쓰지 않습니다. 계획이나 바람은 `<PoC 폴더>/docs/features/<기능>/`의 spec과 plan에 씁니다.
- 다이어그램은 Mermaid로 문서 안에 씁니다. 별도 파일이나 외부 도구에 두지 않습니다.
- 다이어그램의 요소 이름은 실제 파일명이나 클래스명과 같게 씁니다.
- HTML은 커밋하지 않습니다. `docs/site/`는 `.gitignore`에 있습니다.
