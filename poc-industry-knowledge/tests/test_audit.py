import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from audit import summarize
from app import main
from graph import assemble
from reasoning import evaluate
from sources import index_sources


class AuditTests(unittest.TestCase):
    fields = ["펫푸드", "용품", "헬스케어", "펫테크"]
    targets = {
        "fields": fields, "groups": 5, "common": [0, 1], "per_field": [1, 1],
        "cases": [1, 1], "concepts": [4, 4], "max_originals": 50,
        "minimum_enriched_fields": 2,
    }

    def snapshot_with_representatives(self, candidates, enriched=2):
        group_ids = ["a", "b", "c", "d", "hold"]
        catalog = {
            "groups": {gid: {"id": gid} for gid in group_ids},
            "facts": {
                (gid, "fact"): {
                    "id": "fact", "status": "확인", "field": "제공 역량", "value": "제품 제조",
                    "evidence": [{"usable": True, "ref": "r", "quote": "제품 제조",
                                  "image_id": "image", "page_id": "page"}],
                }
                for gid in group_ids
            },
            "baseline": [],
        }
        public_rows = []
        knowledge = dict(entities=[], edges=[], concepts=[], proposals=[], classifications=[])
        for gid in group_ids:
            knowledge["entities"].append(dict(id=f"actor-{gid}", name=gid, group_id=gid, kind="actor"))
        for index, (field, gids) in enumerate(zip(self.fields, candidates)):
            source = dict(id=f"source-{index}", original_id=f"original-{index}", publisher="가상 자료 발행처",
                          title="가상 자료", url="https://example.test/source", checked_at="2026-12-13",
                          scope="가상 산업 범위", claim="제품 사양을 검토한다.", location="표 1",
                          field=field, allowed=True, case_id="same-case", event_date="2026",
                          parties=["예시 업체 A", "예시 업체 B"])
            public_rows.extend((source, dict(source, id=f"copy-{index}")))
            knowledge["concepts"].append(
                dict(id=f"term-{index}", name="가상 용어", definition="정의", context="가상 맥락",
                     source_ids=[source["id"]])
            )
            for gid in gids:
                key = f"{gid}-{index}"
                knowledge["concepts"].extend([
                    dict(id=f"role-{key}", name="생산 업체", kind="role", group_id=gid, fact_ids=["fact"]),
                    dict(id=f"product-{key}", name="대상 제품", kind="product", group_id=gid, fact_ids=["fact"]),
                ])
                edge = dict(id=f"edge-{key}", subject=f"actor-{gid}", object=f"role-{key}",
                            group_id=gid, predicate="has_role", product=f"product-{key}", period="카탈로그",
                            field=field, fact_ids=["fact"], source_ids=[source["id"]])
                knowledge["edges"].append(edge)
                knowledge["classifications"].append(
                    dict(group_id=gid, field=field, role=edge["object"], edge_id=edge["id"])
                )
                if index < enriched:
                    knowledge["proposals"].append(
                        dict(id=f"proposal-{key}", group_id=gid, edge_id=edge["id"], source_ids=[source["id"]],
                             condition="사양 제시", need="생산", partner="브랜드", plan="시제품",
                             reason="사양이 있어 시제품 생산 범위를 결정할 수 있다.",
                             uncertainty="납기", question="납기는?", change="신규", delta="사양 조건을 추가했다.",
                             applicability=[dict(edge_id=edge["id"], source_id=source["id"], field=field,
                                                 scope=source["scope"], reason="생산 범위", status="적용")])
                    )
        classified = {row["group_id"] for row in knowledge["classifications"]}
        knowledge["classifications"].extend(
            dict(group_id=gid, reason="분야·역할을 확인할 인용 부족")
            for gid in group_ids if gid not in classified
        )
        graph = assemble(catalog, index_sources(public_rows), knowledge)
        return {"graph": graph, "results": evaluate(graph, {}), "decisions": {}, "queue": {}}

    def test_distinct_groups(self):
        duplicate = self.snapshot_with_representatives([["a"], ["a"], ["c"], ["d"]])
        self.assertFalse(summarize(duplicate, self.targets)["passed"])
        distinct = self.snapshot_with_representatives([["a", "b"], ["a"], ["c"], ["d"]])
        summary = summarize(distinct, self.targets)
        self.assertTrue(summary["passed"])
        self.assertEqual(summary["representatives"], dict(zip(self.fields, ["b", "a", "c", "d"])))
        self.assertEqual(summary["representative_paths"]["펫푸드"]["hypothesis_id"], "proposal-b-0")
        self.assertEqual(summary["representative_paths"]["펫테크"]["source_ids"], ["source-3"])
        only_one = self.snapshot_with_representatives([["a", "b"], ["a"], ["c"], ["d"]], enriched=1)
        self.assertFalse(summarize(only_one, self.targets)["passed"])

    def test_broken_paths_and_incomplete_group_coverage_fail(self):
        for defect in ("그룹 누락", "분류 누락", "근거 누락", "가설 누락", "보류 누락", "공개 근거 반려"):
            with self.subTest(defect=defect):
                data = self.snapshot_with_representatives([["a"], ["b"], ["c"], ["d"]], enriched=3)
                if defect == "그룹 누락":
                    data["results"]["other"] = data["results"].pop("hold")
                elif defect == "분류 누락":
                    data["graph"]["classifications"].pop()
                elif defect == "근거 누락":
                    data["results"]["a"]["hypotheses"][0]["fact_ids"].clear()
                elif defect == "가설 누락":
                    data["results"]["a"]["hypotheses"].clear()
                elif defect == "보류 누락":
                    for row in data["results"].values():
                        row["holds"].clear()
                else:
                    data["decisions"]["source-2"] = "반려"
                    data["results"] = evaluate(data["graph"], data["decisions"])
                self.assertFalse(summarize(data, self.targets)["passed"])

    def test_volume_gaps_do_not_fail_and_count_distinct_origins_and_cases(self):
        data = self.snapshot_with_representatives([["a"], ["b"], ["c"], ["d"]])
        data["queue"] = {"source-0": {"state": "미검토"}, "edge-a-0": {"state": "승인"}}
        summary = summarize(data, dict(self.targets, per_field=[3, 5]))
        self.assertTrue(summary["passed"])
        self.assertFalse(summary["gaps"])
        self.assertTrue(summary["provisional_gaps"])
        counts = summary["counts"]
        self.assertEqual(counts["originals"], 4)
        self.assertEqual(counts["cases"], 1)
        self.assertEqual(counts["concepts"], 4)
        self.assertEqual(counts["by_field"]["헬스케어"]["originals"], 1)
        self.assertEqual(counts["by_field"]["헬스케어"]["hold_groups"], 1)
        self.assertEqual(counts["review"]["미검토"], 1)
        self.assertEqual(counts["review"]["승인"], 1)
        self.assertFalse(summarize(data, dict(self.targets, max_originals=3))["passed"])

    def test_representative_role_must_be_in_the_selected_evidence_path(self):
        data = self.snapshot_with_representatives([["a"], ["b"], ["c"], ["d"]])
        graph = data["graph"]
        role_edge = graph["edges"]["edge-a-0"]
        graph["edges"]["offer-a"] = dict(role_edge, id="offer-a", predicate="offers",
                                         object=role_edge["product"])
        graph["proposals"][0]["edge_id"] = "offer-a"
        graph["proposals"][0]["applicability"][0]["edge_id"] = "offer-a"
        data["results"] = evaluate(graph, {})
        path = summarize(data, self.targets)["representative_paths"]["펫푸드"]
        self.assertIsNone(path["hypothesis_id"])
        self.assertEqual(path["edge_id"], "edge-a-0")
        self.assertIn(path["role_id"], path["concept_ids"])

        graph["concepts"]["another-role"] = dict(graph["concepts"]["role-a-0"], id="another-role")
        graph["edges"]["offer-a"]["role"] = "another-role"
        graph["classifications"].append(dict(group_id="a", field="펫푸드", role="another-role",
                                              edge_id="offer-a", usable=True))
        data["results"] = evaluate(graph, {})
        path = summarize(data, self.targets)["representative_paths"]["펫푸드"]
        self.assertEqual(path["hypothesis_id"], "proposal-a-0")
        self.assertEqual(path["role_id"], "another-role")
        self.assertIn(path["role_id"], path["concept_ids"])

    def test_has_role_uses_its_object_instead_of_an_optional_role(self):
        data = self.snapshot_with_representatives([["a"], ["b"], ["c"], ["d"]])
        graph = data["graph"]
        edge = graph["edges"]["edge-a-0"]
        graph["concepts"]["secondary-role"] = dict(graph["concepts"]["role-a-0"], id="secondary-role")
        graph["edges"]["secondary-edge"] = dict(edge, id="secondary-edge", object="secondary-role")
        edge["role"] = "secondary-role"
        graph["classifications"].insert(0, dict(group_id="a", field="펫푸드", role="secondary-role",
                                                 edge_id="secondary-edge", usable=True))
        data["results"] = evaluate(graph, {})
        with self.subTest("가설 경로의 공식 역할"):
            path = summarize(data, self.targets)["representative_paths"]["펫푸드"]
            self.assertEqual(path["hypothesis_id"], "proposal-a-0")
            self.assertEqual(path["role_id"], "role-a-0")
        with self.subTest("공식 역할 분류가 없는 경우"):
            graph["classifications"].pop(1)
            path = summarize(data, self.targets)["representative_paths"]["펫푸드"]
            self.assertIsNone(path["hypothesis_id"])
            self.assertEqual(path["edge_id"], "secondary-edge")
            self.assertEqual(path["role_id"], "secondary-role")

    def test_catalog_term_field_is_independent_of_group_classifications(self):
        data = self.snapshot_with_representatives([["a", "b"], ["a"], ["c"], ["d"]])
        concepts = data["graph"]["concepts"]
        term = dict(concepts["term-0"], group_id="a", fact_ids=["fact"], source_ids=[])
        concepts["explicit-term"] = dict(term, id="explicit-term", field="펫푸드")
        concepts["unspecified-term"] = dict(term, id="unspecified-term")
        counts = summarize(data, self.targets)["counts"]
        self.assertEqual(counts["concepts"], 6)
        self.assertEqual(counts["by_field"]["펫푸드"]["concepts"], 2)
        self.assertEqual(counts["by_field"]["용품"]["concepts"], 1)

    def test_cli_paths_json_and_exit_status(self):
        data = self.snapshot_with_representatives([["a"], ["b"], ["c"], ["d"]])
        with TemporaryDirectory() as tmp:
            inputs = Path(tmp)
            target_file = inputs / "targets.json"
            target_file.write_text(json.dumps(self.targets), encoding="utf-8")
            db = inputs / "new" / "test.sqlite3"
            flags = ["--inputs", str(inputs), "--db", str(db)]
            with patch("app.refresh") as refresh, redirect_stdout(io.StringIO()):
                self.assertEqual(main(["refresh", *flags]), 0)
                self.assertTrue(db.parent.is_dir())
                self.assertEqual(refresh.call_args.args[::2], (db, inputs))
            with patch("app.snapshot", return_value=data) as snapshot, redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(["audit", *flags]), 0)
                snapshot.assert_called_once_with(db)
                self.assertTrue(json.loads(stdout.getvalue())["passed"])
            target_file.write_text(json.dumps(dict(self.targets, max_originals=3)), encoding="utf-8")
            with patch("app.snapshot", return_value=data), redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(main(["audit", *flags]), 1)
                self.assertTrue(json.loads(stdout.getvalue())["gaps"])
            with redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(main(["audit", *flags]), 1)
                self.assertIn(db.name, stderr.getvalue())

    def test_cli_does_not_create_directories_in_legacy_catalog(self):
        with TemporaryDirectory() as tmp:
            legacy = Path(tmp).resolve()
            db = legacy / "new" / "knowledge.sqlite3"
            with patch("app._LEGACY", legacy, create=True), patch("app.refresh"), redirect_stderr(io.StringIO()):
                self.assertEqual(main(["refresh", "--db", str(db)]), 1)
            self.assertFalse(db.parent.exists())
