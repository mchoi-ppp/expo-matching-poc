"""Prepare all scans, reconcile company membership, and build the local review."""
import argparse
import csv
import fcntl
import io
import json
import os
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation
from pathlib import Path
from shutil import copy2
from threading import Lock
from time import monotonic, sleep
from unicodedata import normalize

from PIL import Image

import review_api as api
import review_pipeline as sample
from review_pipeline import atomic_write, collect_parse, digest, json_bytes, read_json, request_dir, transform

ROOT = sample.ROOT
FULL = sample.REVIEW / 'full'
ASSETS = FULL / 'assets'
STANDARD = 'standard'
DIRECTORY = '경기도 펫산업'
SERIES_BRANDS = {'마야': "Nature's Protection", '인도어': "Nature's Protection", '몬지코라아': 'Monge',
                 '미니 어덜트 멸치': 'Monge', '미니 어덜트 치킨': 'Monge'}
NAME_ALIASES = {'달인테크': ('달인 TECH', 'DALINTECH'), '매기앤보': ('Maggie & Bo', 'maggienbo'),
                'Monge': ('몬지코리아', '몬지 내추럴', '몬지 비와일드'),
                "Nature's Protection": ('네이쳐스프로텍션', '네이처스프로텍션')}
GROUP_FIELDS = ('image_id', 'filename', 'page_id', 'company_id', 'company_name', 'role', 'status', 'evidence_reference', 'reviewer_note')
GROUP_STATES = {'확정', '검토 필요', '후보', '제외'}


def key(value):
    return ''.join(c for c in normalize('NFKC', value).casefold() if c.isalnum())


def identifier(prefix, value):
    return f'{prefix}-{digest(value.encode())[:12]}'


def series_for(filename):
    stem = Path(filename).stem
    series, sep, number = stem.rpartition('_')
    return (series, int(number)) if sep and number.isascii() and number.isdecimal() else (stem, 0)


