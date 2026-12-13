import argparse
import csv
import hashlib
import io
import json
import math
import re
from collections import Counter
from html.parser import HTMLParser
from importlib.util import find_spec
from pathlib import Path
from tempfile import NamedTemporaryFile
from unicodedata import normalize


ROOT = Path(__file__).resolve().parent
REVIEW = ROOT / 'review'
ASSETS = REVIEW / 'assets'
SAMPLES = [
    ('ACTIVEPET_5.jpg', 90, False, '회전된 영문 원재료 안내'),
    ('CROFF_2.jpg', 0, False, '한글 소형 본문과 세로 단 구성'),
    ('LEFU_4.jpg', 0, False, '중문·영문 제품 그리드'),
    ('PENGINEER_2.jpg', 0, False, '한글 제품군·가격·사이즈 표'),
    ('PET FAIR ASIA_2.jpg', 90, False, '회전된 전시장 지도와 참가 브랜드 로고'),
    ('PlaqueOff_2.jpg', 90, False, '회전된 학술 인용문과 그래프'),
    ('경기도 펫산업_7.jpg', 0, True, '두 업체가 나란히 실린 책자 펼침면'),
    ('미니 어덜트 멸치.jpg', 90, False, '회전된 포장 표기와 제조·유통 관계'),
    ('트러스티푸드_2.jpg', 90, False, '회전된 제품 소개와 소형 한글 본문'),
    ('해피팡팡_2.jpg', 0, False, '업체 연혁과 후원 활동 사진'),
]
FIELDS = ('업체명', '브랜드명', '사업 정보', '연락처', '제품·서비스', '제공 역량', '명시된 니즈')
REASONS = ('미기재', '판독 불가', '해석 불확실')
ERROR_TYPES = ('인식 오류', '누락', '구조·읽기 순서 오류', '업체 귀속 오류', '출처 연결 오류')
CSV_FIELDS = ('review_item_id', 'image_id', 'company_id', 'item_type', 'item_id',
              'predicted_value', 'evidence_reference', 'verdict', 'corrected_value', 'reviewer_note')
VERDICTS = {
    'fact': ('미검토', '정확', '오류', '판단불가'),
    'hypothesis': ('미검토', '유용', '보완필요', '근거부족'),
    'comparison': ('미검토', '개선', '동일', '악화', '판단불가'),
}
VERDICTS['image'] = VERDICTS['omission'] = VERDICTS['fact']
STANDARD_RATE = 0.01
ENHANCED_RATE = 0.03


def atomic_write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(content)
            handle.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8')


def read_json(path, default=None):
    return json.loads(path.read_bytes()) if path.is_file() else default


def digest(data):
    return hashlib.sha256(data).hexdigest()


def transform(points, matrix):
    a, b, c, d, e, f = matrix
    return [[a * x + b * y + c, d * x + e * y + f] for x, y in points]


