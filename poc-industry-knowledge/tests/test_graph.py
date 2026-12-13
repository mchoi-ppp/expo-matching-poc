import unittest

from graph import assemble, resolve


class GraphTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {
            "groups": {"g": {"participant_label": False}, "h": {}},
            "facts": {("g", "f"): {"evidence": [{"usable": True}]},
                      ("h", "f"): {"evidence": [{"usable": False}]}},
            "baseline": [],
        }
        self.sources = {"claims": {"s": {"usable": True}, "conflict": {"usable": False}}}
        self.knowledge = {
            "concepts": [
                dict(id="oem", name="위탁생산", aliases=["OEM", "동음어"], context="주문자 설계",
                     definition="주문자가 설계해 생산을 맡김", source_ids=["s"], related=["odm"]),
                dict(id="odm", name="제조사 설계 생산", aliases=["ODM", "동음어"], context="제조사 설계",
                     definition="제조사가 설계와 생산을 맡음", source_ids=["s"]),
                dict(id="p", name="제품", kind="product", group_id="g", fact_ids=["f"]),
                dict(id="r", name="공급자", kind="role", source_ids=["s"]),
                dict(id="n", name="공급 요청", kind="need", source_ids=["s"]),
            ],
            "entities": [
                dict(id="brand-1", name="동명", kind="brand", group_id="g"),
                dict(id="company-1", name="동명", kind="company", group_id="g"),
            ],
            "edges": [
                dict(id="a", subject="company-1", predicate="operates", object="brand-1",
                     group_id="g", fact_ids=["f"]),
                dict(id="b", subject="brand-1", predicate="offers", object="p",
                     group_id="g", fact_ids=["f"], field="산업", role="r"),
                dict(id="c", subject="r", predicate="typically_needs", object="n", source_ids=["s"]),
            ],
            "classifications": [dict(group_id="g", field="산업", role="r", edge_id="b"),
                                dict(group_id="h", reason="인용 불명")],
            "proposals": [dict(id="draft", group_id="g", edge_id="b")],
        }
        self.graph = self.build()

    def build(self):
        return assemble(self.catalog, self.sources, self.knowledge)

    def test_context(self):
        g = self.graph
        self.assertEqual(resolve(g, "위탁생산", "주문자 설계"), "oem")
        self.assertEqual(resolve(g, "OEM", "주문자 설계"), "oem")
        self.assertEqual(resolve(g, "ODM", "제조사 설계"), "odm")
        self.assertIsNone(resolve(g, "동음어", ""))
        self.assertIsNone(resolve(g, "동음어", "다른 맥락"))
        self.assertEqual(resolve(g, "동음어", "주문자 설계"), "oem")
        self.assertEqual(set(g["entities"]), {"brand-1", "company-1"})
        self.assertFalse(g["catalog"]["groups"]["g"]["participant_label"])
        self.assertTrue(g["classifications"][0]["usable"])
        self.assertEqual(g["classifications"][1]["reason"], "인용 불명")
        self.assertEqual(g["proposals"], self.knowledge["proposals"])
        self.assertFalse(g["issues"])

    def test_direction_and_scope(self):
        a = self.knowledge["edges"][0]
        self.knowledge["edges"] += [
            dict(a, id="wrong", predicate="manufactures"),
            dict(a, id="back", subject="brand-1", object="company-1"),
            dict(a, id="missing", subject="unknown"),
            dict(a, id="old", predicate="partnered_with", period="2022"),
            dict(a, id="req", predicate="requests", object="n"),
            dict(a, id="sale", predicate="sells", object="p", period="2024"),
            dict(a, id="import", predicate="imports", object="p", period="2023"),
            dict(a, id="undated", predicate="sells", object="p"),
        ]
        g = self.build()
        self.assertEqual({i["id"] for i in g["issues"]}, {"wrong", "back", "missing", "undated"})
        self.assertEqual(g["edges"]["import"]["period"], "2023")
        self.assertTrue(g["edges"]["req"]["usable"])
        self.assertEqual(g["edges"]["old"]["predicate"], "partnered_with")

    def test_local_failures(self):
        a = self.knowledge["edges"][0]
        self.knowledge["edges"] += [
            dict(a, id="bad", source_ids=["conflict"]), dict(a, id="lost", fact_ids=["x"]),
            dict(a, id="other", group_id="h"), dict(a, id="none", fact_ids=[]),
        ]
        row = self.knowledge["classifications"][0]
        self.knowledge["classifications"] += [dict(row, group_id="h"), dict(row, edge_id="c")]
        g = self.build()
        self.assertEqual({k for k, e in g["edges"].items() if e["usable"]}, {"a", "b", "c"})
        self.assertEqual([r["usable"] for r in g["classifications"]], [True, False, False, False])
        self.knowledge["concepts"][2]["group_id"] = "h"
        g = self.build()
        self.assertFalse(g["concepts"]["p"]["usable"])
        self.assertFalse(g["edges"]["b"]["usable"])
        self.assertFalse(g["classifications"][0]["usable"])
        self.assertTrue(g["edges"]["a"]["usable"])

    def test_duplicate_review_id(self):
        self.knowledge["entities"][0]["id"] = "s"
        with self.assertRaises(ValueError):
            self.build()

    def test_resolve_with_malformed_concept(self):
        self.knowledge["concepts"] += [
            dict(id="unnamed", aliases=["OEM"], context="다른 맥락", source_ids=["s"]),
        ]
        g = self.build()
        self.assertFalse(g["concepts"]["unnamed"]["usable"])
        self.assertEqual(resolve(g, "ODM", "제조사 설계"), "odm")
        self.assertEqual(resolve(g, "OEM", "주문자 설계"), "oem")
        self.assertIsNone(resolve(g, "OEM", ""))
        self.assertIsNone(resolve(g, "OEM", "다른 맥락"))

    def test_resolve_with_malformed_aliases(self):
        for aliases in (None, 42, "X", ["OEM", 42]):
            with self.subTest(aliases=aliases):
                malformed = dict(id="malformed", name="다른 개념", aliases=aliases,
                                 context="다른 맥락", definition="뜻", source_ids=["s"])
                self.knowledge["concepts"].append(malformed)
                g = self.build()
                self.knowledge["concepts"].pop()
                self.assertEqual(resolve(g, "ODM", "제조사 설계"), "odm")
                self.assertIsNone(resolve(g, "X", "다른 맥락"))
                self.assertIsNone(resolve(g, "다른 개념", "다른 맥락"))
                self.assertFalse(g["concepts"]["malformed"]["usable"])
                self.assertIn("malformed", {issue["id"] for issue in g["issues"]})
                if isinstance(aliases, list):
                    self.assertIsNone(resolve(g, "OEM", ""))

    def test_classification_requires_exact_edge_field_and_role(self):
        offer = dict(subject="brand-1", predicate="offers", object="p", group_id="g", fact_ids=["f"])
        self.knowledge["concepts"].append(dict(id="r2", name="구매자", kind="role", source_ids=["s"]))
        edges = [
            dict(offer, id="no-field", role="r"),
            dict(offer, id="no-role", field="산업"),
            dict(offer, id="wrong-field", field="다른 분야", role="r"),
            dict(offer, id="wrong-role", field="산업", role="r2"),
            dict(offer, id="offer-match", field="산업", role="r"),
            dict(offer, id="role-match", predicate="has_role", object="r", field="산업",
                 product="p", period="2026"),
            dict(offer, id="role-mismatch", predicate="has_role", object="r2", role="r",
                 field="산업", product="p", period="2026"),
        ]
        self.knowledge["edges"] += edges
        self.knowledge["classifications"] = [
            dict(group_id="g", field="산업", role="r", edge_id=edge["id"])
            for edge in edges
        ]
        rows = self.build()["classifications"]
        self.assertEqual([row["edge_id"] for row in rows if row["usable"]], ["offer-match", "role-match"])

    def test_role_requires_usable_product_in_scope(self):
        self.knowledge["concepts"] += [
            dict(id="common-p", name="공통 제품", kind="product", group_id=None, source_ids=["s"]),
            dict(id="blocked-p", name="근거 없는 제품", kind="product", group_id="g"),
        ]
        self.knowledge["entities"].append(dict(id="other-p", name="다른 그룹 제품", kind="product", group_id="h"))
        products = {"local": "p", "common": "common-p", "unknown": "unknown-p", "wrong-kind": "r",
                    "blocked": "blocked-p", "other-group": "other-p", "invalid": ["p"], "missing": None}
        self.knowledge["edges"] += [
            dict(id=edge_id, subject="brand-1", predicate="has_role", object="r",
                 group_id="g", fact_ids=["f"], period="2026", product=product)
            for edge_id, product in products.items()
        ]
        edges = self.build()["edges"]
        self.assertEqual({edge_id for edge_id in products if edges[edge_id]["usable"]}, {"local", "common"})
