# Gateway JWT 서명 검증 설계

## 배경
`gateway.mjs`는 `/industry` 요청에서 `Cf-Access-Jwt-Assertion` 헤더가 **있는지만** 확인했다. 헤더는 호출자가 임의로 만들어 보낼 수 있으므로, Cloudflare Access가 Worker 앞단에서 검증한다는 전제가 깨지면(예: Access 정책 오설정, Access를 거치지 않는 경로) 위조된 헤더로 `/industry`에 접근할 수 있다. 이 전제를 Worker가 직접 확인하도록 한다.

## 요구사항
- `/industry`는 Access가 발급한 토큰의 서명을 Worker가 검증한 경우에만 통과한다.
- 설정이 하나라도 없으면 닫힌다(fail-closed).
- 기존 카탈로그 경로(`/industry`가 아닌 경로)의 동작은 바꾸지 않는다.
- 배포 대상 정보는 공개 저장소에 올리지 않는다. 값은 `.env`에서 읽고 Worker 바인딩으로 전달한다.
- 배포 스크립트는 `gateway.mjs` 파일 하나만 업로드하므로 검증 코드도 같은 파일에 둔다.

## 검증 규칙
| 항목 | 규칙 |
|---|---|
| 형식 | 점으로 구분된 세 부분, 헤더와 페이로드는 base64url JSON |
| 알고리즘 | `RS256`만 허용. `none`, `HS256` 등 거부 |
| 키 | 팀 도메인의 `/cdn-cgi/access/certs`에서 `kid`가 같은 RSA 공개 키 |
| 서명 | WebCrypto `RSASSA-PKCS1-v1_5` + `SHA-256` |
| `exp` | 숫자이고 지나지 않음(60초 오차 허용). 없으면 거부 |
| `nbf` | 있으면 숫자이고 아직 유효하지 않으면 거부(60초 오차 허용) |
| `iss` | `https://<ACCESS_TEAM_DOMAIN>`과 같음 |
| `aud` | 문자열 또는 목록에 `ACCESS_AUD`가 포함됨 |

## 키 목록 처리
- 팀 도메인별 메모리 캐시, TTL 10분.
- 모르는 `kid`는 키 교체로 보고 한 번 갱신하되, 마지막 가져온 지 60초 이상 지났을 때만 한다(임의 `kid`로 외부 호출을 유발하는 것을 막는다).
- 키 목록을 가져오지 못하면 503. 어떤 경우에도 통과시키지 않는다.

## 바인딩
`ALLOWED_HOST`, `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`(모두 `plain_text`). 배포 스크립트가 `.env`의 `GATEWAY_HOST`, `ACCESS_TEAM_DOMAIN`, `ACCESS_AUD`로 설정한다. 하나라도 비어 있으면 `/industry`는 403이다.

## 범위 밖
- 토큰 폐기(revocation) 확인: `exp`까지는 통과한다.
- 사용자 식별자(`email`, `sub`)를 검토 화면에 전달하는 것.
- 여러 Access 애플리케이션(여러 AUD) 지원.
