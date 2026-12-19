---
title: 컨테이너 구성
covers:
  - poc-industry-knowledge/gateway.mjs
  - poc-industry-knowledge/cloudflare.py
  - poc-industry-knowledge/cloud_review.py
  - poc-industry-knowledge/build_cloudflare.py
  - poc-industry-knowledge/deploy_cloudflare.py
reviewed_hash: 247f804bc6e292b2
---

# 컨테이너 구성 (C4 2단계)

두 개의 Worker로 나뉩니다. 공개 진입점인 **gateway**와 검토 로직인 **poc-industry-knowledge**입니다. 둘은 서비스 바인딩으로 연결됩니다.

## 런타임 구성

```mermaid
flowchart TB
    browser["브라우저"]
    subgraph cf["Cloudflare"]
        gw["gateway Worker<br/>gateway.mjs"]
        assets["정적 자산 (ASSETS)<br/>기존 카탈로그"]
        industry["poc-industry-knowledge Worker<br/>cloudflare.py (Python)"]
        do["ReviewWorkspace<br/>Durable Object (SQLite)"]
    end
    local["로컬 레포<br/>build_cloudflare.py"]
    api["Cloudflare API<br/>deploy_cloudflare.py"]

    browser -->|"모든 요청"| gw
    gw -->|"/industry 이외"| assets
    gw -->|"/industry 와 하위 경로<br/>(Access JWT 필요)"| industry
    industry -->|"REVIEW 바인딩"| do
    do -->|"seed.zip 에서 최초 복원"| assets
    local -->|"번들 생성 (.wrangler/cloud)"| api
    api -->|"업로드 (기존 바인딩 유지)"| gw
```

## 요청 흐름

1. 브라우저가 gateway에 요청합니다.
2. `/industry`가 아니면 정적 자산을 그대로 돌려줍니다.
3. `/industry`이면 호스트 이름을 확인하고 `Cf-Access-Jwt-Assertion` 토큰의 서명, 발급자, 대상, 만료를 직접 검증합니다. 하나라도 어긋나면 403입니다. 서명 키를 가져오지 못하면 503이며 통과시키지 않습니다. 검증 항목은 [components/gateway.md](components/gateway.md)를 봅니다.
4. 통과하면 경로에서 `/industry`를 떼고 `INDUSTRY` 바인딩으로 넘깁니다.
5. 검토 Worker는 `ReviewWorkspace`의 SQLite를 gzip과 base64로 복원한 뒤 요청을 처리합니다.
6. POST가 303으로 끝나면 변경된 DB를 다시 저장합니다.

## 저장과 상태

- 검토 DB는 Durable Object의 SQLite 한 행(`review_database`)에 base64 gzip 문자열로 저장됩니다.
- 작업 파일은 `/tmp/industry-review`에 풀립니다. Worker 재시작 시 사라지므로 영구 저장으로 보지 않습니다.
- 행 크기 한도: Cloudflare 문서상 SQLite 기반 Durable Object의 문자열, BLOB, 행 크기 한도는 **8 MB**입니다([한도 페이지](https://developers.cloudflare.com/durable-objects/platform/limits/index.md), 2026-11-13 수정본). 2026-12-19에 측정한 현재 값은 원본 2.31 MB, gzip과 base64 저장 문자열 약 0.59 MB로 한도의 약 7%입니다.
- 남는 부담: 쓰기 요청마다 DB 전체를 다시 저장하므로, DB가 커질수록 저장 비용과 지연이 늘어납니다. 저장 문자열이 8 MB에 가까워지면 구조를 바꿔야 합니다(원본 약 30 MB 수준에서 도달할 것으로 추정, 압축률에 따라 달라짐).

## 관련 문서

- 진입점 세부: [components/gateway.md](components/gateway.md)
- 검토 어댑터: [components/cloud-review.md](components/cloud-review.md)
- 번들과 배포: [components/cloudflare-deploy.md](components/cloudflare-deploy.md)