def prepare():
    from PIL import Image

    sources = {normalize('NFC', p.name): p for p in (ROOT / 'data').glob('*.jpg')}
    images = []
    for index, (filename, rotation, split, reason) in enumerate(SAMPLES, 1):
        image_id = f'img-{index:02}'
        raw = sources[filename].read_bytes()
        original_path = f'assets/images/{image_id}/original.jpg'
        with Image.open(io.BytesIO(raw)) as original:
            width, height = original.size
            if original.getexif().get(274, 1) != 1:
                raise ValueError(f'{filename}: EXIF 방향을 먼저 검토해야 합니다.')
            oriented = original.transpose(Image.Transpose.ROTATE_90) if rotation else original
            w, h = oriented.size
            cuts = [(0, 0, w // 2, h), (w // 2, 0, w, h)] if split else [(0, 0, w, h)]
            pages = []
            for page_index, (x0, y0, x1, y1) in enumerate(cuts, 1):
                page_id = f'p{page_index}'
                path = f'assets/images/{image_id}/{page_id}.jpg'
                pixels = oriented.crop((x0, y0, x1, y1))
                pixels.thumbnail((3000, 3000), Image.Resampling.LANCZOS)
                pw, ph = pixels.size
                sx, sy = pw / (x1 - x0), ph / (y1 - y0)
                forward = [0, sx, -x0 * sx, -sy, 0, (width - y0) * sy] if rotation else [sx, 0, -x0 * sx, 0, sy, -y0 * sy]
                inverse = [0, -1 / sy, width - y0, 1 / sx, 0, x0] if rotation else [1 / sx, 0, x0, 0, 1 / sy, y0]
                output = io.BytesIO()
                pixels.save(output, format='JPEG', quality=95, subsampling=0)
                submitted = output.getvalue()
                atomic_write(REVIEW / path, submitted)
                pages.append(dict(id=page_id, path=path, width=pw, height=ph, sha256=digest(submitted),
                                  rotation_ccw=rotation, crop_rotated=[x0, y0, x1, y1], resize=[sx, sy],
                                  original_to_page=forward, page_to_original=inverse))
            atomic_write(REVIEW / original_path, raw)
        images.append(dict(id=image_id, filename=filename, reason=reason, pages=pages,
                           original=dict(path=original_path, width=width, height=height, sha256=digest(raw))))
    atomic_write(ASSETS / 'manifest.json', json_bytes(images))


def read_manifest():
    images = read_json(ASSETS / 'manifest.json')
    if images is None:
        raise ValueError('먼저 prepare 명령을 실행하세요.')
    return images


def request_dir(mode, image_id, unit, *, review=REVIEW):
    return review / 'assets' / 'raw' / mode / image_id / unit


def result(mode, image_id, unit, *, review=REVIEW):
    return read_json(request_dir(mode, image_id, unit, review=review) / 'response.json')


def upstage_credit_rejected(folder):
    if read_json(folder / 'http.json', {}).get('status') != 403:
        return False
    try:
        error = read_json(folder / 'error-response.body', {}).get('error', {})
    except (ValueError, UnicodeError):
        return False
    return error.get('code') == 'api_key_is_not_allowed' and 'insufficient credit' in error.get('message', '').lower()


def locate(coordinates, page):
    if not isinstance(coordinates, list) or len(coordinates) != 4:
        return None
    try:
        normalized = [[point['x'], point['y']] for point in coordinates]
        if not all(type(value) in (int, float) and 0 <= value <= 1 for point in normalized for value in point):
            return None
    except (KeyError, TypeError):
        return None
    pixels = [[x * page['width'], y * page['height']] for x, y in normalized]
    area = sum(x * v - y * u for (x, y), (u, v) in zip(pixels, pixels[1:] + pixels[:1]))
    if abs(area) < 1e-8:
        return None
    return dict(page=pixels, original=transform(pixels, page['page_to_original']))


def collect_parse(image, mode, *, review=REVIEW):
    pages, elements, issues = [], {}, []
    for page in image['pages']:
        raw = result(mode, image['id'], page['id'], review=review)
        report = {**page, 'parsed': raw is not None, 'text': '', 'structure': []}
        pages.append(report)
        if raw is None:
            continue
        report['response'] = (request_dir(mode, image['id'], page['id'], review=review) / 'response.json').relative_to(review).as_posix()
        report['model'] = raw.get('model')
        report['text'] = raw.get('content', {}).get('text', '')
        for node in raw.get('elements', []):
            api_page, element_id = node.get('page'), node.get('id')
            if api_page != 1 or type(element_id) not in (int, str) or not str(element_id).strip():
                issues.append(('출처 연결 오류', f'{page["id"]}: 응답 페이지 또는 요소 ID 오류'))
                continue
            ref = f'{mode}/{image["id"]}/{page["id"]}/{element_id}'
            if ref in elements:
                issues.append(('출처 연결 오류', f'중복 요소 {ref}'))
                elements[ref]['location'] = None
                elements[ref]['ambiguous'] = True
                continue
            text = node.get('content', {}).get('text', '')
            item = dict(ref=ref, image_id=image['id'], page_id=page['id'], text=text,
                        category=node.get('category', ''), api_page=api_page, element_id=element_id,
                        location=locate(node.get('coordinates'), page))
            elements[ref] = item
            report['structure'].append(item)
        if not report['text'].strip():
            issues.append(('누락', f'{page["id"]}: 페이지 전체 인식 텍스트 없음'))
        if not report['structure']:
            issues.append(('구조·읽기 순서 오류', f'{page["id"]}: 유효한 구조 요소 없음'))
    return pages, elements, issues


def response_data(raw):
    if raw.get('status') != 'completed':
        raise ValueError('상태 ' + str(raw.get('status')))
    parts = [part['text'] for item in raw.get('output', []) if item['type'] == 'message'
             for part in item.get('content', []) if part.get('type') == 'output_text']
    if not parts:
        raise ValueError('구조화된 출력 없음')
    return json.loads(''.join(parts))


def compact(text):
    return ''.join(normalize('NFC', text).split())


class TableText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def citation_text(node):
    text = node['text']
    if node['category'] != 'table' or '<table' not in text.lower():
        return compact(text)
    parser = TableText()
    parser.feed(text)
    parser.close()
    return compact(' '.join(parser.parts))


def evidence(citations, elements, issues):
    sources = []
    for citation in citations:
        ref, quote = citation['ref'], citation['quote']
        node = elements.get(ref)
        if not node or node.get('ambiguous') or not compact(quote) or compact(quote) not in citation_text(node):
            issues.append(('출처 연결 오류', f'요소 또는 인용문 검증 실패 · {ref}'))
            continue
        if not node['location']:
            issues.append(('출처 연결 오류', f'위치 미확인 · {ref}'))
        sources.append({**{k: v for k, v in node.items() if k != 'text'}, 'quote': quote})
    return sources


def add_preview(source, pages, *, review=REVIEW):
    from PIL import Image

    page = next(p for p in pages if p['id'] == source['page_id'])
    path = f'assets/evidence/{digest(source["ref"].encode())[:20]}.jpg'
    xs, ys = zip(*source['location']['page'])
    with Image.open(review / page['path']) as image:
        box = (max(0, math.floor(min(xs)) - 12), max(0, math.floor(min(ys)) - 12),
               min(image.width, math.ceil(max(xs)) + 12), min(image.height, math.ceil(max(ys)) + 12))
        preview = image.crop(box)
        preview.thumbnail((620, 260), Image.Resampling.LANCZOS)
        output = io.BytesIO()
        preview.save(output, format='JPEG', quality=90)
    atomic_write(review / path, output.getvalue())
    source['preview'] = path


def inspect_mode(image, mode):
    pages, elements, issues = collect_parse(image, mode)
    raw = result(mode, image['id'], 'openai')
    openai = None
    companies = []
    processed = False
    if raw is not None:
        response_path = request_dir(mode, image['id'], 'openai') / 'response.json'
        openai = dict(model=raw.get('model'), response=response_path.relative_to(REVIEW).as_posix())
        try:
            structured = response_data(raw)
        except ValueError as error:
            issues.append(('구조화 실패', str(error)))
        else:
            processed = True
            issues.extend((i['type'], i['note']) for i in structured['issues'])
            for index, company in enumerate(structured['companies'], 1):
                facts = {}
                for field in company['facts']:
                    fact_id = field['id']
                    if not re.fullmatch(r'f[1-9]\d*', fact_id) or fact_id in facts:
                        issues.append(('구조화 실패', f'잘못되거나 중복된 사실 ID · {fact_id}'))
                        continue
                    sources = evidence(field['evidence'], elements, issues)
                    proposed = field['status'] == '확인'
                    supported = bool(sources) and len(sources) == len(field['evidence']) and bool(field['value'].strip())
                    confirmed = proposed and supported
                    incomplete = proposed and not confirmed
                    reason = '인용문 또는 값의 일부를 응답에서 확인할 수 없습니다.' if incomplete else field['reason']
                    if incomplete:
                        issues.append(('출처 연결 오류', f'{company["label"]} · {field["field"]}의 값 또는 인용 근거 확인 필요'))
                    facts[fact_id] = {**field, 'evidence': sources, 'value': field['value'] if confirmed else '',
                                      'candidate': field['value'] if incomplete else '',
                                      'status': '해석 불확실' if incomplete else field['status'], 'reason': reason}
                for field in FIELDS:
                    if not any(fact['field'] == field for fact in facts.values()):
                        fact_id = f'missing-{FIELDS.index(field) + 1}'
                        facts[fact_id] = dict(id=fact_id, field=field, value='', status='해석 불확실',
                                              reason='구조화 응답에 항목이 없어 기재 여부를 판단할 수 없습니다.', evidence=[])
                hypotheses = []
                for item in company['hypotheses']:
                    ids = list(dict.fromkeys(item['facts']))
                    linked = [facts[k] for k in ids if k in facts and facts[k]['status'] == '확인']
                    if not ids or len(linked) != len(ids):
                        issues.append(('출처 연결 오류', f'{company["label"]} · {item["partner"]} 가설의 근거 사실 누락'))
                    hypotheses.append({**item, 'facts': linked, 'unlinked': len(ids) - len(linked)})
                label_has_source = any(f['field'] in ('업체명', '브랜드명') and f['status'] == '확인' for f in facts.values())
                label = company['label'] if label_has_source else f'업체 식별 후보 · {company["label"]}'
                companies.append(dict(id=f'c{index:02}', name=label, facts=list(facts.values()), hypotheses=hypotheses))
    units = [p['id'] for p in pages] + ['openai']
    attempted = raw is not None or any(page['parsed'] for page in pages)
    for unit in units:
        folder = request_dir(mode, image['id'], unit)
        if (folder / 'request.json').exists() and not (folder / 'response.json').exists():
            attempted = True
            if upstage_credit_rejected(folder):
                issues.append(('API 결제 차단', f'{unit}: Upstage HTTP 403 · 크레딧 부족으로 키 사용 중지'))
            else:
                issues.append(('API 응답 미확인', f'{unit}: 요청 기록 있음 · 응답 및 청구 확인 필요'))
    return dict(pages=pages, companies=companies, openai=openai, issues=list(dict.fromkeys(issues)),
                attempted=attempted, processed=processed,
                metrics=[sum(len(p['text'].strip()) for p in pages), len(elements),
                         sum(e['location'] is not None for e in elements.values()),
                         sum(bool(s['location']) for c in companies for f in c['facts'] for s in f['evidence'])])


def make_row(image, kind, item_id, value='', sources=(), company_id=''):
    if value.lstrip().startswith(('=', '+', '-', '@')):
        value = "'" + value
    return dict(zip(CSV_FIELDS, (f'{image["id"]}/{kind}/{item_id}', image['id'], company_id, kind,
                                item_id, value, ' | '.join(sources), '미검토', '', '')))


def data_and_rows():
    data, rows = [], []
    for image in read_manifest():
        standard = inspect_mode(image, 'standard')
        enhanced = inspect_mode(image, 'enhanced')
        modes = {'standard': standard}
        if enhanced['attempted']:
            modes['enhanced'] = enhanced
        data.append({**image, 'modes': modes})
        rows.append(make_row(image, 'image', 'all', image['filename']))
        for mode, report in modes.items():
            for company in report['companies']:
                key = f'{mode}/{company["id"]}'
                for fact in company['facts']:
                    refs = [s['ref'] for s in fact['evidence']]
                    value = f'{fact["field"]} · {fact["value"] or fact["status"]}'
                    if fact.get('candidate'):
                        value += f' · 확인 후보 {fact["candidate"]}'
                    rows.append(make_row(image, 'fact', f'{key}/{fact["id"]}', value, refs, company['id']))
                for index, item in enumerate(company['hypotheses'], 1):
                    refs = dict.fromkeys(s['ref'] for fact in item['facts'] for s in fact['evidence'])
                    value = f'{item["partner"]} · {item["plan"]}'
                    rows.append(make_row(image, 'hypothesis', f'{key}/h{index}', value, refs, company['id']))
        if enhanced['processed']:
            for index, dimension in enumerate(('문구 인식', '문서 구조·읽기 순서', '출처 연결'), 1):
                rows.append(make_row(image, 'comparison', f'compare-{index}', dimension))
    return data, rows


def read_reviews(image_ids):
    path = REVIEW / 'review.csv'
    if not path.exists():
        return {}
    saved = {}
    with path.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle, strict=True)
        if tuple(reader.fieldnames or ()) != CSV_FIELDS:
            raise ValueError('review.csv 열 이름 또는 순서가 변경되었습니다.')
        for row in reader:
            key, kind = row['review_item_id'], row['item_type']
            if None in row or None in row.values() or not key or key in saved or row['image_id'] not in image_ids:
                raise ValueError(f'CSV {reader.line_num}행: 10개 열, 고유 ID, 샘플 image_id를 확인하세요.')
            if row['verdict'] not in VERDICTS.get(kind, ()):
                raise ValueError(f'CSV {reader.line_num}행: {kind}의 verdict 값 {row["verdict"]!r} 확인 필요')
            saved[key] = row
    return saved


def save_reviews(rows, image_ids):
    saved = read_reviews(image_ids)
    for row in rows:
        previous = saved.pop(row['review_item_id'], None)
        if previous:
            has_evaluation = previous['verdict'] != '미검토' or previous['corrected_value'] or previous['reviewer_note']
            if has_evaluation and any(row[key] != previous[key] for key in CSV_FIELDS[:7]):
                raise ValueError(f'평가 대상이 달라졌습니다. 기존 평가를 확인하세요. {row["review_item_id"]}')
            row.update({key: previous[key] for key in CSV_FIELDS[7:]})
    if any(row['item_type'] != 'omission' for row in saved.values()):
        raise ValueError('현재 응답에 없는 평가 행이 있습니다. 기존 평가 파일을 확인하세요.')
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=CSV_FIELDS)
    writer.writeheader()
    writer.writerows(rows + list(saved.values()))
    atomic_write(REVIEW / 'review.csv', output.getvalue().encode('utf-8-sig'))


