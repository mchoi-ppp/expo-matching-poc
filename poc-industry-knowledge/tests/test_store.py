import json
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from store import decide, refresh, snapshot


class StoreTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.inputs = Path(folder.name)
        self.catalog = self.inputs / "catalog.js"
        self.db = self.inputs / "test.sqlite"
        self.sources = []
        self.groups = []
        self.images = []
        self.knowledge = {key: [] for key in ("entities", "concepts", "edges", "proposals")}
        for key in ("a", "b"):
            gid = f"group-{key}"
            sid = f"source-{key}"
            eid = f"edge-{key}"
            ref = f"standard/{gid}/p1/1"
            citation = dict(image_id=gid, page_id="p1", ref=ref, quote="맞춤 제조")
            fact = dict(id="f1", field="제공 역량", status="확인", value="맞춤 제조",
                        evidence=[citation, dict(citation, quote="생산 상담")])
            self.groups.append(dict(id=gid, memberships=[dict(image_id=gid, page_id="p1", role="참가업체")],
                                    result={"companies": [{"facts": [fact]}]}))
            element = dict(image_id=gid, page_id="p1", ref=ref, text="맞춤 제조 및 생산 상담")
            self.images.append(dict(id=gid, modes={"standard": {"pages": [{"id": "p1", "structure": [element]}]}}))
            self.sources.append(dict(id=sid, original_id="shared-document", publisher="가상 발행처",
                                     title="가상 자료", url="https://example.test/report",
                                     checked_at="2026-12-13", scope="가상 제조사", claim="설계 협의",
                                     location="표 1", field="펫푸드", allowed=True))
            self.knowledge["entities"].append(dict(id=f"actor-{key}", name="가상 업체", kind="company", group_id=gid))
            self.knowledge["concepts"].append(dict(id=f"product-{key}", name="맞춤 제품", kind="product",
                                                    group_id=gid, fact_ids=["f1"]))
            self.knowledge["edges"].append(dict(id=eid, subject=f"actor-{key}", predicate="offers",
                                                 object=f"product-{key}", group_id=gid,
                                                 field="펫푸드", fact_ids=["f1"]))
            self.knowledge["proposals"].append(dict(
                id=f"proposal-{key}", group_id=gid, edge_id=eid, source_ids=[sid],
                condition="사양 확인 후", need="공정 검토", partner="브랜드", plan="공정 협의",
                reason="설계 협의 필요", uncertainty="공정 미확인", question="설계 담당은?",
                change="신규", delta="설계 단계 추가",
                applicability=[dict(edge_id=eid, source_id=sid, field="펫푸드", scope="가상 제조사",
                                    status="적용", reason="맞춤 생산")],
            ))
        self.write_inputs()

    def write_inputs(self):
        self.catalog.write_text(
            f"window.REVIEW_IMAGES = {json.dumps(self.images)};\n"
            f"window.REVIEW_GROUPS = {json.dumps(self.groups)};\n", encoding="utf-8",
        )
        for name, data in (("sources", self.sources), ("knowledge", self.knowledge)):
            (self.inputs / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")

    def refresh(self):
        refresh(self.db, self.catalog, self.inputs)
        return snapshot(self.db)

    def test_revision(self):
        before = self.refresh()
        rev = before["queue"]["source-a"]["revision"]
        decide(self.db, "source-a", rev, "승인", "시점 확인")
        self.assertEqual(self.refresh()["decisions"]["source-a"], "승인")
        self.sources[0]["claim"] = "다른 적용 조건"
        self.write_inputs()
        after = self.refresh()
        self.assertEqual(after["decisions"]["source-a"], "미검토")
        self.assertEqual(after["queue"]["source-a"]["history"][0]["note"], "시점 확인")
        with self.assertRaises(ValueError):
            decide(self.db, "source-a", rev, "승인", "이전 버전")
        self.assertNotEqual(after["queue"]["proposal-a"]["revision"], before["queue"]["proposal-a"]["revision"])
        self.assertEqual(after["queue"]["proposal-b"]["revision"], before["queue"]["proposal-b"]["revision"])

        self.sources[0]["claim"] = "설계 협의"
        self.write_inputs()
        reverted = self.refresh()
        self.assertEqual(reverted["decisions"]["source-a"], "미검토")
        self.assertNotEqual(reverted["queue"]["source-a"]["revision"], rev)

    def test_scoped_fact_and_decision_dependencies(self):
        before = self.refresh()
        facts = before["graph"]["catalog"]["facts"]
        self.assertEqual(set(facts), {("group-a", "f1"), ("group-b", "f1")})
        self.assertEqual([q["quote"] for q in facts["group-a", "f1"]["evidence"]], ["맞춤 제조", "생산 상담"])
        rev = before["queue"]["source-a"]["revision"]
        decide(self.db, "source-a", rev, "보류", "원문 확인")
        decisions = snapshot(self.db)
        self.assertEqual(decisions["results"]["group-a"]["holds"][0]["id"], "proposal-a")
        self.assertEqual(decisions["results"]["group-b"]["hypotheses"], before["results"]["group-b"]["hypotheses"])
        self.assertEqual(decisions["queue"]["proposal-a"]["revision"], before["queue"]["proposal-a"]["revision"])

        self.groups[0]["result"]["companies"][0]["facts"][0]["evidence"][0]["quote"] = "맞춤"
        self.write_inputs()
        after = self.refresh()
        self.assertNotEqual(after["queue"]["proposal-a"]["revision"], before["queue"]["proposal-a"]["revision"])
        self.assertEqual(after["queue"]["proposal-b"]["revision"], before["queue"]["proposal-b"]["revision"])

    def test_refresh_and_decide_rollback(self):
        before = self.refresh()
        rev = before["queue"]["source-a"]["revision"]
        with patch("store.evaluate", side_effect=RuntimeError("결과 계산 실패")):
            with self.assertRaises(RuntimeError):
                decide(self.db, "source-a", rev, "승인", "저장되지 않을 의견")
        self.assertEqual(snapshot(self.db), before)

        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.executescript("CREATE TRIGGER broken_result BEFORE INSERT ON results "
                               "BEGIN SELECT RAISE(ABORT, 'cannot store results'); END;")
        self.sources[0]["claim"] = "새 주장"
        self.write_inputs()
        with self.assertRaises(sqlite3.IntegrityError):
            self.refresh()
        self.assertEqual(snapshot(self.db), before)

    def test_queue_prioritizes_issues_and_keeps_invalid_links(self):
        self.sources[0]["conflict"] = True
        self.knowledge["edges"][1]["subject"] = "missing-actor"
        self.write_inputs()
        data = self.refresh()
        self.assertEqual(next(iter(data["queue"])), "source-a")
        self.assertIn("충돌", data["queue"]["source-a"]["reason"])
        self.assertIn("주체", data["queue"]["edge-b"]["reason"])
        self.assertEqual(data["graph"]["edges"]["edge-b"]["subject"], "missing-actor")

    def test_request_intent_annotation_changes_revision(self):
        self.groups[1]["result"]["companies"][0]["facts"][0]["field"] = "명시된 니즈"
        self.knowledge["concepts"].append(dict(id="need", name="맞춤 제조 상담", kind="need",
                                              group_id="group-b", fact_ids=["f1"]))
        self.knowledge["edges"].append(dict(id="request", subject="actor-b", predicate="requests",
                                           object="need", group_id="group-b", fact_ids=["f1"],
                                           target="제조사", content="생산 상담"))
        intent = dict(group_id="group-b", fact_id="f1", intent="명시 요청", target="제조사",
                      content="생산 상담", target_quote="맞춤 제조", content_quote="생산 상담")
        self.knowledge["request_intents"] = [intent]
        self.write_inputs()
        before = self.refresh()
        self.assertEqual([row["id"] for row in before["results"]["group-b"]["requests"]], ["request"])
        rev = before["queue"]["request"]["revision"]
        decide(self.db, "request", rev, "승인", "표기 확인")
        intent["target_quote"] = "제조"
        self.write_inputs()
        after = self.refresh()
        self.assertNotEqual(rev, after["queue"]["request"]["revision"])
        self.assertEqual(after["decisions"]["request"], "미검토")
        self.assertEqual(after["queue"]["proposal-a"]["revision"], before["queue"]["proposal-a"]["revision"])

    def test_sqlite_preserves_optional_edge_dependencies(self):
        self.knowledge["concepts"].append(dict(id="role", name="가상 제조사", kind="role",
                                              group_id="group-a", fact_ids=["f1"]))
        self.knowledge["edges"][0]["role"] = "role"
        role_edge = dict(self.knowledge["edges"][0], id="has-role", predicate="has_role",
                         object="role", product="product-a", period="카탈로그 시점")
        self.knowledge["edges"].extend([role_edge, dict(role_edge, id="invalid-role", role="product-a",
                                                       product="missing-product")])
        self.write_inputs()
        data = self.refresh()
        self.assertFalse(data["graph"]["edges"]["invalid-role"]["usable"])
        self.assertEqual(data["graph"]["edges"]["invalid-role"]["product"], "missing-product")
        with closing(sqlite3.connect(self.db)) as conn:
            links = {key: (role, product) for key, role, product in
                     conn.execute("SELECT id, role, product FROM edges")}
            self.assertEqual(links["edge-a"], ("role", None))
            self.assertEqual(links["has-role"], ("role", "product-a"))
            self.assertEqual(links["invalid-role"], (None, None))
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            foreign_keys = {(row[2], row[3]) for row in conn.execute("PRAGMA foreign_key_list(edges)")}
            self.assertTrue({("review_items", "role"), ("review_items", "product")} <= foreign_keys)
