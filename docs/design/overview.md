---
title: 시스템 컨텍스트
covers:
  - poc-industry-knowledge/gateway.mjs
  - poc-industry-knowledge/cloud_review.py
  - poc-industry-knowledge/cloudflare.py
  - poc-industry-knowledge/build_cloudflare.py
  - poc-industry-knowledge/deploy_cloudflare.py
reviewed_hash: f13f192069e7ae47
---

# 시스템 컨텍스트 (C4 1단계)

산업 지식 검토 시스템은 로컬에서 만든 검토 자료를 Cloudflare에 올려, 승인된 사용자가 웹에서 검토하게 합니다.

## 사람과 외부 시스템

```mermaid
flowchart LR
    reviewer["검토자<br/>(Cloudflare Access 로그인)"]
    operator["운영자<br/>(로컬에서 배포)"]
    system["산업 지식 검토 시스템"]
    access["Cloudflare Access<br/>로그인과 JWT 발급"]
    cfapi["Cloudflare API<br/>Worker 업로드와 설정"]
    catalog["기존 카탈로그 페이지<br/>(정적 자산)"]

    reviewer -->|"/industry 검토 화면"| system
    reviewer -->|"기존 페이지"| catalog
    operator -->|"deploy_cloudflare.py"| cfapi
    cfapi -->|"Worker 배포"| system
    reviewer -. "로그인" .-> access
    access -. "Cf-Access-Jwt-Assertion 헤더" .-> system
```

## 책임

- **검토 시스템**: 검토 화면을 제공하고, 검토 결과를 SQLite에 저장합니다.
- **기존 카탈로그**: 정적 자산으로 그대로 제공합니다. 배포가 이 경로를 바꾸지 않습니다.
- **Cloudflare Access**: 검토자의 신원을 확인합니다. 검토 시스템은 이 헤더를 전제로 합니다.

## 관련 문서

- 실행 단위: [containers.md](containers.md)