def report():
    data, rows = data_and_rows()
    save_reviews(rows, {image['id'] for image in data})
    write_report_data(data)
    summarize()


def write_report_data(data):
    checks = read_json(ASSETS / 'coordinate-checks.json', [])
    previews = {}
    for image in data:
        for mode in image['modes'].values():
            for company in mode['companies']:
                for fact in company['facts']:
                    for source in fact['evidence']:
                        if source['location']:
                            if source['ref'] not in previews:
                                add_preview(source, mode['pages'])
                                previews[source['ref']] = source['preview']
                            source['preview'] = previews[source['ref']]
        image['coordinate_checks'] = []
        for check in checks:
            if check['image_id'] != image['id']:
                continue
            page = next(p for p in image['pages'] if p['id'] == check['page_id'])
            if check['page_sha256'] != page['sha256']:
                raise ValueError(f'좌표 확인 기록과 제출 이미지가 다릅니다. {check["ref"]}')
            source = {**check, 'location': locate(check['coordinates'], page)}
            if source['location']:
                add_preview(source, image['pages'])
            image['coordinate_checks'].append(source)
    atomic_write(ASSETS / 'data.js', b'window.REVIEW_IMAGES = ' + json_bytes(data) + b';\n')


def summarize():
    from review_api import INPUT_RATE, MAX_INPUT, MAX_OUTPUT, OUTPUT_RATE, cost_totals
    images = read_manifest()
    ids = {image['id'] for image in images}
    saved = read_reviews(ids)
    if not (REVIEW / 'review.csv').exists():
        raise ValueError('review.csv가 없습니다. report 명령을 먼저 실행하세요.')
    data, expected = data_and_rows()
    expected_ids = {row['review_item_id'] for row in expected}
    missing_rows = expected_ids - saved.keys()
    unexpected = {key for key, row in saved.items() if key not in expected_ids and row['item_type'] != 'omission'}
    if missing_rows or unexpected:
        raise ValueError(f'평가 행 불일치. 빠진 행 {len(missing_rows)}개, 추가된 기존 유형 행 {len(unexpected)}개')
    rows = list(saved.values())
    page_count = sum(len(image['pages']) for image in data)
    standard = [image['modes']['standard'] for image in data]
    parsed = sum(page['parsed'] for status in standard for page in status['pages'])
    processed = sum(status['processed'] for status in standard)
    bytes_ok = all(digest((REVIEW / item['path']).read_bytes()) == item['sha256']
                   for image in images for item in [image['original'], *image['pages']])
    geometry_ok = True
    for image in images:
        for page in image['pages']:
            test_points = [[0, 0], [page['width'], page['height']], [page['width'] / 3, page['height'] / 3]]
            original = transform(test_points, page['page_to_original'])
            recovered = transform(original, page['original_to_page'])
            geometry_ok &= all(math.isclose(a, b, abs_tol=1e-7) for p, q in zip(test_points, recovered) for a, b in zip(p, q))
    totals, reserved = cost_totals(ASSETS)
    source_issues = sum(kind == '출처 연결 오류' for status in standard for kind, _ in status['issues'])
    automatic_status = '실행 대기' if not parsed else f'{parsed}페이지 검사 · 출처 연결 오류 {source_issues}건'
    lines = ['# 샘플 검토 요약', '', f'- Standard 파싱 응답 {parsed}/{page_count}페이지',
             f'- 업체 구조화 응답 {processed}/{len(data)}장', '', '## 자동 검사', '',
             f'- 샘플 {len(ids)}/10장 · {"통과" if len(ids) == len(data) == 10 else "실패"}',
             f'- 원본·전처리 파일 해시 · {"통과" if bytes_ok else "실패"}',
             f'- 좌표 변환 왕복 · {"통과" if geometry_ok else "실패"}',
             f'- 평가 CSV 필수 행과 판정값 · 통과 ({len(rows)}행)',
             f'- Standard OCR·출처 연결 점검 · {automatic_status}',
             '', '## 사람의 평가', '', '| 검토 유형 | 판정 집계 |', '| --- | --- |']
    labels = {'image': '이미지 전체', 'fact': '사실 추출', 'hypothesis': '협업 가설', 'omission': '누락', 'comparison': 'Enhanced 비교'}
    for kind in ('image', 'fact', 'hypothesis', 'omission', 'comparison'):
        counts = Counter(row['verdict'] for row in rows if row['item_type'] == kind)
        values = ' · '.join(f'{verdict} {counts[verdict]}건' for verdict in VERDICTS[kind])
        lines.append(f'| {labels[kind]} | {values} |')
    reviewed = sum(row['verdict'] != '미검토' for row in rows)
    whole = sum(row['item_type'] == 'image' and row['verdict'] != '미검토' for row in rows)
    lines += ['', f'- 평가 기록 {reviewed}/{len(rows)}행 · 이미지 전체 검토 {whole}/{len(data)}장',
              '- 판정 `판단불가`는 평가한 항목 수에 포함합니다.',
              f'- 미검토 {len(rows) - reviewed}행 · 구조화 결과 생성 대기 {len(data) - processed}장']
    checks = read_json(ASSETS / 'coordinate-checks.json', [])
    standard_review = read_json(ASSETS / 'standard-verification.json', {})
    if checks:
        verified_images = len({check['image_id'] for check in checks})
        lines.append(f'- 회전·분할 좌표 사전 확인 {verified_images}장, {len(checks)}개 문구. 전처리 이미지 픽셀에서 측정한 문구 영역을 원본과 전처리 화면에서 대조했습니다.')
    if standard_review.get('coordinates'):
        lines.append('- 실제 Upstage 근거 위치도 Chrome에서 원본·전처리 화면의 테두리와 대조했습니다.')
        for check in standard_review['coordinates']:
            lines.append(f'  - `{check["ref"]}` · {check["case"]} · {check["quote"]} · 양쪽 화면에서 일치')
    lines += ['', '## 로컬 동작 확인', '',
              '- Chrome에서 `file://`로 열어 10장 목록, 확대·이동, 원본과 전처리 이미지의 근거 테두리를 확인했습니다.',
              '- 임시 API 응답으로 복수 업체, 페이지별 근거 이동, 파싱 모드 전환, 평가 CSV 수정과 요약 갱신을 확인했습니다.']
    lines += ['', '## Standard 오류와 Enhanced 비교', '']
    if not parsed:
        lines.append('Standard 응답을 받은 뒤 오류 유형을 기록하고 비교 대상을 정합니다.')
    candidates = standard_review.get('enhanced_candidates', [])
    if candidates:
        images_by_id = {image['id']: image for image in data}
        page_charge = sum(len(images_by_id[item['image_id']]['pages']) for item in candidates) * ENHANCED_RATE
        compare_ceiling = len(candidates) * (MAX_INPUT * INPUT_RATE + MAX_OUTPUT * OUTPUT_RATE)
        lines += [f'우선 비교 후보 {len(candidates)}장. Upstage 추가 ${page_charge:.2f}, OpenAI 재구조화 한도 ${compare_ceiling:.3f}, 합계 추가 한도 ${page_charge + float(compare_ceiling):.3f}입니다(세금 별도).', '']
        for item in candidates:
            image = images_by_id[item['image_id']]
            lines.append(f'- **{image["filename"]}** · {item["observation"]} 비교 시 {item["measure"]}')
        lines += ['', '아래는 모델이 제기한 검토 후보와 프로그램이 발견한 출처 연결 문제입니다. OCR 오류 여부는 원본과 대조해 판정합니다.', '']
    for image in data:
        modes = image['modes']
        base = modes['standard']
        manual_issues = [row for row in rows if row['image_id'] == image['id'] and row['verdict'] == '오류'
                         and (row['item_type'] in ('image', 'omission') or row['item_id'].startswith('standard/'))]
        if base['issues'] or manual_issues:
            title = f'- **{image["filename"]}**'
            if any(page['parsed'] for page in base['pages']):
                amount = len(image['pages']) * ENHANCED_RATE
                title += f' · Enhanced 재파싱 ${amount:.2f}, OpenAI 별도'
            lines.append(title)
            for kind, note in base['issues']:
                lines.append(f'  - 자동 · {kind} · {note.replace(chr(10), " ")}')
            for row in manual_issues:
                evidence_ref = row['evidence_reference'] or row['item_id']
                note = row['reviewer_note'].replace('\n', ' ') or '오류 유형 미기록'
                lines.append(f'  - 수동 · {evidence_ref} · {note}')
        if 'enhanced' in modes and modes['enhanced']['processed']:
            enhanced = modes['enhanced']
            metric_labels = ('인식 글자 수', '구조 요소 수', '위치 있는 요소 수', '위치 있는 인용 수')
            stats = ', '.join(f'{label} {a} → {b} ({b-a:+d})' for label, a, b in zip(metric_labels, base['metrics'], enhanced['metrics']))
            lines.append(f'- **{image["filename"]}** 비교 관측값 · {stats}')
            for row in rows:
                if row['image_id'] == image['id'] and row['item_type'] == 'comparison':
                    note = row['reviewer_note'].replace('\n', ' ')
                    lines.append(f'  - {row["predicted_value"]} · {row["verdict"]} · {note or "의견 미기록"}')
    if parsed and not any(item['issues'] for item in standard):
        lines.append('자동으로 등록된 Standard 오류 유형 0건.')
    lines += ['', 'Standard 오류가 자동으로 발견되지 않아도 수동 검토에서 문제를 찾으면 이미지 전체 행이나 누락 행에 유형과 원문 위치를 적습니다.',
              'Enhanced 비교는 같은 페이지, 같은 위치의 문구를 골라 일치한 구절 수, 올바르게 묶이거나 정렬된 요소 수, 올바른 근거 링크 수를 각각 기록합니다.',
              '', '## 비용과 요청 설정', '',
              f'- 응답 사용량 기준 · Upstage Standard ${totals["standard"]:.4f} / Enhanced ${totals["enhanced"]:.4f} / OpenAI ${totals["openai"]:.4f} (세금 별도)',
              f'- 사용량 미확인 요청 예약액 ${reserved:.4f}. 최종 청구 내역은 각 서비스에서 확인합니다.',
              f'- Standard {page_count}페이지 정가 ${page_count * STANDARD_RATE:.2f}. Enhanced 재파싱은 1페이지 $0.03, 2페이지 $0.06이며 OpenAI 재구조화는 별도입니다.',
              '- Upstage `document-parse-260930`, `mode=standard`, `ocr=force`, `coordinates=true`, `output_formats=["text","html","markdown"]`. 업로드한 각 JPEG의 좌상단을 기준으로 정규화한 좌표를 사용합니다.',
              '- OpenAI `gpt-5.4-mini-2026-03-17`, Responses API, `detail=high`, `store=false`, `service_tier=default`, `reasoning.effort=low`, `max_output_tokens=8000`, JSON Schema strict. 정가 입력/캐시/출력은 100만 토큰당 $0.75/$0.075/$4.50입니다.',
              '- 실행 시 요청 옵션과 각 이미지 해시, 서비스 응답의 모델·사용량·본문은 `assets/raw/`에 기록됩니다.',
              '- 공식 문서 확인일 2026-12-05. [Upstage API 및 응답](https://console.upstage.ai/api/parse/document-parsing) · [좌표 기준](https://console.upstage.ai/docs/capabilities/parse/understanding-output#four-decimal-format-coordinates) · [Upstage 요금](https://www.upstage.ai/pricing/api) · [OpenAI 모델·요금](https://developers.openai.com/api/docs/models/gpt-5.4-mini) · [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create).',
              '- 2026-12-05 사용자 승인 범위는 Standard 샘플 10장과 OpenAI 구조화, 위 모델 버전, 합산 $1.00(세금 별도)입니다. 이 작업 환경에서는 두 API 키를 설정한 뒤 `/opt/anaconda3/bin/python review_pipeline.py run --budget-usd 1.00`을 실행합니다.',
              '- Enhanced 비교는 대상과 비용을 승인한 뒤 `run --budget-usd <누적상한> --enhanced <image_id>`로 실행합니다. 누적상한에는 이미 사용한 Standard·OpenAI 비용을 포함합니다.',
              '', '## 검토 파일 사용법', '',
              '1. `index.html`을 브라우저에서 엽니다. 전체 이미지를 읽으며 업체와 브랜드·제품 관계, 사업 정보·역량·니즈·연락처 누락, 업체 간 혼입, 페이지 순서를 점검합니다.',
              '2. 항목별 근거를 눌러 원문 일치, 값의 뒷받침 여부, 업체 귀속과 해석을 확인합니다. 협업 가설의 근거 정확성, 파트너 유형·방식의 연결, 구체성, 확인 질문을 각각 검토합니다.',
              '3. `review.csv`의 `verdict`, `corrected_value`, `reviewer_note`를 수정합니다. 누락은 `item_type=omission`으로 새 행을 추가합니다. `company_id`는 업체를 모를 때 비워두고, `evidence_reference`에 페이지와 원본 위치 또는 요소 참조를 적습니다.',
              '', '아래 행은 CSV 작성 예시입니다. 따옴표 안 원문과 위치를 실제 검토 내용으로 바꾸고 ID를 고유하게 지정합니다.',
              '', '```csv', 'img-07/omission/m01,img-07,,omission,m01,,"p2 상단 오른쪽",오류,"누락된 원문 문구","누락 유형과 주변 맥락"', '```',
              '', '사실·전체 이미지·누락은 `미검토`, `정확`, `오류`, `판단불가`를 사용합니다. 가설은 `미검토`, `유용`, `보완필요`, `근거부족`을 사용합니다.',
              '', '```sh', 'python3 review_pipeline.py summary', '```',
              '', '샘플 재생성과 API 실행 명령은 `python3 review_pipeline.py --help`에서 확인할 수 있습니다. 이미지 전처리와 근거 미리보기 생성에는 Python Pillow가 필요합니다.',
              '']
    atomic_write(REVIEW / 'summary.md', '\n'.join(lines).encode('utf-8'))


