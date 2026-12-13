import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from audit import summarize
from store import refresh, snapshot


class PetAcceptanceTests(unittest.TestCase):
    def test_pet_evidence(self):
        root = Path(__file__).resolve().parents[1]
        inputs = root / "inputs" / "pet"
        catalog = root.parent / "poc-catalog-analysis" / "review" / "full" / "assets" / "data.js"
        targets = json.loads((inputs / "targets.json").read_text(encoding="utf-8"))
        with TemporaryDirectory() as temp:
            db = Path(temp) / "acceptance.sqlite3"
            refresh(db, catalog, inputs)
            data = snapshot(db)

        report = summarize(data, targets)
        self.assertEqual(len(data["results"]), 88)
        self.assertTrue(report["passed"], report["gaps"])
        self.assertEqual(len(set(report["representatives"].values())), 4)
        self.assertLessEqual(report["counts"]["originals"], 50)
