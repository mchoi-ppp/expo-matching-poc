# 개발 규칙

## 개발 흐름

작업 유형별 체크리스트는 `docs/development-workflow.md`를 따릅니다. 요약:

- **새 기능**: brainstorming → writing-plans → TDD로 구현 → verification-before-completion → 리뷰 → 설계 문서 동기화 → finishing-a-development-branch. 각 단계는 아래 기능 문서에 남깁니다.
- **버그 수정**: systematic-debugging으로 원인을 확정하고, 실패 테스트를 먼저 씁니다. 작은 수정은 기능 폴더 없이 커밋 메시지에 원인을 적습니다.
- **설계 문서만 수정**: `check_design_docs.py`로 상태를 보고 코드와 대조한 뒤 `--stamp`합니다.
- 마무리 전 리뷰는 `/pr-review-toolkit:review-pr`, 외부에 노출되는 코드(게이트웨이, 배포 스크립트)는 `/security-review`를 추가합니다.
- 커밋은 `/commit`, PR과 이슈는 `gh` CLI를 씁니다. github 플러그인은 연결 오류 상태라 쓰지 않습니다.
- 요청이 모호하면 `/prompt-improver <요청>`을 직접 호출합니다. 자동으로 개입하지 않습니다.

## 기능 문서 (superpowers 산출물)

superpowers로 기능을 개발할 때 각 단계의 산출물을 기능 폴더에 남깁니다.

위치: `<PoC 폴더>/docs/features/<YYYY-MM-DD>-<기능명>/` (예: `poc-industry-knowledge/docs/features/...`). 여러 PoC에 걸친 기능만 `docs/features/`에 둡니다.

| 파일 | 단계 | 기록할 내용 |
|---|---|---|
| `01-brainstorm.md` | brainstorming | 질문과 답, 검토한 대안, 선택 이유 |
| `02-spec.md` | writing-plans 이전 | 설계 (승인된 spec) |
| `03-plan.md` | writing-plans | 구현 계획 |
| `04-progress.md` | executing-plans, subagent-driven-development, 디버깅 | 구현 결과, 커밋 해시, 바뀐 파일, 버그의 증상과 원인 |
| `05-verification.md` | verification-before-completion | 실행한 명령, 실제 출력 요약, 통과 여부 |
| `06-review.md` | requesting-code-review, receiving-code-review | 지적 사항, 반영 여부, 반영하지 않은 이유 |
| `07-finish.md` | finishing-a-development-branch | 병합 방식, 남은 일, 설계 문서 갱신 여부 |

규칙:
- 기록은 **단계가 끝날 때** 씁니다. 구현 중간에 태스크마다 쓰지 않습니다.
- 단계를 건너뛰면 그 사실을 해당 파일이나 다음 파일에 한 줄로 적습니다.
- 검증 결과는 실제로 실행한 명령과 출력만 씁니다. 실행하지 않은 것은 통과로 적지 않습니다.
- 코드가 바뀌었으면 `07-finish.md`에 `python3 scripts/check_design_docs.py` 결과를 적고, 관련 설계 문서를 갱신합니다.
- 점검: `python3 scripts/check_feature_docs.py`로 빠진 산출물을 확인합니다. 경고만 합니다.

## 문서 위치

- 최상위 `docs/`: 전체에 영향을 주는 문서만 둡니다 (요구사항, 개발 흐름, 설계 규칙 `docs/design/README.md`, PoC 사이의 산출물 계약).
- 각 PoC 폴더의 `docs/`: 그 PoC의 설계 문서(`design/`)와 기능 문서(`features/`)를 둡니다.

## 설계 문서

- 설계 문서는 draw.io 파일(`.drawio`) 하나로 통일합니다. Markdown·SVG 사본은 두지 않습니다. 동기화 정보(`covers`, `reviewed_hash`)는 파일 안의 meta 도형 속성에 있습니다. 읽기용 HTML은 `python3 scripts/build_design_site.py`로 각 PoC의 `docs/site/index.html`에 만들고 커밋하지 않습니다.
- 각 박스에는 이름과 짧은 설명을 붙이고, 판단 흐름은 4컬럼(개요·입력·전체 과정·출력)으로 그립니다.
- 자세한 규칙은 `docs/design/README.md`를 따릅니다.

## 다이어그램 (Archify)

- Archify 스킬로 만든 다이어그램은 최종 HTML만 `docs/site/`에 둡니다. 스킬 기본 출력 폴더인 `.archify/`는 작업용이고 `.gitignore`에 있습니다.
- 다이어그램의 원본 JSON(`candidate.json`)은 커밋하지 않습니다. 설계 내용의 원본은 여전히 `docs/design/`과 `poc-*/docs/design/`의 Markdown입니다.
- 다이어그램을 설계 문서에 반영할 때는 `.drawio` 원본을 먼저 고치고, 그 뒤 `check_design_docs.py --stamp`로 기록합니다.
- Archify의 업데이트 확인을 끄려면 `ARCHIFY_UPDATE_CHECK_DISABLED=1`을 설정합니다.
