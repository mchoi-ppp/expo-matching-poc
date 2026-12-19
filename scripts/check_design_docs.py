#!/usr/bin/env python3
"""설계 문서와 코드의 동기화 상태를 확인합니다. 경고만 하고 실패시키지 않습니다.

문서 frontmatter 형식:
    ---
    title: ...
    covers:
      - poc-industry-knowledge/cloud_review.py
    reviewed_hash: <해시>
    ---

reviewed_hash는 covers에 적힌 파일 내용의 지문입니다. 코드가 바뀌면 지문이 달라지고,
문서를 검토한 뒤 --stamp로 지문을 갱신해야 경고가 사라집니다.

사용법:
    python3 scripts/check_design_docs.py              # 전체 상태 보고
    python3 scripts/check_design_docs.py --stamp DOC  # 문서를 검토했음을 기록
    python3 scripts/check_design_docs.py --hook       # Claude Code PostToolUse hook 용 (stdin JSON)
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DESIGN_DIRS = [REPO / "docs/design", *sorted(REPO.glob("poc-*/docs/design"))]


def parse_doc(path):
    """frontmatter에서 title, covers, reviewed_hash를 읽습니다. 외부 라이브러리를 쓰지 않습니다."""
    text = path.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not match:
        return None, text, {"title": path.stem, "covers": [], "reviewed_hash": ""}
    meta = {"title": path.stem, "covers": [], "reviewed_hash": ""}
    in_covers = False
    for line in match.group(1).splitlines():
        if line.startswith("covers:"):
            in_covers = True
            continue
        if in_covers and line.startswith("  - "):
            meta["covers"].append(line[4:].strip())
            continue
        in_covers = False
        if line.startswith("title:"):
            meta["title"] = line.split(":", 1)[1].strip()
        elif line.startswith("reviewed_hash:"):
            meta["reviewed_hash"] = line.split(":", 1)[1].strip()
    return match, text, meta


def fingerprint(covers):
    digest = hashlib.sha256()
    for rel in sorted(covers):
        digest.update(rel.encode("utf-8") + b"\0")
        path = REPO / rel
        digest.update(path.read_bytes() if path.is_file() else b"MISSING")
        digest.update(b"\0")
    return digest.hexdigest()[:16]


def all_docs():
    return sorted(p for d in DESIGN_DIRS for p in d.rglob("*.md") if p.name != "README.md")


def status(path):
    _, _, meta = parse_doc(path)
    missing = [c for c in meta["covers"] if not (REPO / c).is_file()]
    current = fingerprint(meta["covers"]) if meta["covers"] else ""
    if not meta["covers"]:
        state = "covers 없음"
    elif not meta["reviewed_hash"]:
        state = "미검토"
    elif meta["reviewed_hash"] != current:
        state = "코드 변경됨"
    else:
        state = "동기화됨"
    return meta, state, missing


def report():
    warned = 0
    for doc in all_docs():
        meta, state, missing = status(doc)
        rel = doc.relative_to(REPO)
        if state == "동기화됨":
            print(f"OK    {rel}")
            continue
        warned += 1
        print(f"WARN  {rel}: {state}")
        for item in missing:
            print(f"      누락된 파일: {item}")
    if warned:
        print(f"\n{warned}개 문서를 검토하세요. 검토 후에는 --stamp <문서>로 기록합니다.")
    return 0


def stamp(target):
    doc = Path(target)
    if not doc.is_absolute():
        doc = (REPO / target).resolve()
    match, text, meta = parse_doc(doc)
    if match is None:
        sys.exit(f"frontmatter가 없습니다: {doc}")
    if not meta["covers"]:
        sys.exit(f"covers가 비어 있습니다: {doc}")
    new_hash = fingerprint(meta["covers"])
    block = match.group(1)
    if "reviewed_hash:" in block:
        block = re.sub(r"^reviewed_hash:.*$", f"reviewed_hash: {new_hash}", block, flags=re.M)
    else:
        block = block + f"\nreviewed_hash: {new_hash}"
    doc.write_text(text.replace(match.group(1), block, 1), encoding="utf-8")
    print(f"기록: {doc.relative_to(REPO)} -> {new_hash}")
    return 0


def hook():
    """PostToolUse hook: 편집된 파일이 어느 문서의 covers에 있으면 Claude에게 알려줍니다."""
    try:
        event = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    file_path = (event.get("tool_input") or {}).get("file_path", "")
    if not file_path:
        return 0
    try:
        rel = str(Path(file_path).resolve().relative_to(REPO))
    except ValueError:
        return 0
    affected = []
    for doc in all_docs():
        _, _, meta = parse_doc(doc)
        if rel in meta["covers"]:
            affected.append(str(doc.relative_to(REPO)))
    if not affected:
        return 0
    message = (
        f"설계 문서 동기화 확인: {rel} 를 수정했습니다. 다음 문서가 이 코드를 다룹니다: "
        + ", ".join(affected)
        + ". 문서 내용이 바뀐 코드와 맞는지 확인하고, 맞으면 "
        "`python3 scripts/check_design_docs.py --stamp <문서>`로 기록하세요."
    )
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PostToolUse", "additionalContext": message}}, ensure_ascii=False))
    return 0


def main():
    parser = argparse.ArgumentParser(description="설계 문서와 코드의 동기화 상태를 확인합니다.")
    parser.add_argument("--stamp", metavar="DOC", help="문서를 검토했음을 기록합니다.")
    parser.add_argument("--hook", action="store_true", help="Claude Code hook 모드로 실행합니다.")
    args = parser.parse_args()
    if args.hook:
        return hook()
    if args.stamp:
        return stamp(args.stamp)
    return report()


if __name__ == "__main__":
    sys.exit(main())
