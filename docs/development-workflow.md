# 개발 흐름 체크리스트

이 레포에서 작업할 때 따르는 한 장짜리 흐름입니다. 작업 유형을 먼저 고르고, 해당 체크리스트만 따릅니다.

## 쓰는 도구

| 도구 | 용도 |
|---|---|
| superpowers | 설계, 계획, 구현, 디버깅, 검증, 마무리 스킬 |
| pr-review-toolkit | 마무리 전 정밀 리뷰 (`/pr-review-toolkit:review-pr`) |
| commit-commands | `/commit`, `/commit-push-pr` |
| `scripts/check_design_docs.py` | 코드 변경 대비 설계 문서 동기화 확인 (경고만 함) |
| `scripts/check_feature_docs.py` | 기능 폴더의 단계별 산출물 확인 (경고만 함) |
| `gh` CLI | PR과 이슈 (github 플러그인은 연결 오류 상태라 쓰지 않음) |
| `/prompt-improver <요청>` | 요청이 모호할 때만 직접 호출 |

필요할 때만 쓰는 도구: context7(라이브러리 최신 문서 조회), Archify(다이어그램), markdown-html-skills(HTML 변환), playwright(웹 UI 확인).

공통 규칙은 [CLAUDE.md](../CLAUDE.md)를 따릅니다. 기록은 단계가 끝날 때 씁니다.

---

## A. 새 기능 개발

폴더: `<PoC 폴더>/docs/features/<YYYY-MM-DD>-<기능명>/` (여러 PoC에 걸치면 `docs/features/`)

### 1. 시작
- [ ] 기능 폴더를 만든다.
- [ ] 요청이 모호하면 `/prompt-improver <요청>`으로 구체화한다.
- [ ] 외부 라이브러리나 API를 쓰면 context7로 최신 문서를 확인한다.

### 2. 설계
- [ ] `brainstorming`으로 질문과 대안을 정리한다 → `01-brainstorm.md`
- [ ] 승인된 설계를 쓴다 → `02-spec.md`
- [ ] `writing-plans`로 구현 계획을 쓴다 → `03-plan.md`

### 3. 구현
- [ ] `using-git-worktrees`로 작업 공간을 분리한다.
- [ ] `test-driven-development`: 실패하는 테스트를 먼저 쓴다.
- [ ] 계획 실행은 `subagent-driven-development` 또는 `executing-plans`를 쓴다.
- [ ] 코드 수정 후 설계 문서 알림이 뜨면 해당 문서를 확인한다.
- [ ] 단계가 끝나면 결과, 커밋, 바뀐 파일을 기록한다 → `04-progress.md`

### 4. 검증과 리뷰
- [ ] `verification-before-completion`: 테스트와 실행 명령을 실제로 돌린다.
- [ ] 명령과 실제 출력 요약을 기록한다 → `05-verification.md` (실행하지 않은 것은 통과로 적지 않는다)
- [ ] `requesting-code-review` 후 `/pr-review-toolkit:review-pr`로 정밀 리뷰한다.
- [ ] 외부에 노출되는 코드(게이트웨이, 배포 스크립트)는 `/security-review`를 추가한다.
- [ ] 지적과 반영 여부를 기록한다 → `06-review.md`

### 5. 설계 문서 동기화
- [ ] `python3 scripts/check_design_docs.py`를 실행한다.
- [ ] `WARN`인 문서를 코드에 맞게 고친다.
- [ ] `python3 scripts/check_design_docs.py --stamp <문서>`로 기록한다.

### 6. 마무리
- [ ] `finishing-a-development-branch`로 병합 방식을 정한다.
- [ ] `/commit` 또는 `/commit-push-pr`로 커밋한다.
- [ ] PR은 `gh pr create`로 만들고 `gh pr checks`로 상태를 확인한다.
- [ ] 병합 방식, 남은 일, 설계 문서 갱신 여부를 기록한다 → `07-finish.md`
- [ ] `python3 scripts/check_feature_docs.py`로 빠진 산출물이 없는지 본다.

---

## B. 버그 수정

작은 수정은 기능 폴더를 만들지 않고 커밋 메시지나 PR 설명에 원인을 적는다. 원인이 복잡하거나 설계 변경이 따르면 A를 따른다.

- [ ] 증상을 재현한다. 재현되지 않으면 수정하지 않는다.
- [ ] `systematic-debugging`: 가설을 세우고 하나씩 검증해 원인을 확정한다.
- [ ] 버그를 재현하는 실패 테스트를 먼저 쓴다 (`test-driven-development`).
- [ ] 원인을 고치고, 테스트가 통과하는 실제 출력을 확인한다.
- [ ] 전체 테스트를 돌려 다른 곳이 깨지지 않았는지 확인한다.
- [ ] 수정한 코드를 다루는 설계 문서가 있으면 `check_design_docs.py`로 확인하고 `--stamp`한다.
- [ ] `/commit`으로 커밋하고, 원인과 해결을 메시지에 적는다.
- [ ] 외부 노출 코드의 버그면 `/security-review`를 추가한다.

---

## C. 설계 문서 유지보수 (코드 변경 없음)

- [ ] `python3 scripts/check_design_docs.py`로 현재 상태를 본다.
- [ ] `WARN`인 문서의 `covers` 코드를 읽고, 문서가 실제 코드와 맞는지 대조한다.
- [ ] 코드에 없는 내용은 지우고, 모르는 것은 "확인이 필요한 점"에 적는다.
- [ ] 외부 사실(한도, 사양)은 출처 링크와 확인 날짜를 함께 적는다.
- [ ] 문서를 고친 뒤 `--stamp <문서>`로 기록한다.
- [ ] 문서는 `.drawio` 하나로 고친다(draw.io 앱, 압축 끄기). 박스마다 짧은 설명을 붙이고, 판단 흐름은 4컬럼으로 그린다. 읽기용 HTML은 `python3 scripts/build_design_site.py`로 `<PoC 폴더>/docs/site/index.html`(PoC마다 한 파일)로 만든다 (커밋하지 않음).
- [ ] HTML이 필요하면 markdown-html-skills로 설계 문서를 변환해 `docs/site/`에 둔다 (`docs/design/`과 `poc-*/docs/design/`).
- [ ] 문서 변경만 `/commit`으로 커밋한다.

---

## 알려진 한계

- 설계 문서 검사는 코드가 바뀐 뒤 문서 검토를 기록했는지만 확인한다. 문서 내용이 정확한지는 사람이 검토한다.
- 두 검사 스크립트는 경고만 하고 커밋을 막지 않는다.
- github 플러그인은 인증 오류로 연결되지 않아 `gh` CLI로 대신한다. 복구하면 이 문서의 해당 항목을 바꾼다.
