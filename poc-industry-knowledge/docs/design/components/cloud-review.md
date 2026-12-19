---
title: 클라우드 검토 어댑터
covers:
  - poc-industry-knowledge/cloud_review.py
  - poc-industry-knowledge/cloudflare.py
reviewed_hash: 7474f679b43b6d64
---

# 클라우드 검토 어댑터

기존 로컬 검토 핸들러(`web.ReviewHandler`)를 Cloudflare 요청에서 그대로 쓰기 위한 어댑터입니다. 검토 화면 코드를 따로 만들지 않고, 요청과 응답만 번역합니다.

## 구성요소

| 요소 | 역할 |
|---|---|
| `CloudHandler` | `ReviewHandler`를 상속합니다. 소켓 대신 메모리의 `rfile`과 `wfile`을 씁니다. |
| `render_request` | 요청 하나를 처리해 `(상태, 헤더, 본문)`을 돌려줍니다. |
| `pack_database`, `unpack_database` | DB 파일을 gzip과 base64로 저장하고 복원합니다. |
| `ReviewWorkspace` (cloudflare.py) | Durable Object입니다. 요청마다 DB를 복원하고, 쓰기가 있었으면 저장합니다. |

## 설계 결정

- **Host와 Origin 고정**: 내부 핸들러가 루프백 주소를 기대하므로 `127.0.0.1:8765`로 고정합니다. 실제 공개 주소는 어댑터가 따로 검사합니다.
- **POST는 같은 Origin만 허용**: 브라우저가 보낸 Origin이 요청 URL과 다르면 403입니다. 다른 사이트에서 보낸 폼 제출을 막기 위한 장치입니다.
- **허용 메서드는 GET과 POST**: 그 밖의 메서드는 405입니다.
- **경로 접두사 재작성**: `/industry`로 배포되므로 HTML의 `href`, `src`, `action`과 `Location` 헤더에 접두사를 붙입니다.
- **요청 본문 64KB 제한**: `cloudflare.py`에서 확인하고 413을 반환합니다.
- **요청마다 직렬화**: `asyncio.Lock`으로 DB 복원, 처리, 저장을 한 번에 하나씩 실행합니다.

## 확인이 필요한 점

- 동시 요청이 많아지면 락 때문에 대기가 길어질 수 있습니다. 현재 사용량에서는 문제가 없다고 가정했고, 측정하지 않았습니다.
- 쓰기 요청마다 DB 전체를 다시 저장합니다. DB가 커지면 비용과 지연이 늘어납니다.

## 관련 문서

- 상위 구조: [../containers.md](../containers.md)
