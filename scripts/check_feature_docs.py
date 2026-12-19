#!/usr/bin/env python3
"""기능 폴더의 단계별 산출물이 빠졌는지 확인합니다. 경고만 하고 실패시키지 않습니다.

사용법:
    python3 scripts/check_feature_docs.py
"""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FEATURE_DIRS = [REPO / "docs/features", *sorted(REPO.glob("poc-*/docs/features"))]

STAGES = {
    "01-brainstorm.md": "brainstorming",
    "02-spec.md": "설계",
    "03-plan.md": "구현 계획",
    "04-progress.md": "구현 기록",
    "05-verification.md": "검증",
    "06-review.md": "리뷰",
    "07-finish.md": "마무리",
}


def main():
    folders = sorted(p for d in FEATURE_DIRS if d.is_dir() for p in d.iterdir() if p.is_dir())
    if not folders:
        print("기능 폴더가 없습니다: docs/features, poc-*/docs/features")
        return 0
    warned = 0
    for folder in folders:
        missing = [f"{name}({label})" for name, label in STAGES.items()
                   if not (folder / name).is_file()]
        rel = folder.relative_to(REPO)
        if not missing:
            print(f"OK    {rel}")
            continue
        warned += 1
        print(f"WARN  {rel}: 없는 산출물 {', '.join(missing)}")
    if warned:
        print(f"\n{warned}개 기능에 빠진 산출물이 있습니다. 단계를 건너뛰었다면 해당 파일에 그 사실을 적으세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
