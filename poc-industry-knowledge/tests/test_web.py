import hashlib
import io
import unittest
from email.message import Message
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from web import ReviewHandler, render_group


class WebTests(unittest.TestCase):
    def setUp(self):
        ref = "standard/image/p1/5"
        self.crop = hashlib.sha256(ref.encode()).hexdigest()[:20] + ".jpg"
        self.citation = {"usable": True, "quote": "<script>alert(1)</script>", "ref": ref,
                         "image_id": "image", "page_id": "p1",
                         "preview": "assets/evidence/" + self.crop}
        self.snapshot = {
            "graph": {
                "catalog": {
                    "groups": {"demo": {"name": "연습 그룹", "aliases": ["별칭"]}},
                    "facts": {("demo", "cat1"): {"id": "cat1", "value": "위탁 생산",
                                                 "evidence": [self.citation]}},
                },
                "sources": {"claims": {"pub1": {"title": "공개 보고서", "claim": "조건 설명",
                                               "location": "제3절 표 2", "usable": True,
                                               "url": "https://example.com/report"}}},
                "classifications": [], "concepts": {}, "entities": {}, "edges": {}, "proposals": [],
            },
            "results": {"demo": {
                "requests": [], "baseline": [{"plan": "기존 제안"}],
                "hypotheses": [{"id": "hyp1", "plan": "조건에 따른 협업", "change": "조건 구체화",
                                "delta": "기존 제안에 조건 추가", "condition": "사양 확인",
                                "fact_ids": ["cat1"], "source_ids": ["pub1"], "question": "누가 설계하는가?"}],
                "holds": [{"reason": "산업 조건 근거 부족", "question": "확인할 자료가 있는가?"}],
            }},
        }

    def test_request_displays_catalog_source_ai_interpretation_and_review_separately(self):
        request = {"id": "request1", "state": "승인", "fact_ids": ["cat1"],
                   "target": "협력사", "content": "협업 제안 요청"}
        self.snapshot["results"]["demo"]["requests"] = [request]
        for ai_generated in (True, False):
            with self.subTest(ai_generated=ai_generated):
                request["ai_generated"] = ai_generated
                html = render_group(self.snapshot, "demo")
                interpretation = " · AI 해석" if ai_generated else ""
                self.assertIn(
                    f'카탈로그 원문 근거{interpretation} · 검토 상태 <a href="/review?item=request1">승인</a>',
                    html,
                )

    def test_trace(self):
        html = render_group(self.snapshot, "demo")
        for label in ("카탈로그", "공개 자료", "기존 가설", "보강 가설", "보류", "확인 질문"):
            self.assertIn(label, html)
        self.assertIn('href="#evidence-cat1"', html)
        self.assertIn('href="#evidence-pub1"', html)
        self.assertIn('href="/evidence/' + self.crop + '"', html)
        self.assertIn("제3절 표 2", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<script>alert(1)</script>", html)

    def test_svg_branches_link_directly_to_their_evidence(self):
        class DiagramLinks(HTMLParser):
            in_svg = False

            def __init__(self):
                super().__init__()
                self.links = {}

            def handle_starttag(self, tag, attrs):
                if tag == "svg":
                    self.in_svg = True
                elif tag == "a" and self.in_svg:
                    attrs = dict(attrs)
                    self.links[attrs["href"]] = attrs.get("aria-label")

            def handle_endtag(self, tag):
                if tag == "svg":
                    self.in_svg = False

        parser = DiagramLinks()
        parser.feed(render_group(self.snapshot, "demo"))
        self.assertEqual(parser.links, {
            "#evidence-cat1": "카탈로그 근거로 이동",
            "#evidence-pub1": "공개 자료 근거로 이동",
        })

    def test_baseline_hypotheses_show_catalog_evidence_coverage(self):
        self.snapshot["results"]["demo"]["baseline"] = [
            {"plan": "기존 제안 " + coverage, "coverage": coverage}
            for coverage in ("complete", "partial", "missing")
        ]
        html = render_group(self.snapshot, "demo")
        for label in ("근거 모두 연결", "근거 일부 연결", "연결된 근거 없음"):
            self.assertIn(label, html)

    def test_mismatched_crop_and_non_web_link_are_suppressed(self):
        self.citation["preview"] = "assets/evidence/" + "0" * 20 + ".jpg"
        self.snapshot["graph"]["sources"]["claims"]["pub1"]["url"] = "javascript:alert(1)"
        html = render_group(self.snapshot, "demo")
        self.assertNotIn("/evidence/", html)
        self.assertNotIn("javascript:", html)
        self.assertIn("제3절 표 2", html)

    def test_group_terms_skip_invalid_aliases_and_show_selected_definition(self):
        self.snapshot["graph"]["concepts"] = {
            "invalid": {"name": "누락된 용어", "kind": "term", "usable": False, "aliases": None},
            "term": {"name": "위탁 생산", "kind": "term", "usable": True, "aliases": ["OEM"],
                     "definition": "정해진 사양으로 생산", "related": ["odm", None], "broader": None,
                     "source_ids": ["pub1"]},
            "odm": {"name": "제조사 설계", "kind": "term", "usable": True},
        }
        html = render_group(self.snapshot, "demo", term="term")
        self.snapshot["graph"]["concepts"]["term"]["related"] = "odm"
        render_group(self.snapshot, "demo", term="term")
        self.assertNotIn("누락된 용어", html)
        for text in ("정해진 사양으로 생산", "OEM", "관련·구별 용어", "제조사 설계"):
            self.assertIn(text, html)

    def test_get_serves_only_the_matching_catalog_crop(self):
        unlinked = "0" * 20 + ".jpg"
        with TemporaryDirectory() as workdir, patch("web.snapshot", return_value=self.snapshot), \
                patch("web._CROPS", Path(workdir)):
            for name in (self.crop, unlinked):
                (Path(workdir) / name).write_bytes(b"\xff\xd8")
            for name, status in ((self.crop, 200), (unlinked, 404), ("../data.js", 404)):
                with self.subTest(name=name):
                    handler = self.handler({})
                    handler.path = "/evidence/" + name
                    handler.do_GET()
                    handler.send_response.assert_called_once_with(status)
                    if status == 200:
                        handler.send_header.assert_any_call("Content-Type", "image/jpeg")
                        self.assertEqual(handler.wfile.getvalue(), b"\xff\xd8")

    def test_selecting_hypothesis_changes_shown_evidence(self):
        self.snapshot["results"]["demo"]["hypotheses"].append(
            {"id": "other", "plan": "두 번째 가설", "condition": "두 번째 조건",
             "fact_ids": ["cat1"], "source_ids": []}
        )
        html = render_group(self.snapshot, "demo", hypothesis="other")
        self.assertIn("두 번째 조건", html)
        self.assertNotIn('href="#evidence-pub1"', html)

    def handler(self, fields, host="127.0.0.1:8765", origin="http://127.0.0.1:8765"):
        body = urlencode(fields).encode()
        handler = ReviewHandler.__new__(ReviewHandler)
        handler.server = Mock(server_port=8765, db=Path("test.sqlite3"))
        handler.client_address = ("127.0.0.1", 1234)
        handler.path = "/decisions"
        handler.headers = Message()
        handler.headers["Host"] = host
        if origin is not None:
            handler.headers["Origin"] = origin
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded"
        handler.headers["Content-Length"] = str(len(body))
        handler.rfile = io.BytesIO(body)
        handler.send_response = Mock()
        handler.send_header = Mock()
        handler.end_headers = Mock()
        handler.wfile = io.BytesIO()
        return handler

    def test_decision_requires_exact_loopback_host_and_origin(self):
        fields = {"item": "hyp1", "revision": "rev", "state": "승인", "note": "확인"}
        for host, origin in (
            ("attacker.example:8765", "http://attacker.example:8765"),
            ("127.0.0.1:8765", None),
            ("127.0.0.1:8765", "http://127.0.0.1:87650"),
        ):
            with self.subTest(host=host, origin=origin), patch("web.decide") as decide:
                handler = self.handler(fields, host, origin)
                handler.do_POST()
                handler.send_response.assert_called_once_with(403)
                decide.assert_not_called()

    def test_decision_passes_version_and_note_to_store(self):
        fields = {"item": "hyp1", "revision": "rev", "state": "승인", "note": "확인"}
        with patch("web.decide") as decide:
            handler = self.handler(fields)
            handler.do_POST()
            decide.assert_called_once_with(Path("test.sqlite3"), "hyp1", "rev", "승인", "확인")
            handler.send_response.assert_called_once_with(303)
            handler.send_header.assert_any_call("Location", "/review?item=hyp1")

    def test_stale_decision_is_reported(self):
        fields = {"item": "hyp1", "revision": "old", "state": "승인", "note": ""}
        with patch("web.decide", side_effect=ValueError("근거가 변경됐습니다.")):
            handler = self.handler(fields)
            handler.do_POST()
            handler.send_response.assert_called_once_with(409)
            self.assertIn("근거가 변경됐습니다.", handler.wfile.getvalue().decode())


if __name__ == "__main__":
    unittest.main()
