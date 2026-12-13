"""Local command-line entry point for refreshing, auditing, and reviewing knowledge."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from audit import summarize
from store import refresh, snapshot
from web import serve


_ROOT = Path(__file__).resolve().parent
_LEGACY = _ROOT.parent / "poc-catalog-analysis"
_CATALOG = _LEGACY / "review" / "full" / "assets" / "data.js"
_INPUTS = _ROOT / "inputs" / "pet"
_DB = _ROOT / "local" / "knowledge.sqlite3"


def _add_paths(parser):
    parser.add_argument("--inputs", type=Path, default=_INPUTS, help="조사 입력 디렉터리")
    parser.add_argument("--db", type=Path, default=_DB, help="로컬 SQLite 경로")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="산업 지식 검토 도구")
    commands = parser.add_subparsers(dest="command", required=True)
    _add_paths(commands.add_parser("refresh", help="카탈로그와 조사 입력을 DB에 반영"))
    _add_paths(commands.add_parser("audit", help="저장된 근거와 완료 기준 집계"))
    server = commands.add_parser("serve", help="127.0.0.1에서 로컬 검토 화면 열기")
    _add_paths(server)
    server.add_argument("--port", type=int, default=8765, help="로컬 포트 (기본 8765)")
    args = parser.parse_args(argv)
    try:
        if args.command == "refresh":
            if args.db.resolve().is_relative_to(_LEGACY.resolve()):
                raise ValueError("SQLite 파일은 기존 카탈로그 분석 경로 밖에 두세요.")
            args.db.parent.mkdir(parents=True, exist_ok=True)
            refresh(args.db, _CATALOG, args.inputs)
            print(f"카탈로그와 조사 입력을 저장했습니다. {args.db}")
            return 0
        if args.command == "serve":
            serve(args.db, args.inputs, args.port)
            return 0
        targets = json.loads((args.inputs / "targets.json").read_text(encoding="utf-8"))
        report = summarize(snapshot(args.db), targets)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["passed"] else 1
    except (OSError, sqlite3.Error, ValueError, KeyError) as exc:
        print(f"작업을 완료하지 못했습니다. {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
