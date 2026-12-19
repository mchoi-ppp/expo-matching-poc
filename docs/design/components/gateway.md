---
title: Gateway Worker
covers:
  - poc-industry-knowledge/gateway.mjs
reviewed_hash: 8d2ac06b83bdbe17
---

# Gateway Worker

공개 진입점입니다. 경로에 따라 정적 자산이나 검토 Worker로 나눕니다.

## 동작

| 조건 | 처리 |
|---|---|
| `/industry`와 `/industry/`로 시작하지 않음 | `ASSETS.fetch`로 기존 카탈로그를 그대로 반환 |
| `/industry` 경로이고 `ALLOWED_HOST` 바인딩이 없거나 비어 있음 | 403 (닫힌 상태가 기본) |
| `/industry` 경로이고 요청 호스트가 `ALLOWED_HOST`와 다름 | 403 |
| `/industry` 경로이고 `Cf-Access-Jwt-Assertion` 헤더가 없음 | 403 |
| 위 조건 통과 | 경로에서 `/industry`를 떼고 `INDUSTRY.fetch`로 전달 |

## 설계 결정

- **허용 호스트는 코드에 두지 않음**: Worker의 `plain_text` 바인딩 `ALLOWED_HOST`에서 읽습니다. 배포 스크립트가 `.env`의 `GATEWAY_HOST`로 이 값을 설정합니다. 공개 저장소에 배포 대상이 노출되지 않게 하기 위한 결정입니다.
- **값이 없으면 막음**: 바인딩이 설정되지 않은 채 배포되면 `/industry`는 모두 403입니다. 설정 누락이 접근 허용으로 이어지지 않게 합니다.
- **정적 자산 보존**: 카탈로그 경로는 gateway가 먼저 가로채지 않습니다. 검토 기능을 추가해도 기존 페이지가 영향을 받지 않습니다.

## 확인이 필요한 점

- 이 Worker는 `Cf-Access-Jwt-Assertion` 헤더가 **있는지만** 확인합니다. JWT 서명을 검증하지 않습니다. Access가 Worker 앞단에서 검증한다는 전제에 기대고 있습니다. 이 전제가 실제 배포 설정과 맞는지 확인이 필요합니다.

## 관련 문서

- 상위 구조: [../containers.md](../containers.md)