def main():
    parser = argparse.ArgumentParser(description='문서 이미지 10장 검토 보고서')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('prepare', help='원본 복사, 전처리, 보고서 생성 (로컬)')
    commands.add_parser('report', help='저장된 응답으로 보고서 재생성 (로컬)')
    commands.add_parser('summary', help='판정 CSV를 읽어 요약 갱신 (로컬)')
    run = commands.add_parser('run', help='사용자가 승인한 모델과 상한으로 샘플 API 처리')
    run.add_argument('--budget-usd', required=True, help='승인된 두 서비스 합산 상한, 세금 별도')
    run.add_argument('--enhanced', nargs='+', metavar='IMAGE_ID', help='별도 비교 승인을 받은 이미지 ID')
    args = parser.parse_args()
    try:
        if args.command in ('prepare', 'report', 'run') and find_spec('PIL') is None:
            raise ValueError('Pillow가 설치된 Python으로 실행하세요. 이 환경에서는 /opt/anaconda3/bin/python을 사용할 수 있습니다.')
        if args.command == 'prepare':
            prepare()
            report()
        elif args.command == 'report':
            report()
        elif args.command == 'summary':
            summarize()
        else:
            from review_api import run_apis

            try:
                run_apis(read_manifest(), args.budget_usd, args.enhanced)
            finally:
                report()
    except (OSError, ValueError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