def link_copy(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_file():
        return
    try:
        os.link(source, target)
    except OSError:
        copy2(source, target)


def jpeg(image, path):
    output = io.BytesIO()
    image.convert('RGB').save(output, format='JPEG', quality=95, subsampling=0)
    data = output.getvalue()
    atomic_write(FULL / path, data)
    return digest(data)


def page_images(original, image_id, rotation, split):
    width, height = original.size
    operations = {90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_270}
    oriented = original.transpose(operations[rotation]) if rotation else original
    w, h = oriented.size
    cuts = [(0, 0, w // 2, h), (w // 2, 0, w, h)] if split else [(0, 0, w, h)]
    matrix = {0: [1, 0, 0, 0, 1, 0], 90: [0, 1, 0, -1, 0, width],
              180: [-1, 0, width, 0, -1, height], 270: [0, -1, height, 1, 0, 0]}[rotation]
    pages = []
    for index, (x0, y0, x1, y1) in enumerate(cuts, 1):
        pixels = oriented.crop((x0, y0, x1, y1))
        pixels.thumbnail((3000, 3000), Image.Resampling.LANCZOS)
        pw, ph = pixels.size
        sx, sy = pw / (x1 - x0), ph / (y1 - y0)
        a, b, c, d, e, f = matrix
        a, b, c, d, e, f = sx * a, sx * b, sx * (c - x0), sy * d, sy * e, sy * (f - y0)
        det = a * e - b * d
        inverse = [e / det, -b / det, (b * f - e * c) / det,
                   -d / det, a / det, (d * c - a * f) / det]
        path = f'assets/images/{image_id}/p{index}.jpg'
        pages.append(dict(id=f'p{index}', path=path, width=pw, height=ph, sha256=jpeg(pixels, path),
                          rotation_ccw=rotation, crop_rotated=[x0, y0, x1, y1], resize=[sx, sy],
                          original_to_page=[a, b, c, d, e, f], page_to_original=inverse))
    thumb = oriented.copy()
    thumb.thumbnail((210, 210), Image.Resampling.LANCZOS)
    return pages, thumb


def local_reading(readings, preferred=None):
    if not readings:
        return {'rotation': preferred or 0, 'lines': [], 'score': 0}
    if preferred is not None:
        return next((r for r in readings if r['rotation'] == preferred), readings[0])
    return readings[0]


def sample_reuse(image, original_sample):
    if not original_sample:
        return 0
    reused = 0
    for page, old in zip(image['pages'], original_sample['pages']):
        folder = request_dir(STANDARD, original_sample['id'], old['id'])
        recorded = read_json(folder / 'request.json', {})
        request = recorded.get('options', {})
        raw = read_json(folder / 'response.json', {})
        if (request != {**api.PARSE_OPTIONS, 'mode': STANDARD, 'submitted_sha256': page['sha256']}
                or raw.get('model') != api.UPSTAGE_MODEL):
            continue
        dest = request_dir(STANDARD, image['id'], page['id'], review=FULL)
        if not (dest / 'request.json').is_file():
            atomic_write(dest / 'response.json', (folder / 'response.json').read_bytes())
            atomic_write(dest / 'request.json', json_bytes({**recorded, 'reused_from': str(folder.relative_to(sample.REVIEW))}))
            if (folder / 'http.json').exists():
                atomic_write(dest / 'http.json', (folder / 'http.json').read_bytes())
        reused += bool(read_json(dest / 'request.json', {}).get('reused_from'))
    return reused


def prepare(ocr_file):
    source = ROOT / 'data'
    scans = {normalize('NFC', obj['filename']): obj['readings'] for obj in
             (json.loads(line) for line in ocr_file.read_text().splitlines() if line.strip())} if ocr_file else {}
    old_by_hash = {image['original']['sha256']: image for image in sample.read_manifest()}
    files = {normalize('NFC', path.name): path for path in source.iterdir() if path.suffix.lower() in ('.jpg', '.jpeg', '.png')}
    if len(files) != 261:
        raise ValueError(f'입력 이미지 261장을 예상했으나 {len(files)}장을 찾았습니다.')
    if ocr_file and set(scans) != set(files):
        raise ValueError(f'로컬 OCR 결과가 완성되면 준비를 실행하세요. {len(scans)}/{len(files)}장')
    pictures, ocr = [], {}
    for filename, path in sorted(files.items(), key=lambda row: series_for(row[0])):
        name, number = series_for(filename)
        image_id = identifier('img', filename)
        original_sha = digest(path.read_bytes())
        old = old_by_hash.get(original_sha)
        original_path = f'assets/images/{image_id}/original{path.suffix.lower()}'
        link_copy(path, FULL / original_path)
        if digest((FULL / original_path).read_bytes()) != original_sha:
            raise ValueError(f'원본 바이트가 바뀌었습니다. {filename}')
        prior_rotation = old['pages'][0]['rotation_ccw'] if old else None
        reading = local_reading(scans.get(filename, []), prior_rotation)
        rotation = prior_rotation if old else reading['rotation']
        with Image.open(path) as original:
            width, height = original.size
            if original.getexif().get(274, 1) != 1:
                raise ValueError(f'EXIF 방향을 먼저 정규화해야 합니다. {filename}')
            landscape = (width > height) != (rotation in (90, 270))
            # The directory's company spreads each carry two exhibitor listings.
            split = len(old['pages']) == 2 if old else (name == DIRECTORY and landscape and number not in (1, 2, 3, 16))
            pages, thumb = page_images(original, image_id, rotation, split)
            thumb_path = f'assets/images/{image_id}/thumb.jpg'
            jpeg(thumb, thumb_path)
        image = dict(id=image_id, filename=filename, series=name, order=number, thumbnail=thumb_path,
                     reason=f'파일 계열 {name}', pages=pages,
                     original=dict(path=original_path, width=width, height=height, sha256=original_sha),
                     orientation_status='샘플에서 확인' if old else 'OCR 방향 후보' if reading['score'] >= 10 else '방향 확인 필요')
        image['reused'] = sample_reuse(image, old)
        pictures.append(image)
        ocr[image_id] = reading['lines']
    atomic_write(ASSETS / 'manifest.json', json_bytes(pictures))
    atomic_write(ASSETS / 'local-ocr.json', json_bytes(ocr))
    return pictures


def manifest():
    images = read_json(ASSETS / 'manifest.json')
    if not images:
        raise ValueError('먼저 prepare 명령으로 전체 이미지를 준비하세요.')
    return images


def page_lines(lines, image, page):
    if len(image['pages']) == 1:
        return lines
    left = page['id'] == 'p1'
    return [line for line in lines if (line['x'] + line['width'] / 2 < 0.5) == left]


def directory_name(items):
    candidates = []
    skip = re.compile(r'경기도|펫산업|박람회|브랜드소개|booth|mail|gyeonggi|https?|@|호관|참가기업|홈페이지', re.I)
    for text in items:
        line = text.strip()
        if 2 <= len(line) <= 46 and not skip.search(line) and len(key(line)) >= 2 and not key(line).isdecimal():
            candidates.append(line)
    return candidates[0] if candidates else ''


def directory_page_name(page, nodes, lines):
    title_nodes = []
    for ref, node in nodes.items():
        polygon = (node['location'] or {}).get('page', [])
        if not polygon:
            continue
        ys = [y / page['height'] for _, y in polygon]
        if 0.10 < min(ys) < 0.20 and node['category'] in ('paragraph', 'heading1', 'heading2'):
            name = directory_name([node['text']])
            if name:
                title_nodes.append((max(ys) - min(ys), name, ref))
    if title_nodes:
        _, name, ref = max(title_nodes)
        return name, ref
    upper = sorted((line for line in lines if 0.105 < line['y'] < 0.20), key=lambda line: (-line['height'], line['y']))
    name = directory_name([line['text'] for line in upper])
    return name, mention(nodes, name)


def identity_name(value):
    return re.sub(r'\b(?:inc|ltd|corp)\b\.?|㈜|\(주\)|주식회사', '', value, flags=re.I).strip().strip(',')


def membership(image, page, name, role, status, evidence='', note=''):
    return dict(zip(GROUP_FIELDS, (image['id'], image['filename'], page['id'], identifier('co', key(identity_name(name))) if name else '',
                                   name, role, status, evidence, note)))


def mention(nodes, label):
    name = key(identity_name(label))
    if len(name) < 2:
        return ''
    for ref, node in nodes.items():
        if name.isascii() and len(name) <= 3:
            if re.search(rf'(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])', node['text'].casefold()):
                return ref
        elif name in key(node['text']):
            return ref
    return ''


def name_reference(nodes, name):
    return next((ref for alias in (name, *NAME_ALIASES.get(name, ())) if (ref := mention(nodes, alias))), '')


def printed_roles(nodes):
    pattern = re.compile(r'\[(제조사|제조원|수입원|수입업소|판매원|유통전문판매원)\]\s*([^,\n\[]+)')
    found = {}
    for ref, node in nodes.items():
        for role, text in pattern.findall(node['text']):
            label = re.split(r'\s+(?:경기도|서울(?:특별시)?|인천(?:광역시)?|부산(?:광역시)?|충청[남북]도)\b', text, maxsplit=1)[0].strip()
            if 2 <= len(label) <= 65 and key(label):
                found.setdefault(key(identity_name(label)), (label, role, ref))
    return found.values()


def grouping_rows(images, parsed):
    ocr = read_json(ASSETS / 'local-ocr.json', {})
    rows = []
    series_names = {im['series'] for im in images if im['series'] != DIRECTORY}
    for image in images:
        series = image['series']
        nodes = parsed[image['id']][1]
        for page in image['pages']:
            page_nodes = {ref: node for ref, node in nodes.items() if node['page_id'] == page['id']}
            lines = page_lines(ocr.get(image['id'], []), image, page)
            if series == DIRECTORY:
                if image['order'] in (1, 2, 3):
                    rows.append(membership(image, page, '', '공용 자료', '제외', '책자 표지·배치도·소개면'))
                    continue
                name, ref = directory_page_name(page, page_nodes, lines)
                if name:
                    title = key(name)
                    same_series = [existing for existing in series_names if any(
                        len(key(alias)) >= 3 and key(alias) in title for alias in (existing, *NAME_ALIASES.get(existing, ())))]
                    company = same_series[0] if len(same_series) == 1 else name
                    rows.append(membership(image, page, company, '참가업체', '확정' if ref else '후보', ref or f'로컬 OCR · {name}',
                                           '책자 내 업체 표제'))
                else:
                    rows.append(membership(image, page, '', '공용 자료', '검토 필요', '책자 표제 또는 업체 표제를 확인하세요.'))
                continue
            name = SERIES_BRANDS.get(series, series)
            local_names = (name, *NAME_ALIASES.get(name, ()))
            local_match = next((line['text'] for line in lines if any(key(label) in key(line['text']) for label in local_names)), '')
            product = series in SERIES_BRANDS
            ref = name_reference(page_nodes, name)
            status = '확정' if ref else '후보'
            role = '제품/브랜드 관련' if product else '주요 업체/브랜드'
            evidence_ref = ref or (f'로컬 OCR · {local_match}' if local_match else '파일명 계열')
            rows.append(membership(image, page, name, role, status, evidence_ref,
                                   '법인·브랜드·유통사 관계는 페이지별 문구로 확인' if product else ''))
            for label, printed_role, link in printed_roles(page_nodes):
                normalized = key(identity_name(label))
                if normalized == key(identity_name(name)) or (name == 'Monge' and normalized.startswith('monge')):
                    continue
                rows.append(membership(image, page, label, '문서에 표시된 관련 업체', '확정', link,
                                       f'표기 역할 {printed_role} · 해당 업체를 명시한 요소에서만 사실 추출'))
    by_image = {im['id']: im['series'] for im in images}
    confirmed = {(r['company_id'], by_image[r['image_id']]): r['evidence_reference']
                 for r in rows if r['status'] == '확정' and r['role'] in ('주요 업체/브랜드', '제품/브랜드 관련')}
    for row in rows:
        anchor = confirmed.get((row['company_id'], by_image[row['image_id']]))
        if row['status'] == '후보' and anchor and row['role'] in ('주요 업체/브랜드', '제품/브랜드 관련'):
            row['status'] = '확정'
            row['evidence_reference'] = anchor
            row['reviewer_note'] = '같은 파일 계열의 다른 페이지에서 이름 확인'
    return rows


def csv_write(path, fields, rows):
    buffer = io.StringIO(newline='')
    writer = csv.DictWriter(buffer, fields)
    writer.writeheader()
    writer.writerows(rows)
    atomic_write(path, buffer.getvalue().encode('utf-8-sig'))


def group_key(row):
    return row['image_id'], row['page_id'], row['company_id']


def reconcile(images, parsed):
    path = FULL / 'grouping.csv'
    # Save the last generated state so human corrections are kept on a later report run.
    auto_path = ASSETS / 'grouping-baseline.json'
    prior = {group_key(r): r for r in read_json(auto_path, [])}
    edits = {}
    if path.is_file():
        with path.open(encoding='utf-8-sig', newline='') as handle:
            reader = csv.DictReader(handle, strict=True)
            if tuple(reader.fieldnames or ()) != GROUP_FIELDS:
                raise ValueError('grouping.csv 열 이름과 순서를 확인하세요.')
            seen = set()
            for row in reader:
                identity = group_key(row)
                if None in row or None in row.values() or row['status'] not in GROUP_STATES or identity in seen:
                    raise ValueError(f'grouping.csv {reader.line_num}행 상태 또는 중복을 확인하세요.')
                seen.add(identity)
                if row != prior.get(identity):
                    edits[identity] = row
    generated = grouping_rows(images, parsed)
    known_pages = {(im['id'], page['id']): im['filename'] for im in images for page in im['pages']}
    for row in edits.values():
        if known_pages.get((row['image_id'], row['page_id'])) != row['filename']:
            raise ValueError(f'수정 행의 이미지와 페이지가 일치하지 않습니다. {row["image_id"]}/{row["page_id"]}')
    rows = {group_key(r): r for r in generated}
    rows.update(edits)
    result = list(rows.values())
    csv_write(path, GROUP_FIELDS, result)
    atomic_write(auto_path, json_bytes(generated))
    return result


def make_groups(rows, image_by_id):
    groups = {}
    for row in rows:
        gid = row['company_id']
        if not gid or row['status'] == '제외':
            continue
        group = groups.setdefault(gid, dict(id=gid, name=row['company_name'], memberships=[], image_ids=[], aliases=[]))
        group['memberships'].append(row)
        if row['image_id'] not in group['image_ids']:
            group['image_ids'].append(row['image_id'])
        series = image_by_id[row['image_id']]['series']
        if series not in group['aliases']:
            group['aliases'].append(series)
    for group in groups.values():
        states = {row['status'] for row in group['memberships']}
        group['status'] = '확정' if states == {'확정'} else '검토 필요' if states & {'확정', '검토 필요'} else '후보'
    return sorted(groups.values(), key=lambda group: (group['name'].casefold(), group['id']))


def load_parse(images):
    for image in images:
        for page in image['pages']:
            folder = request_dir(STANDARD, image['id'], page['id'], review=FULL)
            if not (folder / 'response.json').exists():
                continue
            request = read_json(folder / 'request.json', {})
            if request.get('options', {}).get('submitted_sha256') != page['sha256']:
                raise ValueError(f'파싱을 요청한 페이지와 현재 전처리 파일이 다릅니다. {image["filename"]} {page["id"]}')
    return {im['id']: collect_parse(im, STANDARD, review=FULL) for im in images}


def api_issues(im, base):
    # Include current API errors for unfinished pages without dropping those images from the report.
    notes = []
    for page in base[0]:
        folder = request_dir(STANDARD, im['id'], page['id'], review=FULL)
        if (folder / 'request.json').exists() and not page['parsed']:
            status = read_json(folder / 'http.json', {}).get('status', '응답 미확인')
            notes.append(['API 응답 확인 필요', f'{page["id"]} · {status}'])
    return notes


def report():
    from review_group_api import group_report

    images = manifest()
    parsed = load_parse(images)
    rows = reconcile(images, parsed)
    image_by_id = {im['id']: im for im in images}
    groups = make_groups(rows, image_by_id)
    members = defaultdict(list)
    for row in rows:
        members[row['image_id']].append(row)
    for group in groups:
        if group['status'] == '확정':
            group['result'] = group_report(group, parsed)
    for im in images:
        raw_pages, _, issues = parsed[im['id']]
        im['memberships'] = members[im['id']]
        im['modes'] = {STANDARD: dict(pages=raw_pages, companies=[], issues=issues + api_issues(im, parsed[im['id']]),
                                      attempted=any(p['parsed'] for p in raw_pages), processed=False)}
        im['coordinate_checks'] = []
    for name in ('index.html', 'assets/review.js', 'assets/review.css'):
        atomic_write(FULL / name, (sample.REVIEW / name).read_bytes())
    atomic_write(ASSETS / 'data.js', b'window.REVIEW_IMAGES = ' + json_bytes(images) + b';\nwindow.REVIEW_GROUPS = ' + json_bytes(groups) + b';\n')
    write_review(images, groups)
    summarize(images, groups, rows)
    return images, groups


def write_review(images, groups):
    rows = [sample.make_row(im, 'image', 'all', im['filename']) for im in images]
    for group in groups:
        for company in group.get('result', {}).get('companies', []):
            owner = {'id': group['image_ids'][0]}
            for fact in company['facts']:
                value = f'{fact["field"]} · {fact["value"] or fact["status"]}'
                if fact.get('candidate'):
                    value += f' · 확인 후보 {fact["candidate"]}'
                rows.append(sample.make_row(owner, 'fact', f'{group["id"]}/{fact["id"]}', value,
                                            [s['ref'] for s in fact['evidence']], group['id']))
            for index, item in enumerate(company['hypotheses'], 1):
                refs = dict.fromkeys(s['ref'] for fact in item['facts'] for s in fact['evidence'])
                rows.append(sample.make_row(owner, 'hypothesis', f'{group["id"]}/h{index}', f'{item["partner"]} · {item["plan"]}', refs, group['id']))
    path = FULL / 'review.csv'
    prior = {}
    if path.exists():
        with path.open(encoding='utf-8-sig', newline='') as handle:
            prior = {row['review_item_id']: row for row in csv.DictReader(handle)}
    for row in rows:
        old = prior.pop(row['review_item_id'], None)
        if not old:
            continue
        evaluated = old['verdict'] != '미검토' or old['corrected_value'] or old['reviewer_note']
        if evaluated and any(old[name] != row[name] for name in sample.CSV_FIELDS[:7]):
            raise ValueError(f'기존 평가와 새 항목이 달라졌습니다. {row["review_item_id"]}')
        row.update({name: old[name] for name in sample.CSV_FIELDS[7:]})
    for row in prior.values():
        if row['item_type'] == 'omission':
            rows.append(row)
        elif row['verdict'] != '미검토' or row['corrected_value'] or row['reviewer_note']:
            raise ValueError(f'기존 평가가 연결된 항목의 그룹을 먼저 확인하세요. {row["review_item_id"]}')
    for row in rows:
        if row['verdict'] not in sample.VERDICTS[row['item_type']]:
            raise ValueError(f'review.csv 판정이 유효하지 않습니다. {row["review_item_id"]}')
    csv_write(path, sample.CSV_FIELDS, rows)


def summarize(images, groups, rows):
    pages = [page for im in images for page in im['modes'][STANDARD]['pages']]
    totals, reserved = api.cost_totals(ASSETS)
    roles = Counter(row['status'] for row in rows)
    group_states = Counter(group['status'] for group in groups)
    processed = sum(bool(group.get('result', {}).get('processed')) for group in groups)
    with (FULL / 'review.csv').open(encoding='utf-8-sig', newline='') as handle:
        evaluations = list(csv.DictReader(handle))
    verdicts = Counter(row['verdict'] for row in evaluations)
    evaluation_lines = ['| 검토 항목 | 판정 |', '| --- | --- |']
    for kind, label in (('image', '이미지 전체'), ('fact', '사실 추출'), ('hypothesis', '협업 가설'), ('omission', '누락')):
        counts = Counter(row['verdict'] for row in evaluations if row['item_type'] == kind)
        statuses = ' · '.join(f'{status} {counts[status]}건' for status in sample.VERDICTS[kind])
        evaluation_lines.append(f'| {label} | {statuses} |')
    referenced = {(row['image_id'], row['page_id']) for row in rows if row['status'] == '확정' and row['company_id']}
    image_pages = {(im['id'], p['id']) for im in images for p in im['pages']}
    if image_pages != {(row['image_id'], row['page_id']) for row in rows}:
        raise ValueError('그룹 검토표에서 누락되거나 존재하지 않는 이미지·페이지가 있습니다.')
    review_issues = Counter(kind for report in [*(im['modes'][STANDARD] for im in images),
                                                *(g.get('result', {}) for g in groups)]
                            for kind, _ in report.get('issues', []))
    text = ['# 전체 이미지 검토', '', f'- 입력 {len(images)}장 · 전처리 {len(pages)}페이지',
            f'- 방향 확인 필요 {sum(im["orientation_status"] == "방향 확인 필요" for im in images)}장',
            f'- Upstage Standard {sum(p["parsed"] for p in pages)}/{len(pages)}페이지 · 기존 샘플 재사용 {sum(im["reused"] for im in images)}페이지',
            f'- 후보 업체 그룹 {len(groups)}개 · 확정 {group_states["확정"]} · 검토 필요 {group_states["검토 필요"]} · 후보 {group_states["후보"]}',
            f'- OpenAI 업체별 구조화 {processed}/{len(groups)}개 · 업체 귀속 페이지 {len(referenced)}/{len(pages)}',
            f'- 이미지–페이지 귀속 행 {len(rows)}개 · 확정 {roles["확정"]} · 검토 필요 {roles["검토 필요"]} · 후보 {roles["후보"]} · 제외 {roles["제외"]}',
            '- 자동 검토 사항 ' + (' · '.join(f'{k} {v}건' for k, v in review_issues.items()) or '0건'),
            f'- 사람 평가 완료 {len(evaluations) - verdicts["미검토"]}/{len(evaluations)}행', '', *evaluation_lines, '',
            '## 비용', '',
            f'- 추가 사용량 기준 Upstage ${totals["standard"]:.4f} / OpenAI ${totals["openai"]:.4f} · 사용량 미확인 요청 예약액 ${reserved:.4f}',
            '- 사용자 승인 모델과 상한 2026-12-06 · Upstage Document Parse Standard `document-parse-260930` · OpenAI `gpt-5.4-mini-2026-03-17` · 추가 합산 $12.00(세금 별도)',
            '', '## 검토', '',
            '- 업체 목록에서 원본 이미지와 업체별 결과를 선택합니다. 전체 이미지와 그룹 검토 필요 목록에서 귀속을 확인합니다.',
            '- 그룹 확정에는 인식된 업체 표제, 파일 계열의 검증 근거, 사람이 확인한 배정을 사용합니다. 사실과 가설 판정은 평가 CSV에 기록합니다.',
            '- `grouping.csv`의 `status`를 `확정`, `검토 필요`, `후보`, `제외`로 수정할 수 있습니다. 근거 참조와 의견도 남길 수 있습니다.',
            '- `review.csv`에서 판정을 기록한 후 `/opt/anaconda3/bin/python review_full.py report`로 보고서를 갱신합니다.',
            '- 업체 ID는 현재 표시된 확인 가능한 명칭의 식별자입니다. 브랜드와 법인 관계가 불명확하면 원문 근거와 검토 상태를 유지합니다.', '']
    atomic_write(FULL / 'summary.md', '\n'.join(text).encode())


def run_parse(images, budget, key_value):
    throttle = Lock()
    next_request = 0.0

    def parse_image(image):
        nonlocal next_request
        for page in image['pages']:
            folder = request_dir(STANDARD, image['id'], page['id'], review=FULL)
            if not (folder / 'response.json').is_file():
                with throttle:
                    sleep(max(0, next_request - monotonic()))
                    next_request = monotonic() + 0.45
            api.parse_page(image, page, STANDARD, key_value, budget, review=FULL)

    with ThreadPoolExecutor(max_workers=3) as workers:
        for start in range(0, len(images), 3):
            for index, _ in enumerate(workers.map(parse_image, images[start:start + 3]), start + 1):
                if index % 20 == 0 or index == len(images):
                    print(f'Upstage 이미지 {index}/{len(images)}장 파싱 완료', flush=True)


def main():
    parser = argparse.ArgumentParser(description='전체 이미지 업체별 검토')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('prepare').add_argument('--ocr', type=Path)
    commands.add_parser('report')
    for name in ('parse', 'structure', 'run'):
        commands.add_parser(name).add_argument('--budget-usd', required=True, type=Decimal)
    args = parser.parse_args()
    if args.command == 'prepare':
        prepare(args.ocr)
        report()
        return
    if args.command == 'report':
        report()
        return
    budget = args.budget_usd
    if not budget.is_finite() or not 0 < budget <= 12:
        raise ValueError('전체 작업의 승인 상한은 양수 USD 금액으로, 최대 $12입니다.')
    (ASSETS / 'raw').mkdir(parents=True, exist_ok=True)
    with (ASSETS / 'raw' / '.run.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            images = manifest()
            if args.command in ('parse', 'run'):
                run_parse(images, budget, os.environ['UPSTAGE_API_KEY'])
            if args.command in ('structure', 'run'):
                from review_group_api import run_groups

                parsed = load_parse(images)
                groups = make_groups(reconcile(images, parsed), {im['id']: im for im in images})
                run_groups(groups, {im['id']: im for im in images}, parsed, budget, os.environ['OPENAI_API_KEY'])
        finally:
            report()


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, InvalidOperation, KeyError) as error:
        raise SystemExit(str(error)) from error
