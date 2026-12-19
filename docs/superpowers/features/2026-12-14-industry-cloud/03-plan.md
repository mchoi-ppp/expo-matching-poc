# 산업 지식 클라우드 배포 구현 계획

**Goal:** PC에 의존하지 않는 외부 조회와 판정·의견 영구 저장.

**Architecture:** 기존 Cloudflare Access 보호 Worker의 `/industry/`를 비공개 Python Worker에 연결한다. Durable Object에서 기존 SQLite 검토 처리를 실행하고 압축된 DB를 영구 보관한다.

**Tech Stack:** Python 표준 라이브러리, Cloudflare Workers·Durable Objects, 기존 Wrangler 인증.

**Spec:** [외부 접속 설계](../specs/2026-12-14-industry-cloud-design.md)

## 작업

- [x] 요청 어댑터 테스트를 먼저 추가하고 실패를 확인한다. 실제 SQLite 판정 저장, 잘못된 Origin 거절, 오래된 근거 거절, 접두 경로와 이미지 응답을 검증한다.
- [x] `cloud_review.py`에서 기존 검토 핸들러를 재사용한다. `cloudflare.py`에서 Durable Object의 초기화·복원·저장을 연결한다.
- [x] `build_cloudflare.py`에 초기 자료와 Python 모듈을 준비하는 빌드를 둔다. 생성물과 DB는 버전 관리에서 제외한다.
- [x] 기존 Worker의 자산 보존과 `/industry/` 전달을 위한 작은 게이트웨이 및 배포 스크립트를 추가한다.
- [x] 로컬 Workers 런타임에서 실제 HTTP 판정 저장과 프로세스 재시작 후 복원을 확인한다. 기존 테스트 전체를 실행한다.
- [ ] 비공개 백엔드를 배포하고, 자산을 보존하며 기존 게이트웨이에 연결한다. 외부의 인증 차단과 연결 상태를 확인한다.
- [x] 실행·재배포·저장 위치를 README에 기록한다.

검증 기록: Python 테스트 89개, 게이트웨이 테스트 4개 통과. 실제 로컬 Workers 런타임의 조회·저장과 종료 후 재시작 복원 통과. 비공개 백엔드와 기존 게이트웨이 배포 완료. 공개·미리보기 비활성화 및 외부 경로의 Cloudflare Access 로그인 요구 확인. 로그인 후 화면의 최종 확인을 진행한다.

## 확인할 경계

- 외부 판정은 로컬 검토 DB를 변경하지 않는다.
- 재배포 때 최초 입력으로 기존 클라우드 판정을 덮어쓰지 않는다.
- POST의 동일 출처와 기존 양식 검증을 우회하지 않는다.
- HTML 내부 링크뿐 아니라 이미지·GET 양식·303 Location도 접두 경로를 유지한다.
- 이전 카탈로그 정적 자산은 다시 만들거나 교체하지 않는다.
