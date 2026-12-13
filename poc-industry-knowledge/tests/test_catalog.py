import json
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from catalog import read_catalog


class CatalogTests(unittest.TestCase):
    def test_snapshot(self):
        c = read_catalog(Path("../poc-catalog-analysis/review/full/assets/data.js"))
        self.assertEqual((len(c["groups"]), len(c["facts"]), len(c["baseline"])), (88, 703, 69))
        self.assertEqual(sum(g["participant_label"] for g in c["groups"].values()), 25)
        self.assertTrue(c["groups"]["co-48c5e1d53055"]["result"]["openai"]["response"])
        evidence = c["facts"]["co-48c5e1d53055", "f5"]["evidence"]
        self.assertEqual(len(evidence), 2)
        self.assertEqual(evidence[0]["ref"], evidence[1]["ref"])
        self.assertNotEqual(evidence[0]["quote"], evidence[1]["quote"])
        self.assertTrue(all(citation["usable"] and citation["preview"] for citation in evidence))
        self.assertEqual(Counter(h["coverage"] for h in c["baseline"]),
                         {"complete": 45, "partial": 20, "missing": 4})

    def test_memberships_and_citations(self):
        ref = "standard/img/p1/4"
        node = dict(ref=ref, image_id="img", page_id="p1",
                    category="table", text="<table><tr><td>역량</td><td>운영</td></tr></table>")
        image = dict(id="img", modes={"standard": {"pages": [
            {"id": "p1", "structure": [node]}, {"id": "p2", "structure": []}
        ]}})
        citation = dict(image_id="img", page_id="p1", ref=ref,
                        quote="역량\n운영", preview="assets/evidence/test.jpg")
        citations = [
            citation, dict(citation, quote="다른 문구"), dict(citation, page_id="p2"),
            dict(citation, ref="standard/img/p1/99"), dict(citation, image_id="other"),
            dict(citation, quote=" "),
        ]
        first = dict(id="first", memberships=[dict(image_id="img", page_id="p1", role="참가업체")],
                     result={"companies": [{"facts": [{"id": "f1", "evidence": citations}]}]})
        second = dict(id="second", memberships=[dict(image_id="img", page_id="p2", role="주요 업체/브랜드")],
                      result={"companies": [{"facts": [{"id": "f1", "evidence": [citation]}]}]})
        third = dict(id="third", memberships=[dict(image_id="img", page_id="p1",
                                                  role="문서에 표시된 관련 업체",
                                                  evidence_reference="standard/img/p1/42")],
                     result={"companies": [{"facts": [{"id": "f1", "evidence": [citation]}]}]})

        c = self.read_fixture([image], [first, second, third])

        self.assertTrue(c["groups"]["first"]["participant_label"])
        self.assertFalse(c["groups"]["second"]["participant_label"])
        self.assertEqual(c["groups"]["second"]["memberships"], second["memberships"])
        evidence = c["facts"]["first", "f1"]["evidence"]
        self.assertEqual([item["usable"] for item in evidence], [True, False, False, False, False, False])
        self.assertEqual(evidence[0], dict(citation, usable=True))
        self.assertEqual(evidence[1]["issue"], "mismatch")
        self.assertEqual(evidence[-1]["issue"], "missing")
        self.assertFalse(c["facts"]["second", "f1"]["evidence"][0]["usable"])
        self.assertFalse(c["facts"]["third", "f1"]["evidence"][0]["usable"])

    def test_duplicate_group_is_rejected(self):
        with self.assertRaises(ValueError):
            self.read_fixture([], [{"id": "same"}, {"id": "same"}])

    def test_extra_javascript_is_rejected(self):
        for payload in ("window.alert('injected');", "window.REVIEW_GROUPS = [];"):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.read_fixture([], [], payload)

    def read_fixture(self, images, groups, suffix=""):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "data.js"
            path.write_text(
                f"window.REVIEW_IMAGES = {json.dumps(images)};\n"
                f"window.REVIEW_GROUPS = {json.dumps(groups)};\n{suffix}",
                encoding="utf-8",
            )
            return read_catalog(path)
