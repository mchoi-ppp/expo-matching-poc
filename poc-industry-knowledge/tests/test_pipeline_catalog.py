import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline_catalog import analyze, catalog_manifest, derive_questions


class PipelineCatalogTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "data.js"
        images = []
        groups = []
        for number in range(1, 4):
            image, page, ref = f"i{number}", f"p{number}", f"rp{number}"
            quote = f"제공 역량 {number}"
            node = dict(ref=ref, image_id=image, page_id=page, text=quote)
            images.append(dict(id=image, modes={"standard": {"pages": [
                dict(id=page, structure=[node])
            ]}}))
            citation = dict(image_id=image, page_id=page, ref=ref, quote=quote)
            fact = dict(id="f1", field="제공 역량", status="확인",
                        evidence=[citation, dict(citation, quote="다른 내용"),
                                  dict(citation, quote="제공 역량")])
            groups.append(dict(
                id=f"g{number}",
                memberships=[dict(image_id=image, page_id=page, role="참가업체")],
                result={"companies": [{"facts": [fact]}]},
            ))
        self.write_catalog(images, groups)

    def write_catalog(self, images, groups):
        self.path.write_text(
            f"window.REVIEW_IMAGES = {json.dumps(images)};\n"
            f"window.REVIEW_GROUPS = {json.dumps(groups)};\n",
            encoding="utf-8",
        )

    def test_questions_preserve_group_context(self):
        topic = dict(id="food-capacity", field="펫푸드", question="어떤 역량이 필요한가?",
                     evidence_type="업계 공개 자료", fields=["제공 역량"], priority=1)
        scope = dict(fields=["펫푸드", "반려동물 용품"], samples=[
            dict(group_id="g1", field="펫푸드"),
            dict(group_id="g2", field="반려동물 용품"),
            dict(group_id="g3", field=None),
        ], topics=[
            topic,
            dict(topic, id="common", field="공통", fields=[]),
            dict(topic, id="missing", fields=["명시된 니즈"]),
        ])

        manifest = catalog_manifest(self.path)
        analysis = analyze(manifest, scope)
        questions = derive_questions(analysis, scope)["questions"]

        self.assertEqual(manifest["groups"], ["g1", "g2", "g3"])
        self.assertEqual(len(manifest["documents"]), 3)
        self.assertEqual({(issue["group_id"], issue["reason"]) for issue in manifest["issues"]},
                         {("g1", "mismatch"), ("g2", "mismatch"), ("g3", "mismatch")})
        self.assertEqual(analysis["clues"][0]["fact_id"], "f1")
        self.assertEqual({(x["group_id"], x["ref"]) for x in analysis["clues"]},
                         {("g1", "rp1"), ("g2", "rp2")})
        self.assertEqual(analysis["clues"][0]["field"], "제공 역량")
        self.assertEqual(analysis["clues"][0]["industry_field"], "펫푸드")
        self.assertEqual(analysis["clues"][0]["quote_pointers"][0]["citation_index"], 0)
        self.assertEqual([item["citation_index"] for item in analysis["clues"][0]["quote_pointers"]],
                         [0, 2])
        self.assertEqual([(group["group_id"], group["field"]) for group in analysis["groups"]],
                         [("g1", "펫푸드"), ("g2", "반려동물 용품"), ("g3", None)])
        self.assertIn("unclassified_sample", {gap["reason"] for gap in analysis["gaps"]})
        self.assertEqual(questions[0]["id"], "food-capacity")
        self.assertEqual(questions[0]["clue_refs"],
                         [{"group_id": "g1", "fact_id": "f1", "ref": "rp1"}])
        self.assertEqual(questions[1]["clue_refs"], [])
        self.assertEqual(questions[1]["scope"], "industry")
        self.assertEqual(questions[2]["clue_refs"], [])
        self.assertEqual(questions[2]["gaps"][0]["reason"], "no_matching_clues")
        self.assertNotIn("제공 역량 1", json.dumps(questions, ensure_ascii=False))

    def test_analysis_rejects_changed_snapshot(self):
        manifest = catalog_manifest(self.path)
        self.path.write_text(self.path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            analyze(manifest, dict(fields=[], samples=[], topics=[]))

    def test_questions_reject_duplicate_topic_ids(self):
        topic = dict(id="common", field="공통", question="어떤 역량이 필요한가?",
                     evidence_type="업계 공개 자료", fields=[], priority=1)
        scope = dict(fields=["펫푸드"], samples=[], topics=[topic, dict(topic, priority=2)])
        with self.assertRaisesRegex(ValueError, "Duplicate research topic ID: common"):
            derive_questions(dict(clues=[], gaps=[]), scope)

    def test_analysis_withholds_refs_with_multiple_locations(self):
        ref = "shared-ref"
        images = []
        memberships = []
        citations = []
        for number in range(2):
            image, page = f"i{number}", f"p{number}"
            node = dict(ref=ref, image_id=image, page_id=page, text="제공 역량")
            images.append(dict(id=image, modes={"standard": {"pages": [
                dict(id=page, structure=[node])
            ]}}))
            memberships.append(dict(image_id=image, page_id=page, role="참가업체"))
            citations.append(dict(ref=ref, image_id=image, page_id=page, quote="제공 역량"))
        fact = dict(id="f1", field="제공 역량", status="확인", evidence=citations)
        self.write_catalog(images, [
            dict(id="g1", memberships=memberships, result={"companies": [{"facts": [fact]}]})
        ])
        scope = dict(fields=["펫푸드"], samples=[dict(group_id="g1", field="펫푸드")], topics=[
            dict(id="food-capacity", field="펫푸드", question="어떤 역량이 필요한가?",
                 evidence_type="업계 공개 자료", fields=["제공 역량"], priority=1),
        ])
        analysis = analyze(catalog_manifest(self.path), scope)

        self.assertEqual(analysis["clues"], [])
        gap = analysis["gaps"][0]
        self.assertEqual((gap["group_id"], gap["fact_id"], gap["ref"], gap["reason"]),
                         ("g1", "f1", ref, "ambiguous_quote_location"))
        self.assertEqual([(item["image_id"], item["page_id"]) for item in gap["quote_pointers"]],
                         [("i0", "p0"), ("i1", "p1")])
        question = derive_questions(analysis, scope)["questions"][0]
        self.assertEqual(question["clue_refs"], [])
        self.assertEqual(question["gaps"], [gap])
