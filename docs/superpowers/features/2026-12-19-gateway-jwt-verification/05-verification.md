# 검증 기록

## 실행한 명령과 결과

| 명령 (`poc-industry-knowledge/`에서 실행) | 결과 |
|---|---|
| `node --test tests/gateway.test.mjs` (구현 전) | 15개 중 4개 통과, **11개 실패** (의도한 실패) |
| `node --test tests/gateway.test.mjs` (구현 후) | 15개 통과, 실패 0 |
| `python3 -B -W error::ResourceWarning -m unittest tests.test_deploy_settings tests.test_cloud_review` | 12개 통과 |
| `python3 -B -c "import deploy_cloudflare"` | 오류 없이 import, `SETTING_NAMES` 5개 확인 |
| `.env`에 새 값이 없는 상태에서 `load_settings()` | `SystemExit`: "배포 설정이 없습니다: ACCESS_TEAM_DOMAIN, ACCESS_AUD ..." |

## 뮤테이션 확인
구현 파일을 스크래치 복사본에서 한 곳씩 망가뜨리고 같은 테스트를 돌려, 각 검증이 테스트로 보호되는지 확인했다. 11가지 변경 모두 테스트가 1개 이상 실패했다.

| 망가뜨린 부분 | 결과 |
|---|---|
| 서명 검증 제거 | 2개 실패 |
| `alg` 검사 제거 | 1개 실패 |
| 만료(`exp`) 검사 제거 | 1개 실패 |
| `iss` 검사 제거 | 1개 실패 |
| `aud` 검사 제거 | 1개 실패 |
| `nbf` 검사 제거 | 1개 실패 |
| 호스트 검사 제거 | 1개 실패 |
| 설정 누락 시 통과 | 1개 실패 |
| 키 갱신 최소 간격 제거 | 1개 실패 |
| 키 목록 캐시 제거 | 2개 실패 |
| 키 목록 실패를 403으로 변경 | 1개 실패 |

원본 `gateway.mjs`는 뮤테이션 후에도 15개 모두 통과했다.

## 실행하지 않은 것
- 전체 `unittest discover`: 일부 테스트가 로컬 파이프라인 결과(`local/pipeline/`)를 읽어 실행하지 않았다.
- **실제 Cloudflare Access가 발급한 토큰으로의 검증**: 테스트는 직접 만든 RSA 키와 가짜 키 목록만 쓴다. `iss`가 `https://<팀 도메인>` 형식이고 `aud`가 애플리케이션 AUD 태그라는 것은 Cloudflare 문서에 따른 가정이다.
- **실제 배포**: `keep_bindings`와 새 `plain_text` 바인딩 세 개를 함께 올리는 업로드가 의도대로 동작하는지 확인하지 못했다.
- 코드 리뷰와 `/security-review`.
- 토큰 폐기, 여러 AUD, 동시 요청에서의 키 갱신 경쟁은 테스트하지 않았다.

## 배포 후 확인할 것
1. `.env`에 `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`를 채우고 배포한다.
2. 로그인한 브라우저에서 `/industry/`가 열리는지 확인한다. 403이면 두 값이 실제 Access 설정과 다른 것이다.
3. 토큰 없이 요청(`curl -i https://<호스트>/industry/`)하면 Access 로그인 또는 403이 오는지 확인한다.
4. 임의의 문자열을 `Cf-Access-Jwt-Assertion` 헤더에 넣어 요청하면 403이 오는지 확인한다.
