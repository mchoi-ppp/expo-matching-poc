#!/usr/bin/env python3
"""설계 문서와 코드의 동기화 상태를 확인합니다. 경고만 하고 실패시키지 않습니다.

설계 문서는 draw.io 파일(.drawio)입니다. 첫 페이지에 id가 "meta"인 도형이 있고,
그 도형의 속성(draw.io에서 도형 선택 후 Ctrl+M)에 동기화 정보가 들어 있습니다.
    covers         문서가 다루는 파일 경로 (줄바꿈으로 구분, 저장소 루트 기준)
    reviewed_hash  covers 파일 내용의 지문
    doc_title      문서 제목

코드가 바뀌면 지문이 달라지고, 문서를 검토한 뒤 --stamp로 지문을 갱신해야 경고가 사라집니다.

사용법:
    python3 scripts/check_design_docs.py              # 전체 상태 보고
    python3 scripts/check_design_docs.py --stamp DOC  # 문서를 검토했음을 기록
    python3 scripts/check_design_docs.py --hook       # Claude Code PostToolUse hook 용 (stdin JSON)
"""

import argparse
import base64
import hashlib
import html
import json
import re
import sys
import urllib.parse
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DESIGN_DIRS = [REPO / "docs/design", *sorted(REPO.glob("poc-*/docs/design"))]
META_RE = re.compile(r"<object\b[^>]*\bid=\"meta\"[^>]*>", re.S)


def _decompress(payload):
    """압축 저장된 draw.io 페이지(base64+deflate+URL 인코딩)를 풉니다."""
    raw = zlib.decompress(base64.b64decode(payload), -15)
    return urllib.parse.unquote(raw.decode("utf-8"))


def _meta_tag(text):
    match = META_RE.search(text)
    if match:
        return match
    # draw.io 앱이 압축해서 저장했다면 각 페이지를 풀어서 찾습니다. 읽기만 가능합니다.
    for body in re.findall(r"<diagram\b[^>]*>([^<]+)</diagram>", text):
        try:
            match = META_RE.search(_decompress(body.strip()))
        except Exception:
            continue
        if match:
            return match
    return None


def _attr(tag, name):
    match = re.search(rf'\b{name}="([^"]*)"', tag)
    return html.unescape(match.group(1)) if match else ""


def parse_doc(path):
    """meta 도형에서 title, covers, reviewed_hash를 읽습니다. 외부 라이브러리를 쓰지 않습니다."""
    text = path.read_text(encoding="utf-8")
    match = _meta_tag(text)
    meta = {"title": path.stem, "covers": [], "reviewed_hash": ""}
    if not match:
        return None, text, meta
    tag = match.group(0)
    meta["title"] = _attr(tag, "doc_title") or path.stem
    meta["covers"] = [c.strip() for c in _attr(tag, "covers").splitlines() if c.strip()]
    meta["reviewed_hash"] = _attr(tag, "reviewed_hash")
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
    return sorted(p for d in DESIGN_DIRS for p in d.rglob("*.drawio"))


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
    if match is None or match.group(0) not in text:
        sys.exit(f"meta 도형을 찾지 못했습니다(압축 저장이면 draw.io에서 '압축' 옵션을 끄세요): {doc}")
    if not meta["covers"]:
        sys.exit(f"covers가 비어 있습니다: {doc}")
    new_hash = fingerprint(meta["covers"])
    tag = match.group(0)
    if re.search(r'\breviewed_hash="[^"]*"', tag):
        new_tag = re.sub(r'\breviewed_hash="[^"]*"', f'reviewed_hash="{new_hash}"', tag)
    else:
        new_tag = tag[:-1] + f' reviewed_hash="{new_hash}">'
    doc.write_text(text.replace(tag, new_tag, 1), encoding="utf-8")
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
