import shutil
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from cloud_review import pack_database, render_request, unpack_database
from store import refresh, snapshot


ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://review.example.com"


class CloudReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory()
        cls.seed = Path(cls.directory.name) / "seed.sqlite3"
        refresh(cls.seed, ROOT.parent / "poc-catalog-analysis/review/full/assets/data.js",
                ROOT / "inputs/pet")

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = Path(self.temp.name) / "review.sqlite3"
        shutil.copy2(self.seed, self.db)
        self.item, self.row = next(iter(snapshot(self.db)["queue"].items()))

    def request(self, method="GET", path="/", *, origin=ORIGIN, revision=None):
        fields = {"item": self.item, "revision": revision or self.row["revision"],
                  "state": "승인", "note": "외부 검토 의견"}
        body = urlencode(fields).encode() if method == "POST" else b""
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if origin is not None:
            headers["Origin"] = origin
        return render_request(self.db, ROOT / "inputs/pet", ROOT / "local/pipeline",
                              method, ORIGIN + path, headers, body, prefix="/industry")

    def test_external_page_keeps_links_forms_and_styles_under_prefix(self):
        status, headers, body = self.request()
        self.assertEqual(status, 200)
        html = body.decode()
        self.assertIn('href="/industry/style.css"', html)
        self.assertIn('action="/industry/"', html)
        self.assertIn('href="/industry/group?id=', html)
        self.assertNotIn('href="/group?', html)
        self.assertEqual(headers["Cache-Control"], "no-store")

    def test_external_decision_and_note_survive_database_restore(self):
        status, headers, _ = self.request("POST", "/decisions")
        self.assertEqual(status, 303)
        self.assertTrue(headers["Location"].startswith("/industry/review?item="))
        saved = pack_database(self.db)
        restored = Path(self.temp.name) / "restored.sqlite3"
        unpack_database(restored, saved)
        record = snapshot(restored)["queue"][self.item]
        self.assertEqual(record["state"], "승인")
        self.assertEqual(record["note"], "외부 검토 의견")
        self.assertEqual(len(record["history"]), 1)

    def test_other_missing_and_lookalike_origins_cannot_save(self):
        for origin in (None, "https://other.example.com", ORIGIN + ".attacker.example"):
            with self.subTest(origin=origin):
                self.assertEqual(self.request("POST", "/decisions", origin=origin)[0], 403)
        self.assertEqual(snapshot(self.db)["queue"][self.item]["history"], [])

    def test_stale_revision_cannot_save(self):
        self.assertEqual(self.request("POST", "/decisions", revision="old-version")[0], 409)
        self.assertEqual(snapshot(self.db)["queue"][self.item]["history"], [])

    def test_read_only_requests_do_not_change_database(self):
        before = self.db.read_bytes()
        self.assertEqual(self.request()[0], 200)
        self.assertEqual(self.db.read_bytes(), before)

    def test_style_and_unknown_path_use_existing_routes(self):
        status, headers, body = self.request(path="/style.css")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/css; charset=utf-8")
        self.assertEqual(body, (ROOT / "style.css").read_bytes())
        self.assertEqual(self.request(path="/private.sqlite3")[0], 404)


if __name__ == "__main__":
    unittest.main()
