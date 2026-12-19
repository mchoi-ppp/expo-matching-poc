#!/usr/bin/env python3
"""설계 문서(.drawio)를 한 페이지로 스크롤해서 볼 수 있는 단일 HTML로 만듭니다.

결과는 <PoC 폴더>/docs/site/index.html 입니다(PoC마다 한 파일, 두 PoC에 걸친 공통 문서는 각 파일에 포함).
.gitignore의 docs/site/ 규칙에 걸려 커밋하지 않습니다.
다이어그램은 draw.io 뷰어(viewer-static.min.js)로 그려서 확대·이동·레이어·크게 보기가 됩니다.
뷰어 스크립트를 HTML 안에 넣기 때문에 인터넷 없이 열립니다. "상세" 페이지는 도형의 HTML을 그대로 씁니다.

뷰어 스크립트는 설치된 draw.io 앱에서 가져오고, 없으면 viewer.diagrams.net에서 받습니다.

    python3 scripts/build_design_site.py
"""

import html
import json
import re
import shutil
import urllib.request
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_design_docs as cdd  # noqa: E402

REPO = cdd.REPO
OUT = REPO / "docs/site"  # 예전 위치. 지금은 각 PoC의 docs/site/ 에 만듭니다.
DETAIL = "상세"
VIEWER_APP = Path("/Applications/draw.io.app/Contents/PlugIns/PreviewExtension.appex/Contents/Resources/viewer-static.min.js")
VIEWER_URL = "https://viewer.diagrams.net/js/viewer-static.min.js"

CSS = """
html{scroll-behavior:smooth;scroll-padding-top:12px}
body{margin:0;font:15px/1.6 -apple-system,'Apple SD Gothic Neo',sans-serif;color:#222;display:flex}
nav{width:290px;height:100vh;background:#263238;color:#cfd8dc;padding:16px;box-sizing:border-box;position:sticky;top:0;overflow:auto;flex:none}
nav a{color:#cfd8dc;text-decoration:none;display:block;padding:2px 0;font-size:13px}
nav a:hover,nav a.cur{color:#fff;font-weight:600}
nav h4{margin:14px 0 4px;color:#90a4ae;font-size:12px}
main{flex:1;padding:24px 40px;min-width:0}
section.doc{margin-bottom:72px;padding-top:8px;border-top:4px solid #455a64}
h1{margin:8px 0} h2{border-bottom:1px solid #ddd;padding-bottom:4px;margin-top:32px;font-size:18px}
.meta{font-size:13px;color:#555;background:#f5f7f8;padding:8px 12px;border-radius:6px}
.fig{border:1px solid #ddd;border-radius:6px;background:#fff;padding:8px;overflow:auto}
.detail>div{margin:12px 0;padding:10px 14px;border:1px solid #e0e0e0;border-radius:6px}
code{background:#f1f3f4;padding:0 3px;border-radius:3px}
.ok{color:#2e7d32}.warn{color:#c62828}
table.idx{border-collapse:collapse} table.idx td,table.idx th{border-bottom:1px solid #e0e0e0;padding:4px 14px 4px 0;text-align:left}
"""

SPY = """
const links=[...document.querySelectorAll('nav a[href^="#"]')];
const obs=new IntersectionObserver(es=>{es.forEach(e=>{if(e.isIntersecting){links.forEach(l=>l.classList.toggle('cur',l.getAttribute('href')==='#'+e.target.id))}})},{rootMargin:'0px 0px -80% 0px'});
document.querySelectorAll('section.doc').forEach(s=>obs.observe(s));
"""


def pages(path):
    text = path.read_text(encoding="utf-8")
    out = []
    for attrs, body in re.findall(r"<diagram\b([^>]*)>(.*?)</diagram>", text, re.S):
        name = html.unescape(re.search(r'name="([^"]*)"', attrs).group(1))
        body = body.strip()
        if not body.startswith("<"):  # 압축 저장된 페이지
            body = cdd._decompress(body)
        out.append((name, body))
    return out


def detail_html(body):
    cells = []
    for m in re.finditer(r"<mxCell\b[^>]*?value=(['\"])(.*?)\1[^>]*>\s*<mxGeometry\b[^>]*?\by=\"(-?[\d.]+)\"", body, re.S):
        cells.append((float(m.group(3)), html.unescape(m.group(2))))
    return "\n".join(f"<div>{v}</div>" for _, v in sorted(cells))


