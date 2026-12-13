import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline import run
from store import snapshot


class PipelineRunTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()
        self.catalog = self.root / "data.js"
        images, groups = [], []
        for gid in ("firm-a", "firm-b", "firm-c"):
            quote = "맞춤 생산"
            citation = dict(image_id=gid, page_id="p1", ref=f"{gid}-ref")
            node = dict(citation, text=quote)
            images.append(dict(id=gid, modes={"standard": {"pages": [
                dict(id="p1", structure=[node])
            ]}}))
            fact = dict(id="f1", field="제공 역량", status="확인", value=quote,
                        evidence=[dict(citation, quote=quote)])
            groups.append(dict(
                id=gid, name=gid,
                memberships=[dict(image_id=gid, page_id="p1", role="참가업체")],
                result={"companies": [{"facts": [fact]}]},
            ))
        self.catalog.write_text(
            f"window.REVIEW_IMAGES = {json.dumps(images)};\n"
            f"window.REVIEW_GROUPS = {json.dumps(groups)};\n", encoding="utf-8"
        )
        self.write_json(self.inputs, "scope.json", self.scope("펫푸드", ("firm-a", "firm-b"), "food"))

    def scope(self, field, groups, topic_id):
        return dict(fields=[field], samples=[dict(group_id=gid, field=field) for gid in groups],
                    topics=[dict(id=topic_id, field="공통", fields=[], question="제조 역할은?",
                                 evidence_type="공개 자료", priority=1)])

    def write_json(self, directory, name, data):
        (directory / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def read_json(self, directory, name):
        return json.loads((directory / name).read_text(encoding="utf-8"))

    def register_food(self):
        source = dict(id="public", original_id="original", allowed=True, publisher="공공기관",
                      title="제조 정의", url="https://example.org/manufacturing", scope="제조 정의",
                      location="정의", claim="제품을 생산한다.", field="공통",
                      published_at="2020-01-01", question_ids=["food"])
        case = dict(source, id="history", original_id="historical", case_id="historic",
                    parties=["문서의 유통사", "문서의 제조사"], event_date="2017")
        role = dict(id="manufacturer", kind="role", name="제조 주체", source_ids=["public"])
        self.write_json(self.inputs, "sources.json", [source, case])
        self.write_json(self.inputs, "industry.json", dict(
            areas=[dict(id="food-area", name="펫푸드", field="펫푸드", source_ids=["public"])],
            concepts=[role],
            cases=[dict(id="history-case", case_id="historic", field="펫푸드", source_ids=["history"])],
        ))
        base = dict(id="map-a", group_id="firm-a", field="펫푸드", role_id="manufacturer",
                    fact_id="f1", ref="firm-a-ref", reason="맞춤 생산 표기")
        proposal = dict(
            id="possible", group_id="firm-a", edge_id="map-a", source_ids=["public"],
            condition="사양 확인 후", need="생산 검토", partner="제조사", plan="생산 협의",
            reason="맞춤 생산 안내", uncertainty="수요 미확인", question="사양은?",
            change="신규", delta="조건 검토",
            applicability=[dict(edge_id="map-a", source_id="public", field="공통",
                                scope="제조 정의", status="적용", reason="제조 정의를 사용")],
        )
        self.write_json(self.inputs, "mappings.json", dict(
            mappings=[base, dict(base, id="map-b", group_id="firm-b", ref="firm-b-ref"),
                      dict(base, id="pending-a", role_id="contract", gap="위탁 역할 정의 필요")],
            proposals=[proposal],
        ))
        self.write_json(self.inputs, "reinforcements.json", [])
        return role

    def test_missing_research_blocks_later_stages(self):
        partial = self.root / "partial"
        status = run(self.inputs, partial, self.catalog)

        self.assertEqual([stage["status"] for stage in status["stages"]],
                         ["complete", "complete", "complete", "waiting", "blocked", "blocked", "blocked"])
        self.assertEqual(status, self.read_json(partial, "status.json"))
        self.assertFalse((partial / "06-mapping.json").exists())
        self.assertFalse((partial / "knowledge.sqlite3").exists())
        with self.assertRaises(ValueError):
            run(self.inputs, partial, self.catalog)

    def test_same_registered_inputs_regenerate_the_same_outputs(self):
        self.register_food()
        first, second = self.root / "first", self.root / "second"
        for output in (first, second):
            status = run(self.inputs, output, self.catalog)
            self.assertEqual([stage["status"] for stage in status["stages"]], ["complete"] * 7)
        for name in ("05-industry.json", "06-mapping.json", "graph.json", "compare.json", "status.json"):
            self.assertEqual(self.read_json(first, name), self.read_json(second, name))

        graph = self.read_json(first, "graph.json")
        kinds = {row["id"]: row["kind"] for row in graph["nodes"]}
        edges = {row["id"]: row for row in graph["edges"]}
        required = {"subject", "object", "predicate", "source_ids", "fact_refs",
                    "evidence_type", "ai_generated", "review_state"}
        self.assertTrue(all(required <= row.keys() for row in edges.values()))
        self.assertTrue(all(row["subject"] in kinds and row["object"] in kinds for row in edges.values()))
        self.assertEqual(edges["map-a"]["fact_refs"][0]["group_id"], "firm-a")
        hypotheses = [row for row in edges.values() if row.get("proposal_id") == "possible"]
        self.assertEqual(len(hypotheses), 1)
        self.assertEqual(kinds[hypotheses[0]["object"]], "partner_type")
        self.assertEqual({row["id"] for row in edges.values()
                          if kinds[row["subject"]] in ("actor", "company")
                          and kinds[row["object"]] in ("actor", "company")}, {"history-case"})
        db = snapshot(first / "knowledge.sqlite3")
        self.assertIn("history-case", db["graph"]["edges"])
        self.assertEqual(set(db["decisions"].values()), {"미검토"})

    def test_extension_reuses_final_structure_and_rechecks_old_candidates(self):
        prior, expanded = self.root / "prior", self.root / "expanded"
        role = self.register_food()
        run(self.inputs, prior, self.catalog)
        before = {file.name: file.read_bytes() for file in prior.iterdir()}

        extra = self.root / "extension"
        extra.mkdir()
        self.write_json(extra, "scope.json", self.scope("용품", ("firm-c",), "supplies"))
        self.write_json(extra, "sources.json", [])
        self.write_json(extra, "industry.json", dict(areas=[
            dict(id="supplies-area", name="용품", field="용품", source_ids=["public"])
        ]))
        self.write_json(extra, "mappings.json", dict(mappings=[
            dict(id="map-c", group_id="firm-c", field="용품", role_id="manufacturer",
                 fact_id="f1", ref="firm-c-ref", reason="맞춤 생산 표기"),
        ]))
        self.write_json(extra, "reinforcements.json", [
            dict(candidate_id="pending-a", reason="위탁 제조 근거 보완",
                 concepts=[dict(role, id="contract", name="위탁 제조")])
        ])
        status = run(extra, expanded, self.catalog, previous=prior)

        self.assertEqual([stage["status"] for stage in status["stages"]], ["complete"] * 7)
        self.assertEqual({file.name: file.read_bytes() for file in prior.iterdir()}, before)
        previous_evidence = self.read_json(prior, "04-evidence.json")
        self.assertEqual(self.read_json(expanded, "04-evidence.json"), previous_evidence)
        self.assertEqual({row["id"] for row in self.read_json(expanded, "03-questions.json")["questions"]},
                         {"food", "supplies"})
        seventh = self.read_json(expanded, "07-reinforcement.json")
        self.assertEqual({row["id"] for row in seventh["remapping"]["mapped"]},
                         {"map-a", "map-b", "map-c", "pending-a"})
        compare = self.read_json(expanded, "compare.json")
        self.assertIn("manufacturer", compare["reused"])
        self.assertIn("contract", compare["added"])
        self.assertEqual(compare["unchanged_mappings"], ["map-a", "map-b"])

        third = self.root / "third"
        self.write_json(extra, "reinforcements.json", [])
        self.write_json(extra, "scope.json", dict(fields=[], samples=[], topics=[]))
        self.write_json(extra, "industry.json", {})
        self.write_json(extra, "mappings.json", dict(mappings=[]))
        third_status = run(extra, third, self.catalog, previous=expanded)
        self.assertEqual([stage["status"] for stage in third_status["stages"]], ["complete"] * 7)
        self.assertIn("contract", self.read_json(third, "compare.json")["reused"])

    def test_changed_catalog_or_previous_file_blocks_extension(self):
        self.register_food()
        prior = self.root / "prior"
        run(self.inputs, prior, self.catalog)
        catalog_contents = self.catalog.read_bytes()
        self.catalog.write_bytes(catalog_contents + b"\n")
        changed = run(self.inputs, self.root / "changed", self.catalog, previous=prior)
        self.assertEqual(changed["stages"][0]["status"], "invalid")
        self.assertIn("SHA-256", str(changed["stages"][0]["issues"]))
        self.catalog.write_bytes(catalog_contents)
        (prior / "04-evidence.json").write_text("{}", encoding="utf-8")
        tampered = run(self.inputs, self.root / "tampered", self.catalog, previous=prior)
        self.assertEqual(tampered["stages"][0]["status"], "invalid")
        self.assertIn("04-evidence.json", str(tampered["stages"][0]["issues"]))

    def test_output_cannot_use_input_or_symlink_to_project(self):
        with self.assertRaises(ValueError):
            run(self.inputs, self.inputs / "nested", self.catalog)
        symlink = self.root / "project"
        symlink.symlink_to(Path(__file__).resolve().parent.parent, target_is_directory=True)
        with self.assertRaises(ValueError):
            run(self.inputs, symlink / "pipeline-new", self.catalog)

    def test_bad_registered_input_is_invalid_without_leaving_outputs(self):
        self.register_food()
        self.write_json(self.inputs, "industry.json", [])
        output = self.root / "invalid"
        status = run(self.inputs, output, self.catalog)
        self.assertEqual([stage["status"] for stage in status["stages"]],
                         ["complete", "complete", "complete", "complete", "invalid", "blocked", "blocked"])
        self.assertFalse((output / "05-industry.json").exists())

    def test_null_mapping_row_is_invalid_and_blocks_finalization(self):
        self.register_food()
        self.write_json(self.inputs, "mappings.json", {"mappings": [None]})
        output = self.root / "invalid-mapping"
        status = run(self.inputs, output, self.catalog)
        self.assertEqual([stage["status"] for stage in status["stages"]],
                         ["complete"] * 5 + ["invalid", "blocked"])
        self.assertEqual(status, self.read_json(output, "status.json"))
        self.assertFalse((output / "06-mapping.json").exists())
        self.assertFalse((output / "knowledge.sqlite3").exists())

    def test_extension_revokes_explicitly_held_inherited_claim(self):
        self.register_food()
        prior = self.root / "prior"
        run(self.inputs, prior, self.catalog)
        before = {file.name: file.read_bytes() for file in prior.iterdir()}
        sources = self.read_json(self.inputs, "sources.json")
        sources[0]["allowed"] = False
        self.write_json(self.inputs, "sources.json", sources)
        self.write_json(self.inputs, "industry.json", {})
        self.write_json(self.inputs, "mappings.json", {"mappings": []})
        output = self.root / "revoked"
        status = run(self.inputs, output, self.catalog, previous=prior)
        self.assertEqual([stage["status"] for stage in status["stages"]], ["complete"] * 7)
        evidence = self.read_json(output, "04-evidence.json")
        self.assertNotIn("public", evidence["claims"])
        self.assertNotIn("public", evidence["links"])
        self.assertIn("public", {row["id"] for row in evidence["holds"]})
        self.assertIn("original", evidence["originals"])
        industry = self.read_json(output, "05-industry.json")
        self.assertNotIn("manufacturer", {row["id"] for row in industry["concepts"]})
        self.assertIn("manufacturer", {row["id"] for row in industry["holds"]})
        self.assertEqual(self.read_json(output, "06-mapping.json")["mapped"], [])
        self.assertEqual(status, self.read_json(output, "status.json"))
        self.assertEqual(before, {file.name: file.read_bytes() for file in prior.iterdir()})
