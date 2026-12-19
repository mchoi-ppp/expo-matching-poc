"""Private Python Worker with a SQLite-backed Durable Object review store."""

import asyncio
import io
import zipfile
from pathlib import Path

from workers import DurableObject, Response, WorkerEntrypoint

import pipeline_web
import web
from cloud_review import pack_database, render_request, unpack_database


class ReviewWorkspace(DurableObject):
    def __init__(self, ctx, env):
        super().__init__(ctx, env)
        self.lock = asyncio.Lock()
        self.root = Path("/tmp/industry-review")
        self.db = self.root / "poc-industry-knowledge/local/knowledge.sqlite3"
        self.ready = False
        self.ctx.storage.sql.exec(
            "CREATE TABLE IF NOT EXISTS review_database (id INTEGER PRIMARY KEY, payload TEXT NOT NULL)"
        )

    async def prepare(self):
        if self.ready:
            return
        response = await self.env.ASSETS.fetch("https://seed.invalid/seed.zip")
        if response.status != 200:
            raise RuntimeError("초기 검토 자료를 읽지 못했습니다.")
        raw = await response.bytes()
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            archive.extractall(self.root)
        base = self.root / "poc-industry-knowledge"
        web._STYLE = base / "style.css"
        web._CROPS = self.root / "poc-catalog-analysis/review/full/assets/evidence"
        pipeline_web.LEGACY = self.root / "poc-catalog-analysis/review/full/assets/data.js"
        self.ctx.storage.sql.exec(
            "INSERT OR IGNORE INTO review_database VALUES (1, ?)", pack_database(self.db)
        )
        self.ready = True

    async def fetch(self, request):
        body = (await request.text()).encode("utf-8") if request.method == "POST" else b""
        if len(body) > 65536:
            return Response("양식이 너무 큽니다.", status=413)
        async with self.lock:
            await self.prepare()
            stored = self.ctx.storage.sql.exec("SELECT payload FROM review_database WHERE id = 1").one()
            unpack_database(self.db, stored.payload)
            base = self.root / "poc-industry-knowledge"
            status, headers, content = render_request(
                self.db, base / "inputs/pet", base / "local/pipeline", request.method,
                request.url, dict(request.headers), body, prefix="/industry",
            )
            if request.method == "POST" and status == 303:
                self.ctx.storage.sql.exec(
                    "UPDATE review_database SET payload = ? WHERE id = 1", pack_database(self.db)
                )
            return Response(content, status=status, headers=headers)


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        workspace = self.env.REVIEW.get(self.env.REVIEW.idFromName("pet-review-v1"))
        return await workspace.fetch(request)
