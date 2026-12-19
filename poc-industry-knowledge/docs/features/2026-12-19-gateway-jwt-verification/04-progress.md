# 진행 기록

## 건너뛴 단계
- `01-brainstorm.md`, `03-plan.md`: 작성하지 않았다. 요구가 "JWT 서명 검증 추가"로 구체적이었고, 설계는 `02-spec.md`에 바로 적었다.
- `06-review.md`: 작성하지 않았다. 구현 시점에는 코드 리뷰를 하지 않았다. 이후 `/security-review`를 실행했고 그 결과는 `07-finish.md`의 "리뷰" 절에 있다.
- `07-finish.md`: 구현 시점에는 커밋 전이라 쓰지 않았고, 병합 후 작성했다.

## 구현 순서 (TDD)
1. `tests/gateway.test.mjs`를 먼저 다시 썼다(15개). 기존 구현에서 실행해 **11개가 실패**하는 것을 확인했다. 기존 구현은 헤더가 있으면 어떤 값이든 통과시킨다.
2. `gateway.mjs`에 검증을 구현해 15개 모두 통과시켰다.
3. 배포 스크립트가 새 바인딩 두 개(`ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`)를 전달하도록 `deploy_cloudflare.py`와 `.env.example`을 고치고 `tests/test_deploy_settings.py`를 갱신했다.
4. 설계 문서(`gateway.md`, `cloudflare-deploy.md`, `containers.md`, `overview.md`)와 `poc-industry-knowledge/README.md`를 갱신하고 다시 검토를 기록했다.

## 바뀐 파일
- `poc-industry-knowledge/gateway.mjs`: 서명, 발급자, 대상, 만료 검증과 키 목록 캐시
- `poc-industry-knowledge/deploy_cloudflare.py`: 설정 값 2개 추가, 바인딩 2개 추가
- `poc-industry-knowledge/.env.example`
- `poc-industry-knowledge/tests/gateway.test.mjs`, `tests/test_deploy_settings.py`
- `poc-industry-knowledge/poc-industry-knowledge/docs/design/components/gateway.md`, `cloudflare-deploy.md`, `poc-industry-knowledge/poc-industry-knowledge/docs/design/containers.md`, `overview.md`
- `poc-industry-knowledge/README.md`

## 후속 조치가 필요한 것
- 로컬 `.env`에는 `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`가 아직 없다. 값을 모르는 상태에서 임의로 넣지 않았다. 값이 없으면 배포 스크립트가 시작 전에 멈춘다.
- 실제 배포와 실제 Access 토큰 확인은 하지 않았다(`05-verification.md` 참고).