def viewer_js():
    if VIEWER_APP.is_file():
        return VIEWER_APP.read_text(encoding="utf-8")
    with urllib.request.urlopen(VIEWER_URL, timeout=60) as resp:
        return resp.read().decode("utf-8")


def diagram_div(name, body):
    xml = f'<mxfile><diagram name="{html.escape(name)}">{body}</diagram></mxfile>'
    cfg = {"highlight": "#0000ff", "nav": False, "resize": True, "toolbar": "zoom layers lightbox",
           "edit": "_blank", "xml": xml}
    return f"<div class='fig'><div class='mxgraph' data-mxgraph='{html.escape(json.dumps(cfg), quote=True)}'></div></div>"


def build_page(title, docs, js):
    """docs의 문서들을 이어 붙인 단일 HTML 문자열을 만듭니다."""
    nav, last = ["<a href='#top'><b>" + html.escape(title) + "</b></a>"], None
    for group, slug, _, meta, _ in docs:
        if group != last:
            nav.append(f"<h4>{html.escape(group)}</h4>")
            last = group
        nav.append(f"<a href='#{slug}'>{html.escape(meta['title'])}</a>")
    rows = "".join(f"<tr><td><a href='#{slug}'>{html.escape(meta['title'])}</a></td><td>{state}</td></tr>"
                   for _, slug, _, meta, state in docs)
    parts = [f"<h1 id='top'>{html.escape(title)}</h1><p>원본은 <code>docs/design/*.drawio</code>입니다. "
             "이 페이지는 읽기용 사본이며 커밋하지 않습니다. 다이어그램은 마우스로 이동·확대하고, 왼쪽 위 도구에서 크게 볼 수 있습니다.</p>"
             f"<table class='idx'>{rows}</table>"]
    for group, slug, path, meta, state in docs:
        covers = "".join(f"<code>{html.escape(c)}</code> " for c in meta["covers"])
        cls = "ok" if state == "동기화됨" else "warn"
        parts.append(f"<section class='doc' id='{slug}'><h1>{html.escape(meta['title'])}</h1>"
                     f"<p class='meta'>문서: <code>{path.relative_to(REPO)}</code> · 동기화: <span class='{cls}'>{state}</span>"
                     f"<br>다루는 코드: {covers}</p>")
        for name, body in pages(path):
            parts.append(f"<h2>{html.escape(name)}</h2>")
            parts.append(f"<div class='detail'>{detail_html(body)}</div>" if name == DETAIL else diagram_div(name, body))
        parts.append("</section>")
    return (f"<!doctype html><html lang='ko'><meta charset='utf-8'><title>{html.escape(title)}</title><style>{CSS}</style>"
            f"<nav>{''.join(nav)}</nav><main>{''.join(parts)}</main>"
            f"<script>{js.replace('</script', '<\\/script')}</script><script>{SPY}</script></html>")


def main():
    docs = []
    for path in cdd.all_docs():
        _, _, meta = cdd.parse_doc(path)
        _, state, _ = cdd.status(path)
        rel = path.relative_to(REPO)
        group = rel.parts[0] if rel.parts[0].startswith("poc-") else "공통"
        docs.append((group, "d" + str(len(docs)), path, meta, state))

    common = [d for d in docs if d[0] == "공통"]
    pocs = sorted({d[0] for d in docs if d[0] != "공통"})
    js = viewer_js()
    shutil.rmtree(OUT, ignore_errors=True)  # 예전 버전이 만든 최상위 사본을 지웁니다.
    for poc in pocs:
        own = [d for d in docs if d[0] == poc]
        # 두 PoC에 걸친 공통 문서는 각 PoC 페이지 앞에 함께 넣습니다.
        page = build_page(poc, common + own, js)
        target = REPO / poc / "docs/site/index.html"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page, encoding="utf-8")
        print(f"{target.relative_to(REPO)}: 문서 {len(own)}개 + 공통 {len(common)}개 ({len(page) // 1024}KB)")


if __name__ == "__main__":
    main()
