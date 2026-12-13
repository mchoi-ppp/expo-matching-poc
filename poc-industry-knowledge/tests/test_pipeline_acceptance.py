import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from pipeline import run
from store import snapshot


class PipelineAcceptanceTests(unittest.TestCase):
    def test_pet_expansion_reuses_role_and_preserves_evidence(self):
        inputs = Path(__file__).resolve().parent.parent / "inputs/pet/pipeline"
        catalog = inputs.parents[3] / "poc-catalog-analysis/review/full/assets/data.js"
        for field in ("food", "supplies"):
            for name in ("scope", "sources", "industry", "mappings", "reinforcements"):
                self.assertTrue((inputs / field / f"{name}.json").is_file(),
                                f"실제 등록 입력 누락: {field}/{name}.json")

        def read(directory, name):
            return json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))

        def by_id(rows):
            return {row["id"]: row for row in rows if "id" in row}

        with TemporaryDirectory() as directory:
            food, supplies = Path(directory) / "food", Path(directory) / "supplies"
            for source, output, previous in (("food", food, None), ("supplies", supplies, food)):
                status = run(inputs / source, output, catalog, previous=previous)
                self.assertEqual([row["status"] for row in status["stages"]], ["complete"] * 7)
                if source == "food":
                    food_files_before = {path.name: path.read_bytes() for path in food.iterdir()}

            self.assertEqual(food_files_before, {path.name: path.read_bytes() for path in food.iterdir()})
            food_evidence = read(food, "04-evidence")
            expanded_evidence = read(supplies, "04-evidence")
            for key in ("originals", "claims", "links"):
                self.assertEqual(food_evidence[key],
                                 {cid: expanded_evidence[key][cid] for cid in food_evidence[key]})
            self.assertEqual(set(expanded_evidence["originals"]),
                             {"census-manufacturing", "appa", "krei", "monge", "cdc"})

            food_mapping = by_id(read(food, "06-mapping")["mapped"])
            before = read(supplies, "06-mapping")
            seventh = read(supplies, "07-reinforcement")
            final = by_id(seventh["remapping"]["mapped"])
            self.assertEqual(set(food_mapping), {"lefu-manufacturing", "pealth-manufacturing"})
            for mid, row in food_mapping.items():
                self.assertEqual(final[mid], row)
            food_subjects = {row["subject"] for row in food_mapping.values()
                             if row["role_id"] == "role-manufacturer"}
            expanded_subjects = {row["subject"] for row in final.values()
                                 if row["role_id"] == "role-manufacturer"}
            self.assertEqual(food_subjects, {"catalog-subject:co-48c5e1d53055",
                                            "catalog-subject:co-b95a2b4b133f"})
            self.assertEqual(expanded_subjects - food_subjects, {"catalog-subject:co-4ff67c8eb4a6"})
            self.assertEqual(final["sinofiz-manufacturing"]["role_id"], "role-manufacturer")
            self.assertIn("lefu-contract", by_id(before["holds"]))
            self.assertNotIn("lefu-contract", by_id(before["mapped"]))
            self.assertEqual(final["lefu-contract"]["role_id"], "role-contract-manufacturer")
            self.assertEqual(final["lefu-contract"]["source_ids"], ["krei"])
            concepts = by_id(seventh["industry"]["concepts"])
            self.assertEqual(concepts["term-dishwasher-safe"]["fields"], ["용품"])
            self.assertEqual(concepts["role-contract-manufacturer"]["source_ids"], ["krei"])
            self.assertEqual(concepts["role-manufacturer"],
                             by_id(read(food, "05-industry")["concepts"])["role-manufacturer"])
            comparison = read(supplies, "compare")
            self.assertIn("term-dishwasher-safe", comparison["added"])
            self.assertEqual(comparison["unchanged_mappings"],
                             ["lefu-manufacturing", "pealth-manufacturing"])
            self.assertEqual([row["candidate_id"] for row in comparison["applied_reinforcements"]],
                             ["lefu-contract"])
            holds = seventh["remapping"]["holds"]
            self.assertEqual({row["group_id"] for row in holds},
                             {"co-177f7f2d2b14", "co-928f3b7d32ff"})
            self.assertIsNone(next(row["field"] for row in holds
                                   if row["group_id"] == "co-177f7f2d2b14"))

            for output in (food, supplies):
                graph = read(output, "graph")
                nodes = by_id(graph["nodes"])
                edges = by_id(graph["edges"])
                named_relations = [row for row in edges.values()
                                   if nodes[row["subject"]]["kind"] in ("actor", "company")
                                   and nodes[row["object"]]["kind"] in ("actor", "company")]
                self.assertEqual([row["id"] for row in named_relations], ["public-monge-2017"])
                self.assertEqual(named_relations[0]["period"], "2017")
                self.assertEqual(named_relations[0]["source_ids"], ["monge"])
                self.assertTrue(all(row["subject"] in nodes and row["object"] in nodes
                                    for row in edges.values()))
                self.assertEqual({row["review_state"] for row in edges.values()}, {"미검토"})
                if output == supplies:
                    hypothesis = edges["hypothesis:lefu-oem-condition"]
                    self.assertEqual(nodes[hypothesis["object"]]["kind"], "partner_type")
                    self.assertNotIn("group_id", nodes[hypothesis["object"]])
                    self.assertTrue(hypothesis["ai_generated"])
                    self.assertEqual(hypothesis["relation_kind"], "hypothesis")
                db = output / "knowledge.sqlite3"
                connection = sqlite3.connect(db)
                try:
                    self.assertEqual(connection.execute("PRAGMA integrity_check").fetchall(), [("ok",)])
                    self.assertEqual(connection.execute("PRAGMA foreign_key_check").fetchall(), [])
                finally:
                    connection.close()
                self.assertIn("public-monge-2017", snapshot(db)["graph"]["edges"])


if __name__ == "__main__":
    unittest.main()
