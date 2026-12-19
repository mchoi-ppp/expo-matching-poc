---
title: 번들 생성과 배포
covers:
  - poc-industry-knowledge/build_cloudflare.py
  - poc-industry-knowledge/deploy_cloudflare.py
reviewed_hash: 2390559450c7529b
---

# 번들 생성과 배포

로컬 검토 자료를 Cloudflare에 올릴 수 있는 번들로 만들고, 기존 설정을 지키며 배포합니다.

## 번들 생성 (`build_cloudflare.py`)

출력 위치는 기본적으로 `poc-industry-knowledge/.wrangler/cloud`입니다.

1. `local/knowledge.sqlite3`를 읽기 전용으로 열어 백업 복사본을 만듭니다.
2. 스타일, 검토 입력 JSON, 카탈로그 데이터, 증거 이미지, 파이프라인 결과를 `public/seed.zip`에 묶습니다.
3. 모듈 파일을 번들 폴더로 복사합니다.
4. `wrangler.json`을 씁니다. Durable Object `REVIEW`와 SQLite 마이그레이션을 포함합니다.

파이프라인 결과(`food`, `supplies`)나 검토 DB가 없으면 오류로 멈춥니다.

## 배포 (`deploy_cloudflare.py`)

0. `.env`(또는 환경 변수)에서 `CLOUDFLARE_ACCOUNT_ID`, `GATEWAY_WORKER_NAME`, `GATEWAY_HOST`를 읽습니다. 하나라도 없으면 아무것도 배포하지 않고 종료합니다.
1. 번들을 `wrangler deploy`로 배포합니다.
2. 인증 토큰을 얻고, 기존 gateway 설정을 백업합니다. 백업 위치는 번들 폴더 안의 `gateway-settings-before.json`입니다.
3. 기존 바인딩은 유지하고 `ASSETS`, `INDUSTRY`, `ALLOWED_HOST`(= `GATEWAY_HOST`)만 새로 씁니다.
4. `run_worker_first`에 `/industry`와 `/industry/*`를 넣어 gateway가 먼저 요청을 받게 합니다.
5. `gateway.mjs`를 multipart로 업로드합니다. 정적 자산은 `keep_assets`로 보존합니다.

## 설계 결정

- **기존 설정 보존**: 업로드 전에 현재 설정을 읽고, 바인딩과 플레인 텍스트, 비밀 값을 그대로 가져옵니다. 카탈로그 배포를 망가뜨리지 않기 위한 장치입니다.
- **백업 먼저**: 덮어쓰기 전에 설정을 파일로 남깁니다. 되돌릴 때 이 파일을 씁니다.
- **배포 대상은 코드 밖에 둠**: 계정 ID, Worker 이름, 호스트는 Git에서 제외되는 `.env`에 둡니다(형식은 `.env.example`). 저장소가 공개라서 배포 대상이 노출되지 않게 하기 위한 결정입니다. 다른 계정으로 옮길 때는 `.env`만 바꾸면 됩니다.

## 확인이 필요한 점

- 배포 스크립트에 되돌리기 명령이 없습니다. 백업 파일로 수동 복원해야 합니다.
- 번들 생성이 `ROOT.parent`의 `poc-catalog-analysis` 경로에 의존합니다. 레포 구조가 바뀌면 깨집니다.
- `ALLOWED_HOST` 바인딩을 `keep_bindings`(기존 `plain_text` 유지)와 함께 올리는 업로드가 Cloudflare에서 의도대로 동작하는지는 실제 배포로 확인하지 못했습니다. 배포 후 `/industry/`가 로그인한 호스트에서 열리는지, 다른 호스트에서는 403인지 확인해야 합니다.

## 관련 문서

- 상위 구조: [../containers.md](../containers.md)
- 진입점: [gateway.md](gateway.md)
