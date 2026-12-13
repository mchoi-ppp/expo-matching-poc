import unittest
from copy import deepcopy

from graph import assemble
from pipeline_mapping import map_catalog, reinforce


class PipelineMappingTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {"groups": {}, "facts": {}, "baseline": []}
        self.analysis = {"groups": [], "clues": [], "gaps": [], "baseline": []}
        for gid, field in (("a", "펫푸드"), ("b", "펫푸드"), ("c", "용품"),
                           ("d", None), ("outside", "펫푸드")):
            self.catalog["groups"][gid] = {"name": gid}
            self.catalog["baseline"].append({"group_id": gid, "coverage": "complete"})
            if gid != "outside":
                self.analysis["groups"].append({"group_id": gid, "field": field})
            if gid != "outside" and field:
                self.add_fact(gid, "f1", field, "제공 역량", "맞춤 생산")
        self.claim = dict(id="public", usable=True, field="공통", scope="제조",
                          industry_wide=True, question_fields=["펫푸드", "용품"])
        self.evidence = dict(claims={"public": self.claim}, links={"public": ["question"]})
        self.role = dict(id="manufacturer", kind="role", name="제조 주체",
                         source_ids=["public"], fields=["펫푸드"])
        self.industry = {"concepts": [self.role], "edges": []}
        self.good = dict(id="good-a", group_id="a", field="펫푸드", role_id="manufacturer",
                         fact_id="f1", ref="a-f1", reason="맞춤 생산을 소개한다.")

    def add_fact(self, gid, fid, industry_field, field, value):
        ref = f"{gid}-{fid}"
        citation = dict(ref=ref, image_id=gid, page_id="p1", usable=True, quote=value)
        self.catalog["facts"][gid, fid] = dict(status="확인", field=field, value=value,
                                               evidence=[citation])
        self.analysis["clues"].append(dict(
            group_id=gid, fact_id=fid, ref=ref, field=field, industry_field=industry_field,
            image_id=gid, page_id="p1",
            quote_pointers=[dict(citation_index=0, image_id=gid, page_id="p1")],
        ))

    def run_mapping(self, mappings, **draft):
        return map_catalog(self.catalog, self.analysis, self.evidence, self.industry,
                           dict(mappings=mappings, **draft))

    def test_mapping_uses_industry_role_and_scoped_quote(self):
        self.analysis["groups"].remove({"group_id": "d", "field": None})
        rows = [
            self.good,
            dict(self.good, id="good-b", group_id="b", ref="b-f1"),
            dict(self.good, id="wrong-field", group_id="c", field="용품", ref="c-f1"),
            dict(self.good, id="unknown", role_id="missing", gap="역할의 공개 정의가 필요하다."),
            dict(self.good, id="wrong-quote", ref="b-f1", gap="다른 그룹의 근거"),
        ]
        before = deepcopy((self.catalog, self.analysis, self.evidence, self.industry, rows))
        result = self.run_mapping(rows)

        self.assertEqual({m["id"] for m in result["mapped"]}, {"good-a", "good-b"})
        self.assertEqual({m["role_id"] for m in result["mapped"]}, {"manufacturer"})
        self.assertEqual({m["id"] for m in result["holds"]},
                         {"wrong-field", "unknown", "wrong-quote"})
        self.assertEqual([c["id"] for c in result["candidates"]], ["unknown"])
        self.assertTrue(all(c.get("reason") for c in result["candidates"]))
        graph = assemble(self.catalog, self.evidence, result["knowledge"])
        self.assertEqual(list(graph["edges"]), ["good-a", "good-b"])
        self.assertFalse(graph["issues"])
        for edge in graph["edges"].values():
            self.assertEqual(edge["predicate"], "has_role")
            self.assertEqual(edge["object"], "manufacturer")
            self.assertEqual(graph["entities"][edge["product"]]["group_id"], edge["group_id"])
            self.assertTrue(edge.get("period"))
        self.assertEqual(result["mapped"][0]["source_ids"], ["public"])
        self.assertEqual(result["mapped"][0]["question_ids"], ["question"])
        self.assertEqual((self.catalog, self.analysis, self.evidence, self.industry, rows), before)

    def test_curator_hold_unclassified_group_and_baseline_scope(self):
        ambiguous = dict(self.good, id="ambiguous", group_id="b", ref="b-f1",
                         status="보류", reason="생산 주체를 확인할 수 없다.", gap="생산 주체")
        unrelated = dict(self.good, id="unrelated", group_id="outside")
        result = self.run_mapping([self.good, ambiguous, unrelated])

        self.assertEqual([m["id"] for m in result["mapped"]], ["good-a"])
        self.assertEqual({r["group_id"] for r in result["holds"]}, {"b", "c", "d"})
        self.assertEqual(next(r for r in result["holds"] if r["group_id"] == "b")["reason"],
                         ambiguous["reason"])
        self.assertEqual({r["group_id"] for r in result["baseline"]}, {"a", "b", "c", "d"})

    def test_rechecks_catalog_quote_pointer_and_public_reference(self):
        self.analysis["clues"][0]["quote_pointers"][0]["citation_index"] = 1
        result = self.run_mapping([self.good])
        self.assertFalse(result["mapped"])
        self.assertTrue(any(r.get("id") == "good-a" for r in result["holds"]))

    def test_unusable_role_does_not_create_a_relationship(self):
        self.role["conflict"] = True
        result = self.run_mapping([self.good])

        self.assertFalse(result["mapped"])
        self.assertFalse(result["knowledge"]["edges"])
        self.assertTrue(any(row.get("id") == "good-a" for row in result["holds"]))

        self.analysis["clues"][0]["quote_pointers"][0]["citation_index"] = 0
        del self.evidence["links"]["public"]
        result = self.run_mapping([self.good])
        self.assertFalse(result["mapped"])
        self.assertTrue(any(r.get("id") == "good-a" for r in result["holds"]))

    def test_uses_existing_reasoning_checks_for_requests_and_proposals(self):
        self.add_fact("a", "f2", "펫푸드", "명시된 니즈", "제조사에 생산을 의뢰합니다")
        intent = dict(group_id="a", fact_id="f2", intent="명시 요청",
                      target="제조사", content="생산 의뢰", target_quote="제조사",
                      content_quote="생산을 의뢰합니다")
        proposal = dict(
            id="possible", group_id="a", edge_id="good-a", source_ids=["public"],
            condition="사양 확인 후", need="생산 공정 검토", partner="펫푸드 브랜드",
            plan="공정 협의", reason="맞춤 생산 조건과 연결", uncertainty="세부 공정 미확인",
            question="설계 담당은?", change="조건 구체화", delta="설계 주체 조건 추가",
            applicability=[dict(edge_id="good-a", source_id="public", field="공통",
                                scope="제조", status="적용", reason="공개 역할 정의를 적용")],
        )
        result = self.run_mapping([self.good], proposals=[proposal], request_intents=[intent])
        self.assertEqual([r["target"] for r in result["requests"]], ["제조사"])
        self.assertEqual([h["id"] for h in result["hypotheses"]], ["possible"])
        self.assertEqual(result["hypotheses"][0]["state"], "미검토")
        bad_result = self.run_mapping(
            [self.good], proposals=[dict(proposal, edge_id="missing")],
            request_intents=[dict(intent, target_quote="유통업체")],
        )
        self.assertFalse(bad_result["requests"])
        self.assertFalse(bad_result["hypotheses"])
        self.assertTrue(any(row.get("id") == "possible" for row in bad_result["holds"]))
        self.assertFalse(any(edge["predicate"] == "requests" for edge in bad_result["knowledge"]["edges"]))

    def test_reinforcement_can_add_supported_meaning_without_replacing_roles(self):
        pending = [
            dict(self.good, id=candidate_id, role_id=role_id, gap="공개 정의를 확인한다.")
            for candidate_id, role_id in (
                ("candidate-new", "new-role"),
                ("candidate-no-proof", "unproven-role"),
                ("candidate-replace", "manufacturer"),
                ("candidate-atomic", "another-role"),
                ("candidate-scope", "wrong-scope"),
            )
        ]
        mapping = self.run_mapping(pending)
        new_role = dict(self.role, id="new-role", name="별도 위탁 제조 역할")
        edits = [
            dict(candidate_id="candidate-new", reason="공개 정의에 따른 역할 추가", concepts=[new_role]),
            dict(candidate_id="candidate-no-proof", reason="근거 없음",
                 concepts=[dict(new_role, id="unproven-role", source_ids=["unknown"])]),
            dict(candidate_id="candidate-replace", reason="정의 변경",
                 concepts=[dict(self.role, name="변경된 역할")]),
            dict(candidate_id="candidate-atomic", reason="역할과 관계 추가",
                 concepts=[dict(new_role, id="another-role")],
                 edges=[dict(id="bad-edge", subject="another-role", object="absent",
                             predicate="related", source_ids=["public"])]),
            dict(candidate_id="candidate-scope", reason="다른 분야의 역할 추가",
                 concepts=[dict(new_role, id="wrong-scope", fields=["용품"])]),
            dict(candidate_id="missing", reason="후보 없음", concepts=[new_role]),
        ]
        original = deepcopy((self.industry, mapping, self.evidence, edits))
        updated = reinforce(self.industry, mapping, self.evidence, edits)

        self.assertEqual({r["candidate_id"] for r in updated["applied"]}, {"candidate-new"})
        self.assertEqual({r["candidate_id"] for r in updated["holds"]},
                         {r["candidate_id"] for r in edits[1:]})
        roles = {r["id"]: r for r in updated["industry"]["concepts"]}
        self.assertEqual(roles["manufacturer"], self.role)
        self.assertEqual(set(roles), {"manufacturer", "new-role"})
        self.assertNotIn("state", roles["new-role"])
        self.assertEqual((self.industry, mapping, self.evidence, edits), original)
        remapped = map_catalog(self.catalog, self.analysis, self.evidence, updated["industry"],
                               {"mappings": pending})
        self.assertNotIn("candidate-new", {r["id"] for r in mapping["mapped"]})
        self.assertIn("candidate-new", {r["id"] for r in remapped["mapped"]})

    def test_reinforcement_adds_public_provenance_and_requires_a_link_to_the_candidate(self):
        pending = dict(self.good, gap="보완 근거가 필요하다.")
        mapping = self.run_mapping([pending])
        self.evidence["claims"]["additional"] = dict(self.claim, id="additional")
        self.evidence["links"]["additional"] = ["question"]
        edit = dict(candidate_id="good-a", reason="같은 역할의 근거 보완",
                    concepts=[{"id": "manufacturer", "source_ids": ["additional"]}])
        updated = reinforce(self.industry, mapping, self.evidence, [edit])
        self.assertEqual(updated["industry"]["concepts"],
                         [dict(self.role, source_ids=["public", "additional"])])
        self.assertEqual(updated["applied"][0]["item_ids"], ["manufacturer"])
        self.assertEqual(updated["holds"], [])

        unrelated = dict(edit, concepts=[dict(self.role, id="unrelated")])
        updated = reinforce(self.industry, mapping, self.evidence, [unrelated])
        self.assertEqual(updated["industry"], self.industry)
        self.assertTrue(updated["holds"][0]["reason"])
