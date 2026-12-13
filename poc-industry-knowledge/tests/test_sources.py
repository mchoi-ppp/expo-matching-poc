import unittest

from sources import index_sources


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.row = {
            "id": "source-a",
            "original_id": "original-a",
            "publisher": "가상 연구기관",
            "title": "가상 보고서",
            "url": "https://example.test/report",
            "checked_at": "2026-12-13",
            "scope": "한국 펫푸드 제조사",
            "location": "3장 2절",
            "claim": "가상 조건을 확인했다.",
            "allowed": True,
            "field": "펫푸드",
        }

    def test_original_and_limits(self):
        rows = [dict(self.row, id=str(i), original_id=str(i)) for i in range(50)]
        copies = rows + [dict(rows[0], id="translation", allowed=False)]
        result = index_sources(copies)
        self.assertEqual(len(result["originals"]), 50)
        self.assertEqual(result["originals"]["0"]["claim_ids"], ["0", "translation"])
        self.assertTrue(result["claims"]["0"]["usable"])
        blocked = result["claims"]["translation"]
        self.assertFalse(blocked["usable"])
        self.assertEqual(blocked["url"], self.row["url"])
        self.assertEqual(blocked["location"], self.row["location"])
        self.assertNotIn("claim", blocked)
        self.assertNotIn("title", blocked)
        with self.assertRaises(ValueError):
            index_sources(copies + [dict(self.row, id="extra", original_id="51")])

    def test_evidence_requirements(self):
        for changes in (
            {"allowed": "yes"}, {"publisher": ""}, {"title": " "},
            {"url": "javascript:alert(0)"}, {"url": "https:///report"},
            {"checked_at": ""}, {"checked_at": "2026-02-30"},
            {"scope": ""}, {"location": ""}, {"claim": ""}, {"field": ""},
        ):
            with self.subTest(changes=changes):
                claim = index_sources([dict(self.row, **changes)])["claims"]["source-a"]
                self.assertFalse(claim["usable"])
                self.assertTrue(claim["reason"])
        published = dict(self.row, checked_at="", published_at="2024-01-01")
        self.assertTrue(index_sources([published])["claims"]["source-a"]["usable"])

    def test_current_status_requires_its_own_as_of_date(self):
        status = dict(self.row, current_status=True, claim="A는 현재 B의 독점 유통사다.")
        for row in (status, dict(status, as_of="2026-02-30"),
                    dict(status, published_at="2026-12-01")):
            with self.subTest(row=row):
                claim = index_sources([row])["claims"]["source-a"]
                self.assertFalse(claim["usable"])
                self.assertIn("적용일", claim["reason"])

        dated = dict(status, as_of="2026-12-01")
        claim = index_sources([dated])["claims"]["source-a"]
        self.assertTrue(claim["usable"])
        self.assertTrue(claim["current_status"])
        self.assertEqual(claim["as_of"], "2026-12-01")

        general = index_sources([self.row])["claims"]["source-a"]
        self.assertTrue(general["usable"])
        self.assertFalse(general["current_status"])
        invalid_flag = dict(dated, current_status="true")
        self.assertFalse(index_sources([invalid_flag])["claims"]["source-a"]["usable"])

    def test_conflict_only_excludes_the_affected_claim(self):
        rows = [dict(self.row, conflict=True), dict(self.row, id="unrelated")]
        result = index_sources(rows)
        self.assertFalse(result["claims"]["source-a"]["usable"])
        self.assertEqual(result["claims"]["source-a"]["claim"], self.row["claim"])
        self.assertTrue(result["claims"]["unrelated"]["usable"])
        self.assertEqual(len(result["originals"]), 1)

    def test_case_requires_usable_source_parties_and_event_date(self):
        case = dict(self.row, case_id="case-1", parties=["업체 A", "업체 B"],
                    event_date="2025-06-18")
        self.assertTrue(index_sources([case])["claims"]["source-a"]["case_eligible"])
        year_only = dict(case, event_date="2017")
        self.assertTrue(index_sources([year_only])["claims"]["source-a"]["case_eligible"])
        for changes in (
            {"case_id": ""}, {"parties": ["업체 A"]}, {"parties": ["A", " a "]},
            {"parties": "업체 A, 업체 B"}, {"event_date": ""},
            {"event_date": "2025-02-30"}, {"event_date": "0000"},
            {"conflict": True}, {"allowed": False},
        ):
            with self.subTest(changes=changes):
                claim = index_sources([dict(case, **changes)])["claims"]["source-a"]
                self.assertFalse(claim["case_eligible"])

    def test_missing_identifiers_and_duplicate_claim_ids_are_rejected(self):
        for rows in ([dict(self.row, id="")], [dict(self.row, original_id="")],
                     [self.row, dict(self.row, original_id="other")]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                index_sources(rows)
