import unittest
from pathlib import Path

from catalog import read_catalog
from graph import assemble
from reasoning import evaluate, support_ids
from sources import index_sources


LEFU = "co-48c5e1d53055"
DISCOUNT = "co-3e87da816d13"
PAST_PARTNERSHIP = "co-f698b953921b"


class ReasoningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = read_catalog(Path("../poc-catalog-analysis/review/full/assets/data.js"))

    def setUp(self):
        self.sources = [
            dict(id=sid, original_id=sid, publisher="가상 출처", title="가상 자료",
                 url=f"https://example.test/{sid}", checked_at="2026-12-13",
                 scope="가상 펫푸드 공급자", claim="가상의 협력 방식", location="표 1",
                 field="펫푸드", allowed=True)
            for sid in ("source-a", "source-b")
        ]
        self.offer = dict(id="offer", subject="actor", predicate="has_role", object="role",
                          group_id=LEFU, field="펫푸드", product="product", period="카탈로그 시점",
                          fact_ids=["f5"])
        self.proposals = [
            dict(id=pid, group_id=LEFU, edge_id="offer", source_ids=[sid],
                 condition="사양 확인 후", need="생산 공정 검토", partner="펫푸드 브랜드",
                 plan="공정 협의", reason="맞춤 생산 조건과 연결", uncertainty="세부 공정 미확인",
                 question="설계 담당은?", change="조건 구체화", delta="설계 주체 조건 추가",
                 applicability=[dict(edge_id="offer", source_id=sid, field="펫푸드",
                                     scope="가상 펫푸드 공급자", status="적용", reason="설계 담당 역할")])
            for pid, sid in (("dependent", "source-a"), ("independent", "source-b"))
        ]
        self.knowledge = dict(
            entities=[dict(id="actor", name="LEFU", kind="actor", group_id=LEFU)],
            concepts=[
                dict(id="role", name="제조사", kind="role", group_id=LEFU, fact_ids=["f4"]),
                dict(id="product", name="맞춤 생산 제품", kind="product", group_id=LEFU, fact_ids=["f6"]),
            ],
            edges=[self.offer],
            classifications=[dict(group_id=LEFU, field="펫푸드", role="role", edge_id="offer"),
                             dict(group_id=DISCOUNT, reason="역할 검토 필요")],
            proposals=self.proposals,
        )
        self.graph = self.build()
        self.no_public_support = self.build(proposals=[dict(self.proposals[0], source_ids=[])])
        self.only_baseline = self.build(proposals=[], edges=[], classifications=[])

    def build(self, **knowledge):
        return assemble(self.catalog, index_sources(self.sources), {**self.knowledge, **knowledge})

    def test_scope_and_dependency(self):
        before = evaluate(self.graph, {})
        for gid in (DISCOUNT, PAST_PARTNERSHIP, LEFU):
            self.assertFalse(before[gid]["requests"])
        self.assertEqual(len(before[LEFU]["hypotheses"]), 2)
        after = evaluate(self.graph, {"source-a": "보류"})
        self.assertEqual([h["id"] for h in after[LEFU]["hypotheses"]], ["independent"])
        self.assertEqual(after[LEFU]["holds"][0]["id"], "dependent")
        self.assertIn("source-a", after[LEFU]["holds"][0]["reason"])
        for graph in (self.no_public_support, self.only_baseline):
            result = evaluate(graph, {})[LEFU]
            self.assertFalse(result["hypotheses"])
            self.assertTrue(result["baseline"])
            self.assertTrue(result["holds"])

    def test_catalog_dependencies_include_product_and_claim(self):
        support = support_ids(self.graph, "dependent")
        self.assertEqual(set(support["item_ids"]), {"offer", "actor", "role", "product", "source-a"})
        self.assertEqual(set(support["fact_keys"]), {(LEFU, "f4"), (LEFU, "f5"), (LEFU, "f6")})
        result = evaluate(self.graph, {"product": "반려"})[LEFU]
        self.assertFalse(result["hypotheses"])
        self.assertEqual({h["id"] for h in result["holds"]}, {"dependent", "independent"})
        self.assertTrue(all("product" in h["reason"] for h in result["holds"]))

    def test_proposal_checks_catalog_facts_and_public_field(self):
        for replacement in (["f8"], ["f9"], []):
            with self.subTest(fact_ids=replacement):
                # A product description can support scope, but cannot replace evidence
                # that the subject actually has the claimed role.
                graph = self.build(edges=[dict(self.offer, fact_ids=replacement)])
                self.assertFalse(evaluate(graph, {})[LEFU]["hypotheses"])
        self.sources[0]["field"] = "용품"
        result = evaluate(self.build(), {})[LEFU]
        self.assertEqual([h["id"] for h in result["hypotheses"]], ["independent"])
        self.assertIn("source-a", result["holds"][0]["reason"])

    def test_review_and_added_explanation_are_separate(self):
        graph = self.build(proposals=[
            dict(self.proposals[0], change="추가 설명 없음", delta="기존 설명과 같음"),
            dict(self.proposals[1], change="보류", reason="적용 조건이 아직 확인되지 않음"),
        ])
        result = evaluate(graph, {"dependent": "승인"})[LEFU]
        self.assertEqual([h["change"] for h in result["hypotheses"]], ["추가 설명 없음"])
        self.assertEqual(result["hypotheses"][0]["state"], "승인")
        self.assertEqual(result["holds"][0]["id"], "independent")

    def test_proposal_must_reference_public_claim_ids(self):
        for source_ids in (["offer", "source-a"], ["source-a", "absent"], "source-a"):
            with self.subTest(source_ids=source_ids):
                graph = self.build(proposals=[dict(self.proposals[0], source_ids=source_ids)])
                result = evaluate(graph, {})[LEFU]
                self.assertFalse(result["hypotheses"])
                self.assertEqual(result["holds"][0]["id"], "dependent")

    def test_public_applicability_matches_edge_and_claim_scope(self):
        original = self.proposals[0]["applicability"][0]
        wrong_links = [{"status": "과거 한정"}, {"status": "적용 불가"},
                       {"edge_id": "different-edge"}, {"source_id": "source-b"},
                       {"scope": "다른 역할"}, {"field": "용품"}, {"reason": " "}]
        for mismatch in wrong_links:
            with self.subTest(mismatch=mismatch):
                graph = self.build(proposals=[
                    dict(self.proposals[0], applicability=[{**original, **mismatch}]),
                    self.proposals[1],
                ])
                result = evaluate(graph, {})[LEFU]
                self.assertEqual([h["id"] for h in result["hypotheses"]], ["independent"])
                self.assertEqual(result["holds"][0]["id"], "dependent")

    def test_marketing_and_past_partnership_cannot_pass_as_typed_requests(self):
        for gid, fid, intent in ((DISCOUNT, "f6", "소비자 안내"),
                                 (PAST_PARTNERSHIP, "f7", "과거 제휴")):
            with self.subTest(group_id=gid):
                graph = self.build(
                    entities=[dict(id="subject", name="주체", group_id=gid, kind="actor")],
                    concepts=[dict(id="need", name="요청처럼 오해한 내용", kind="need",
                                   group_id=gid, fact_ids=[fid])],
                    edges=[dict(id="forged", group_id=gid, subject="subject", predicate="requests",
                                object="need", fact_ids=[fid], target="협력 업체", content="업체 협력")],
                    request_intents=[dict(group_id=gid, fact_id=fid, intent=intent)],
                    proposals=[], classifications=[],
                )
                result = evaluate(graph, {})[gid]
                self.assertFalse(result["requests"])
                self.assertEqual(result["holds"][0]["id"], "forged")

    def test_basis_hold_checks_reviewed_classification_path(self):
        graph = self.build(proposals=[])
        result = evaluate(graph, {"offer": "반려"})[LEFU]
        self.assertFalse(result["hypotheses"])
        self.assertIn("offer", result["holds"][0]["reason"])
        self.assertIn("반려", result["holds"][0]["reason"])

    def test_explicit_request_requires_target_content_and_scoped_fact(self):
        gid = "g-fixture"
        # Clearly synthetic scoped facts, distinct from the real LEFU citations.
        fixture = {
            "groups": {**self.catalog["groups"], gid: {}},
            "baseline": self.catalog["baseline"],
            "facts": {**self.catalog["facts"],
                      (gid, "f1"): dict(status="확인", field="명시된 니즈", value="제조사에 식품 생산을 의뢰합니다",
                                        evidence=[{"usable": True, "quote": "제조사에 식품 생산을 의뢰합니다"}])},
        }
        req = dict(id="req", group_id=gid, subject="requester", predicate="requests", object="need",
                   fact_ids=["f1"], target="제조사", content="식품 생산 의뢰")
        knowledge = {
            **self.knowledge,
            "edges": [self.offer, req, dict(req, id="ambiguous", target=" "),
                      dict(req, id="mismatch", group_id=LEFU, fact_ids=["f8"])],
            "entities": [*self.knowledge["entities"], dict(id="requester", name="가상 주체", group_id=gid, kind="company")],
            "concepts": [*self.knowledge["concepts"],
                         dict(id="need", name="가상 생산 요청", kind="need", group_id=gid, fact_ids=["f1"])],
            "request_intents": [dict(group_id=gid, fact_id="f1", intent="명시 요청",
                                    target="제조사", content="식품 생산 의뢰",
                                    target_quote="제조사", content_quote="식품 생산을 의뢰합니다")],
        }
        graph = assemble(fixture, index_sources(self.sources), knowledge)
        results = evaluate(graph, {})
        self.assertEqual([r["id"] for r in results[gid]["requests"]], ["req"])
        self.assertFalse(results[LEFU]["requests"])
        self.assertEqual(len(results[LEFU]["hypotheses"]), 2)
        self.assertFalse(evaluate(graph, {"need": "보류"})[gid]["requests"])
        self.assertTrue(evaluate(graph, {})[DISCOUNT]["holds"])
        for intent in ([], [dict(knowledge["request_intents"][0], content_quote="판매를 요청합니다")],
                       [dict(knowledge["request_intents"][0], target_quote="유통업체")]):
            with self.subTest(intent=intent):
                graph = assemble(fixture, index_sources(self.sources), {**knowledge, "request_intents": intent})
                self.assertFalse(evaluate(graph, {})[gid]["requests"])
