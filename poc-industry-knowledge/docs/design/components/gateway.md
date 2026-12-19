---
title: Gateway Worker
covers:
  - poc-industry-knowledge/gateway.mjs
reviewed_hash: 70fe50312b8ea6d1
---

# Gateway Worker

공개 진입점입니다. 경로에 따라 정적 자산이나 검토 Worker로 나누고, `/industry`로 들어오는 요청은 Cloudflare Access 토큰(JWT)을 직접 검증한 뒤 통과시킵니다.

## 동작

| 조건 | 처리 |
|---|---|
| `/industry`와 `/industry/`로 시작하지 않음 | `ASSETS.fetch`로 기존 카탈로그를 그대로 반환 (토큰 검사 없음) |
| `/industry` 경로이고 `ALLOWED_HOST`, `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD` 중 하나라도 없거나 비어 있음 | 403 (닫힌 상태가 기본) |
| `/industry` 경로이고 요청 호스트가 `ALLOWED_HOST`와 다름 | 403 |
| `/industry` 경로이고 `Cf-Access-Jwt-Assertion` 헤더가 없음 | 403 |
| 토큰 검증 실패 (아래 검증 항목 중 하나라도 어긋남) | 403 |
| 토큰은 있으나 서명 키 목록(JWKS)을 가져오지 못함 | 503 (접근은 허용하지 않음) |
| 모두 통과 | 경로에서 `/industry`를 떼고 `INDUSTRY.fetch`로 전달 |

## 토큰 검증

```mermaid
flowchart TD
    req["/industry 요청"] --> cfg{"세 바인딩이 모두 있고<br/>호스트가 ALLOWED_HOST인가"}
    cfg -- 아니오 --> d403["403"]
    cfg -- 예 --> hdr{"Cf-Access-Jwt-Assertion<br/>헤더가 있는가"}
    hdr -- 아니오 --> d403
    hdr -- 예 --> parse{"형식, alg=RS256,<br/>kid가 올바른가"}
    parse -- 아니오 --> d403
    parse -- 예 --> keys{"kid에 맞는 공개 키가<br/>있는가 (캐시 → 필요 시 갱신)"}
    keys -- "키 목록을 못 가져옴" --> d503["503"]
    keys -- 없음 --> d403
    keys -- 있음 --> sig{"서명이 맞는가"}
    sig -- 아니오 --> d403
    sig -- 예 --> claims{"exp, nbf, iss, aud가<br/>모두 맞는가"}
    claims -- 아니오 --> d403
    claims -- 예 --> ok["INDUSTRY로 전달"]
```

검증 항목은 다음과 같습니다.

- **알고리즘**: `RS256`만 허용합니다. `none`, `HS256` 등은 거부합니다.
- **서명**: Access 팀 도메인의 `/cdn-cgi/access/certs` 공개 키로 검증합니다.
- **만료**: `exp`가 숫자이고 지나지 않아야 합니다. 시계 오차 60초를 허용합니다. `nbf`가 있으면 아직 유효하지 않은 토큰을 거부합니다.
- **발급자**: `iss`가 `https://<ACCESS_TEAM_DOMAIN>`과 같아야 합니다.
- **대상**: `aud`(문자열 또는 목록)에 `ACCESS_AUD`가 있어야 합니다.

## 키 목록 캐시

- 팀 도메인별로 Worker 인스턴스 메모리에 10분 캐시합니다.
- 캐시에 없는 `kid`가 오면 키 교체로 보고 목록을 다시 가져옵니다. 단, 마지막으로 가져온 지 60초가 지나야 합니다. 임의의 `kid`를 보내 요청마다 외부 호출을 일으키는 것을 막기 위한 제한입니다.
- 키 목록을 가져오지 못하면 캐시된 키가 만료된 뒤에는 503이 됩니다.

## 설계 결정

- **헤더 존재 확인에서 서명 검증으로**: 이전에는 헤더가 있는지만 확인했습니다. 헤더는 호출자가 임의로 만들어 보낼 수 있으므로, Worker가 Access 앞단 검증에만 기대지 않고 직접 검증합니다.
- **설정 값은 코드에 두지 않음**: `ALLOWED_HOST`, `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`는 Worker의 `plain_text` 바인딩에서 읽습니다. 배포 스크립트가 `.env` 값으로 설정합니다. 공개 저장소에 배포 대상이 노출되지 않게 하기 위한 결정입니다.
- **값이 없으면 막음**: 바인딩이 하나라도 빠진 채 배포되면 `/industry`는 모두 403입니다. 설정 누락이 접근 허용으로 이어지지 않게 합니다.
- **키 목록을 못 가져오면 503**: 인증 실패(403)와 구분해 운영자가 원인을 알 수 있게 합니다. 어느 경우에도 요청은 통과하지 않습니다.
- **정적 자산 보존**: 카탈로그 경로는 gateway가 먼저 가로채지 않습니다. 검토 기능을 추가해도 기존 페이지가 영향을 받지 않습니다.
- **모듈 하나로 유지**: 배포 스크립트가 `gateway.mjs` 하나만 업로드하므로 검증 코드도 같은 파일에 있습니다.

## 확인이 필요한 점

- 테스트는 직접 만든 RSA 키와 가짜 키 목록으로 검증 로직을 확인했습니다. **실제 Cloudflare Access가 발급한 토큰으로는 확인하지 못했습니다.** `iss`가 `https://<팀 도메인>` 형식이라는 점과 `aud` 값이 애플리케이션 AUD 태그라는 점은 Cloudflare 문서에 따른 가정입니다. 배포 후 로그인한 상태에서 `/industry/`가 열리는지 확인해야 합니다.
- 키 목록 캐시는 Worker 인스턴스마다 따로 있습니다. 인스턴스가 새로 뜰 때마다 키 목록을 한 번 가져옵니다.
- 토큰 폐기(revocation)는 확인하지 않습니다. 토큰이 만료되기 전에 Access에서 세션을 취소해도 이 Worker는 `exp`까지 통과시킵니다.

## 관련 문서

- 상위 구조: [../containers.md](../containers.md)
- 배포 설정: [cloudflare-deploy.md](cloudflare-deploy.md)
