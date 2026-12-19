"""Prepare an isolated Cloudflare bundle from the current review workspace."""

import argparse
import json
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path


ROOT = Path(__file__).resolve().parent
MODULES = ("cloudflare", "cloud_review", "web", "pipeline_web", "pipeline_diagram",
           "store", "audit", "catalog", "reasoning", "graph", "sources")


def build(output):
    output.mkdir(parents=True, exist_ok=True)
    public = output / "public"
    public.mkdir(exist_ok=True)
    paths = [ROOT / "style.css"]
    paths += sorted((ROOT / "inputs/pet").rglob("*.json"))
    legacy = ROOT.parent / "poc-catalog-analysis/review/full/assets"
    paths += [legacy / "data.js"] + sorted((legacy / "evidence").glob("*.jpg"))
    for name in ("food", "supplies"):
        run = ROOT / "local/pipeline" / name
        if not (run / "knowledge.sqlite3").is_file():
            raise ValueError(f"먼저 파이프라인을 실행하세요: {name}")
        paths += sorted(run.glob("*.json")) + [run / "knowledge.sqlite3"]
    source = ROOT / "local/knowledge.sqlite3"
    if not source.is_file():
        raise ValueError("먼저 app.py refresh로 검토 DB를 생성하세요.")
    with tempfile.TemporaryDirectory() as tmp:
        backup = Path(tmp) / "knowledge.sqlite3"
        with closing(sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(backup)) as dest:
                src.backup(dest)
        with zipfile.ZipFile(public / "seed.zip", "w", compression=zipfile.ZIP_DEFLATED) as archive:
            archive.write(backup, "poc-industry-knowledge/local/knowledge.sqlite3")
            for path in paths:
                archive.write(path, path.relative_to(ROOT.parent),
                              compress_type=zipfile.ZIP_STORED if path.suffix == ".jpg" else zipfile.ZIP_DEFLATED)
    for name in MODULES:
        shutil.copy2(ROOT / f"{name}.py", output / f"{name}.py")
    config = {
        "name": "poc-industry-knowledge", "main": "cloudflare.py",
        "compatibility_date": "2026-12-06",
        "compatibility_flags": ["python_workers", "disable_python_external_sdk"],
        "workers_dev": False, "preview_urls": False,
        "assets": {"directory": "./public", "binding": "ASSETS", "run_worker_first": True},
        "durable_objects": {"bindings": [{"name": "REVIEW", "class_name": "ReviewWorkspace"}]},
        "migrations": [{"tag": "v1", "new_sqlite_classes": ["ReviewWorkspace"]}],
    }
    target = output / "wrangler.json"
    target.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="현재 검토 자료로 비공개 Worker를 준비합니다.")
    parser.add_argument("--output", type=Path, default=ROOT / ".wrangler/cloud")
    args = parser.parse_args()
    print(build(args.output.resolve()))
