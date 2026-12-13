import unittest

from pipeline_knowledge import derive_industry, register_evidence


QUESTIONS = {"questions": [
    {"id": "common", "field": "공통", "scope": "industry", "scope_fields": ["펫푸드", "용품"]},
    {"id": "food", "field": "펫푸드", "scope": "catalog", "scope_fields": ["펫푸드"]},
    {"id": "supplies", "field": "용품", "scope": "catalog", "scope_fields": ["용품"]},
]}


def claim(claim_id, question_ids=None, **changes):
    return {
        "id": claim_id, "original_id": "public-report", "allowed": True,
        "publisher": "Example publisher", "title": "Industry report",
        "url": "https://example.org/report", "scope": "Report's defined industries",
        "location": "p. 2", "claim": "Published observation", "field": "공통",
        "checked_at": "2026-12-14", "question_ids": question_ids or ["common"],
        **changes,
    }


def role(role_id, source_id, **changes):
    return {"id": role_id, "kind": "role", "name": "제조 주체",
            "source_ids": [source_id], **changes}


class PipelineKnowledgeTests(unittest.TestCase):
    def test_unlinked_or_disallowed_source_cannot_define_a_role(self):
        evidence = register_evidence(QUESTIONS, [
            claim("linked"), claim("old", ["previous-question"]), claim("denied", allowed=False),
        ])
        industry = derive_industry(evidence, {"concepts": [
            role("manufacturer", "linked"), role("unsupported-role", "old"),
        ]})
        self.assertEqual(set(evidence["claims"]), {"linked"})
        self.assertEqual({x["id"] for x in evidence["holds"]}, {"old", "denied"})
        self.assertEqual({x["id"] for x in industry["concepts"]}, {"manufacturer"})
        self.assertEqual({x["id"] for x in industry["holds"]}, {"unsupported-role"})

    def test_links_match_fields_and_originals_count_all_registered_rows(self):
        evidence = register_evidence(QUESTIONS, [
            claim("shared", ["food", "supplies", "food"]),
            claim("specific", ["food", "supplies"], field="용품"),
            claim("wrong", ["food"], field="용품"),
        ])
        self.assertEqual(evidence["links"], {"shared": ["food", "supplies"], "specific": ["supplies"]})
        self.assertEqual(evidence["originals"]["public-report"]["claim_ids"], ["shared", "specific", "wrong"])
        with self.assertRaisesRegex(ValueError, "50"):
            register_evidence(QUESTIONS, [
                claim(str(i), original_id=str(i), allowed=False) for i in range(51)
            ])

    def test_area_general_relation_and_public_case_validate_separately(self):
        evidence = register_evidence(QUESTIONS, [
            claim("food-proof", ["food"]), claim("supply-proof", ["supplies"], field="용품"),
            claim("relationship"),
            claim("trade", case_id="sale", parties=["A", "B"], event_date="2024"),
        ])
        industry = derive_industry(evidence, {
            "areas": [
                {"id": "food", "name": "펫푸드", "field": "펫푸드", "source_ids": ["food-proof"]},
                {"id": "supply", "name": "용품", "field": "용품", "source_ids": ["supply-proof"]},
            ],
            "concepts": [
                role("local-role", "food-proof", fields=["펫푸드"]),
                role("out-of-scope", "food-proof", fields=["용품"]),
                role("local-group", "relationship", group_id="vendor"),
                {"id": "capacity", "name": "생산 설비", "kind": "capability",
                 "source_ids": ["relationship"]},
            ],
            "edges": [
                {"id": "area-link", "predicate": "area_relation", "subject": "food",
                 "object": "supply", "source_ids": ["relationship"]},
                {"id": "general-link", "predicate": "typically_needs", "subject": "local-role",
                 "object": "capacity", "source_ids": ["food-proof"]},
                {"id": "bad-target", "predicate": "typically_needs", "subject": "capacity",
                 "object": "local-role", "source_ids": ["relationship"]},
            ],
            "cases": [
                {"id": "example", "case_id": "sale", "source_ids": ["trade"]},
                {"id": "unsupported", "case_id": "sale", "source_ids": ["relationship"]},
            ],
        })
        edges = {x["id"]: x for x in industry["edges"]}
        self.assertEqual(set(edges), {"area-link", "general-link"})
        self.assertEqual(edges["general-link"]["fields"], ["펫푸드"])
        self.assertEqual(edges["area-link"]["fields"], ["용품", "펫푸드"])
        duplicate = dict(edges["general-link"])
        duplicate.pop("fields")
        repeated = derive_industry(evidence, {"edges": [duplicate]}, industry)
        self.assertEqual(repeated["edges"], industry["edges"])
        self.assertEqual(repeated["holds"], [])
        self.assertEqual({x["id"] for x in industry["cases"]}, {"example"})
        self.assertEqual({x["id"] for x in industry["holds"]},
                         {"out-of-scope", "local-group", "bad-target", "unsupported"})

    def test_rejected_and_out_of_scope_concepts_cannot_be_link_targets(self):
        evidence = register_evidence(QUESTIONS, [claim("common-proof")])
        industry = derive_industry(evidence, {"concepts": [
            role("upstream", "common-proof", related=["broken"]),
            role("broken", "common-proof", related=["missing"]),
            role("food", "common-proof", fields=["펫푸드"], broader=["supplies"]),
            role("supplies", "common-proof", fields=["용품"], related=["general"]),
            role("general", "common-proof"),
        ]})
        self.assertEqual({x["id"] for x in industry["concepts"]}, {"supplies", "general"})
        self.assertEqual({x["id"] for x in industry["holds"]}, {"upstream", "broken", "food"})

    def test_extension_reuses_role_and_holds_id_with_different_meaning(self):
        evidence = register_evidence(QUESTIONS, [claim("first"), claim("second")])
        original = role("manufacturer", "first")
        previous = derive_industry(evidence, {"concepts": [original]})
        industry = derive_industry(evidence, {"concepts": [
            role("manufacturer", "second"),
            role("manufacturer", "second", name="유통 주체"),
        ]}, previous)
        self.assertEqual([x["name"] for x in industry["concepts"]], ["제조 주체"])
        self.assertEqual(industry["concepts"][0]["source_ids"], ["first", "second"])
        self.assertEqual([x["id"] for x in industry["holds"]], ["manufacturer"])
        self.assertEqual(previous["concepts"][0]["source_ids"], ["first"])


if __name__ == "__main__":
    unittest.main()
