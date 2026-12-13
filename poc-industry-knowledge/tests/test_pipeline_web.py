import io
import json
import unittest
from email.message import Message
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from urllib.parse import urlencode

from web import ReviewHandler

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "local" / "pipeline"


class GraphMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.nodes = {}
        self.edges = {}
        self.links = []
        self.svg_depth = 0

    def handle_starttag(self, tag, pairs):
        attrs = dict(pairs)
        if tag == "svg":
            self.svg_depth += 1
        if tag == "a" and self.svg_depth:
            if "data-node" in attrs:
                self.nodes[attrs["data-node"]] = attrs
            if "data-edge" in attrs:
                self.edges[attrs["data-edge"]] = attrs
        if tag == "a":
            self.links.append(attrs.get("href", ""))

    def handle_endtag(self, tag):
        if tag == "svg":
            self.svg_depth -= 1


class PipelineReviewTests(unittest.TestCase):
    def get(self, path, *, runs=RUNS):
        h = ReviewHandler.__new__(ReviewHandler)
        h.server = SimpleNamespace(server_port=8765, pipeline_root=runs,
                                   pipeline_inputs=ROOT / "inputs/pet/pipeline")
        h.client_address = ("127.0.0.1", 1800)
        h.headers = Message()
        h.headers["Host"] = "127.0.0.1:8765"
        h.path = path
        h.wfile = io.BytesIO()
        h.send_response = lambda status: setattr(h, "status", status)
        h.send_header = lambda *_: None
        h.end_headers = lambda: None
        h.do_GET()
        return h.status, h.wfile.getvalue().decode("utf-8", errors="replace")

    def test_real_stages_and_registration_trace(self):
        headings = ("카탈로그", "업체 데이터 분석", "조사 질문", "공개 근거",
                    "산업 구조", "업체 매핑", "보강 결과")
        for stage, heading in enumerate(headings, 1):
            with self.subTest(stage=stage):
                code, page = self.get(f"/pipeline?run=supplies&stage={stage}")
                self.assertEqual(code, 200)
                self.assertIn(f"<h2>{heading}</h2>", page)
                self.assertIn("검증 통과", page)
        _, page = self.get("/pipeline?run=supplies&stage=4")
        self.assertIn("CDC", page)
        self.assertIn("supplies-care", page)
        self.assertIn("stage=3", page)
        self.assertIn("stage=5", page)
        self.assertIn("cleaning-and-disinfecting-pet-supplies", page)
        self.assertIn("previous", self.get("/pipeline?run=supplies&stage=1")[1])

    def test_held_missing_and_invalid_results_are_distinct(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            run = root / "food"
            run.mkdir()
            self.assertIn("미실행", self.get("/pipeline?run=food&stage=4", runs=root)[1])
            rows = [{"stage": 1, "status": "complete", "output": "01-catalog.json",
                     "checks": {}, "inputs": [], "issues": []},
                    {"stage": 2, "status": "invalid", "issues": ["입력 형식 오류"]},
                    {"stage": 3, "status": "waiting", "issues": ["질문 파일 필요"]},
                    {"stage": 4, "status": "blocked", "issues": ["선행 단계 보류"]}]
            (run / "status.json").write_text(json.dumps({"stages": rows}))
            for stage, label in ((1, "결과 없음"), (2, "검증 실패"),
                                 (3, "입력 대기"), (4, "선행 단계 대기")):
                with self.subTest(stage=stage):
                    self.assertIn(label, self.get(f"/pipeline?run=food&stage={stage}", runs=root)[1])
            (run / "01-catalog.json").write_text('{"groups":["확인되지 않은 항목"]}')
            rows[0]["output_sha256"] = sha256(b"original").hexdigest()
            (run / "status.json").write_text(json.dumps({"stages": rows}))
            _, page = self.get("/pipeline?run=food&stage=1", runs=root)
            self.assertIn("검증 실패", page)
            self.assertIn("SHA-256", page)
            self.assertNotIn("확인되지 않은 항목", page)

    def test_graph_modes_selection_and_evidence(self):
        code, page = self.get("/pipeline/graph?run=supplies&mode=areas")
        self.assertEqual(code, 200)
        self.assertIn("영역 간 연결 근거 없음", page)
        chart = GraphMarkup()
        chart.feed(page)
        self.assertEqual(set(chart.nodes), {"area-pet-food", "area-pet-supplies"})
        self.assertFalse(chart.edges)

        actor = "catalog-subject:co-48c5e1d53055"
        edge_id = "hypothesis:lefu-oem-condition"
        code, page = self.get("/pipeline/graph?" + urlencode(
            {"run": "supplies", "mode": "all", "node": actor, "edge": edge_id}))
        self.assertEqual(code, 200)
        chart = GraphMarkup()
        chart.feed(page)
        self.assertIn("is-selected", chart.nodes[actor]["class"])
        self.assertIn("is-related", chart.nodes["area-pet-food"]["class"])
        self.assertIn("is-muted", chart.nodes["area-pet-supplies"]["class"])
        self.assertIn("is-selected", chart.edges[edge_id]["class"])
        self.assertIn("AI 가설", page)
        self.assertIn("상대 업체 유형", page)
        self.assertIn("OEM/ODM", page)
        self.assertIn("한국농촌경제연구원", page)
        self.assertIn("/evidence/05ab9e6b31b8fd51cfe2.jpg", page)
        self.assertIn("2017", self.get("/pipeline/graph?run=supplies&mode=companies")[1])
        self.assertTrue(chart.nodes[actor]["href"].endswith("#graph-board"))

    def test_expansion_comparison_uses_the_previous_run(self):
        code, page = self.get("/pipeline?run=supplies&stage=7")
        self.assertEqual(code, 200)
        self.assertIn("이전 실행과 비교", page)
        self.assertIn("<dt>이전 매핑 유지</dt><dd>2</dd>", page)
        self.assertIn("위탁 제조 주체", page)
        food_code, food_page = self.get("/pipeline?run=food&stage=7")
        self.assertEqual(food_code, 200)
        self.assertIn("결과 없음 · 이 실행에서 반영한 보강이 없습니다.", food_page)

    def test_does_not_read_unregistered_paths(self):
        self.assertEqual(self.get("/pipeline?run=../food&stage=1")[0], 404)
        self.assertEqual(self.get("/pipeline?run=supplies&stage=999")[0], 400)
        code, html = self.get("/pipeline?run=supplies&stage=3&input=../knowledge.sqlite3")
        self.assertEqual(code, 400)
        self.assertNotIn("SQLite format", html)


if __name__ == "__main__":
    unittest.main()
