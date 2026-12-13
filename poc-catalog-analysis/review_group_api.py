"""Turn confirmed groups into source-linked company reviews within the approved budget."""
import base64
import json
import re
from concurrent.futures import ThreadPoolExecutor

import review_api as api
import review_pipeline as sample
from review_full import ASSETS, FULL, STANDARD, identity_name, key
from review_pipeline import atomic_write, digest, evidence, json_bytes, read_json, request_dir, response_data

INSTRUCTIONS = api.INSTRUCTIONS + '''
이 요청의 대상 업체 그룹 한 곳에 대해 companies에 하나의 결과를 만든다. 파일명과 그룹 라벨은 문서를 찾는 단서로 이용한다.
같은 문서에 나오는 제조사, 브랜드, 유통사, 참가사 정보를 서로 합치지 않는다. 판매처·수입사·제조사로 구분해 명시된 관계만 기록한다.
같은 사실이 여러 이미지에서 확인되면 한 항목에 합치고 해당 근거를 함께 인용한다. 같은 속성의 값이 상충하면 각 값과 문서 위치를 별도 사실로 유지하고 issues에 값 충돌 유형을 기록한다.
기존 facts의 출처로 문서 요소를 사용한다. 후속 통합의 경우 부분 결과에 포함된 출처 참조와 인용문을 그대로 가져온다.''' 
SCHEMA = {**api.SCHEMA, 'properties': {**api.SCHEMA['properties'],
          'issues': api.array(api.obj(type=dict(type='string', enum=(*sample.ERROR_TYPES, '값 충돌')), note=api.STRING))}}


def docs_for(group, images, parsed):
    docs = []
    for row in group['memberships']:
        image = images[row['image_id']]
        page = next(p for p in parsed[image['id']][0] if p['id'] == row['page_id'])
        if not page['parsed']:
            continue
        nodes = page['structure']
        if row['role'] == '문서에 표시된 관련 업체':
            nodes = [n for n in nodes if n['ref'] == row['evidence_reference']]
        docs.append((image, page, row, nodes))
    return docs


def group_signature(group, docs):
    inputs = [(im['id'], p['id'], p['sha256'], r['role'], sorted(n['ref'] for n in nodes)) for im, p, r, nodes in docs]
    return digest(json_bytes([group['name'], inputs, INSTRUCTIONS, SCHEMA, api.OPENAI_MODEL]))[:18]


def selected_docs(group, parsed):
    # Group reports use the exact same membership and evidence scope as the requests.
    images = {r['image_id']: {'id': r['image_id'], 'filename': r['filename']} for r in group['memberships']}
    return docs_for(group, images, parsed)


def input_parts(group, docs):
    result = [dict(type='input_text', text=f'대상 업체 후보 {group["name"]} · {group["id"]}')]
    for image, page, row, nodes in docs:
        content = dict(image=image['filename'], page=page['id'], role=row['role'], elements=[
            {k: node[k] for k in ('ref', 'text', 'category')} for node in nodes])
        result.append(dict(type='input_text', text=json.dumps(content, ensure_ascii=False)))
        if row['role'] != '문서에 표시된 관련 업체':
            url = 'data:image/jpeg;base64,' + base64.b64encode(api.checked_image(page, review=FULL)).decode()
            result.append(dict(type='input_image', image_url=url, detail='high'))
    return result


def request(folder, inputs, hashes, budget, secret):
    if api.existing(folder, review=FULL):
        raw = read_json(folder / 'response.json')
        if raw.get('model') != api.OPENAI_MODEL or not raw.get('usage'):
            raise ValueError(f'OpenAI 모델 또는 사용량 확인 필요 · {folder.relative_to(FULL)}')
        return raw
    shared = dict(model=api.OPENAI_MODEL, instructions=INSTRUCTIONS,
                  input=[dict(role='user', content=inputs)], reasoning={'effort': 'low'}, truncation='disabled',
                  text={'format': dict(type='json_schema', name='company_review', strict=True, schema=SCHEMA)})
    counts, reserved = api.cost_totals(ASSETS)
    if sum(counts.values()) + reserved + api.MAX_OUTPUT * api.OUTPUT_RATE > budget:
        raise ValueError('승인 상한에서 업체 구조화 응답 한도를 예약할 수 없습니다.')
    count_path = folder / 'input_tokens'
    counted = read_json(count_path / 'response.json')
    if counted is None:
        counted = api.post(api.OPENAI_URL + '/input_tokens', secret, json_bytes(shared), 'application/json', count_path, review=FULL)
    tokens = counted.get('input_tokens')
    if type(tokens) is not int or tokens <= 0:
        raise ValueError(f'입력 토큰 확인 실패 · {folder.relative_to(FULL)}')
    if tokens > api.MAX_INPUT:
        return None
    options = dict(shared, max_output_tokens=api.MAX_OUTPUT, store=False, service_tier='default')
    logged = {k: v for k, v in options.items() if k != 'input'}
    logged.update(detail='high', counted_input_tokens=tokens, submitted_sha256=hashes)
    raw = api.chargeable_post(api.OPENAI_URL, secret, json_bytes(options), 'application/json', folder, 'openai', logged,
                              tokens * api.INPUT_RATE + api.MAX_OUTPUT * api.OUTPUT_RATE, budget, review=FULL)
    if raw.get('model') != api.OPENAI_MODEL or not raw.get('usage'):
        raise ValueError(f'OpenAI 모델 또는 사용량 확인 필요 · {folder.relative_to(FULL)}')
    return raw


def run_group(group, docs, budget, secret, revision, part='full'):
    folder = request_dir(STANDARD, group['id'], f'{revision}-{part}', review=FULL)
    hashes = [p['sha256'] for _, p, _, _ in docs]
    raw = request(folder, input_parts(group, docs), hashes, budget, secret)
    if raw is not None and raw.get('status') == 'completed':
        return raw, folder
    if len(docs) == 1:
        raise ValueError(f'단일 페이지 구조화 한도 또는 응답 확인 필요 · {group["name"]}')
    half = len(docs) // 2
    left, _ = run_group(group, docs[:half], budget, secret, revision, part + '-a')
    right, _ = run_group(group, docs[half:], budget, secret, revision, part + '-b')
    merge = request_dir(STANDARD, group['id'], f'{revision}-{part}-merge', review=FULL)
    text = json.dumps(dict(company=group['name'], task='두 부분 결과를 통합하세요.',
                           partial_results=[response_data(left), response_data(right)]), ensure_ascii=False)
    merged = request(merge, [dict(type='input_text', text=text)], [], budget, secret)
    if merged is None or merged.get('status') != 'completed':
        raise ValueError(f'그룹 통합 응답 확인 필요 · {group["name"]}')
    return merged, merge


def unify_company(generated):
    companies = [c for c in generated['companies'] if c['facts'] or c['hypotheses']]
    if len(companies) == 1:
        return companies[0]
    labels = {key(c['label'].split('·', 1)[0]) for c in companies}
    if len(labels) != 1 or not companies:
        raise ValueError('업체 그룹 응답에 서로 다른 업체 또는 유효 항목 누락이 있습니다.')
    company_names = [{key(identity_name(f['value'])) for f in c['facts']
                      if f['field'] == '업체명' and f['status'] == '확인'} for c in companies]
    named = [names - {''} for names in company_names if names - {''}]
    if named and not set.intersection(*named):
        raise ValueError('같은 그룹 안에서 서로 다른 업체명이 반환되어 귀속 확인이 필요합니다.')
    facts, hypotheses = [], []
    for fragment in companies:
        remap = {}
        for fact in fragment['facts']:
            fid = f'f{len(facts) + 1}'
            remap.setdefault(fact['id'], fid)
            facts.append({**fact, 'id': fid})
        for item in fragment['hypotheses']:
            hypotheses.append({**item, 'facts': [remap.get(fid, f'unresolved-{fid}') for fid in item['facts']]})
    return dict(label=companies[0]['label'], facts=facts, hypotheses=hypotheses)


def run_groups(groups, images, parsed, budget, secret):
    eligible = [g for g in groups if g['status'] == '확정']

    def structure_group(group):
        docs = docs_for(group, images, parsed)
        if len(docs) != len(group['memberships']):
            return '파싱 미완료'
        rev = group_signature(group, docs)
        marker = ASSETS / 'group-results' / f'{group["id"]}.json'
        previous = read_json(marker, {})
        if previous.get('revision') == rev and previous.get('response'):
            return '기존 응답 재사용'
        try:
            raw, folder = run_group(group, docs, budget, secret, rev)
            generated = response_data(raw)
            unify_company(generated)
        except ValueError as exc:
            # An uncertain paid request or insufficient budget remains visible and stops this run.
            if '승인 상한' in str(exc) or 'HTTP ' in str(exc) or '요청이 있습니다' in str(exc) or '연결 또는' in str(exc):
                raise
            atomic_write(marker, json_bytes(dict(revision=rev, error=str(exc))))
            return '구조화 검토 필요'
        response_path = (folder / 'response.json').relative_to(FULL).as_posix()
        atomic_write(marker, json_bytes(dict(revision=rev, model=raw['model'], response=response_path)))
        return '응답 저장'

    with ThreadPoolExecutor(max_workers=4) as workers:
        for start in range(0, len(eligible), 4):
            batch = eligible[start:start + 4]
            for i, (group, status) in enumerate(zip(batch, workers.map(structure_group, batch)), start + 1):
                print(f'OpenAI 업체 {i}/{len(eligible)} · {group["name"]} · {status}', flush=True)


def group_report(group, parsed):
    docs = selected_docs(group, parsed)
    marker = read_json(ASSETS / 'group-results' / f'{group["id"]}.json', {})
    empty = dict(companies=[], issues=[], openai=None, processed=False, attempted=False)
    if marker.get('revision') != group_signature(group, docs) or len(docs) != len(group['memberships']):
        return empty
    if not marker.get('response'):
        return {**empty, 'attempted': True, 'issues': [('구조화 확인 필요', marker.get('error', '응답 미확인'))]}
    raw = read_json(FULL / marker['response'])
    result = response_data(raw)
    company = unify_company(result)
    issues = [(i['type'], i['note']) for i in result['issues']]
    available = {node['ref']: node for _, _, _, nodes in docs for node in nodes}
    pages = {(image['id'], page['id']): page for image, page, _, _ in docs}
    facts = {}
    distinct = {}
    for field in company['facts']:
        fact_id = field['id']
        if fact_id in facts or not re.fullmatch(r'f[1-9]\d*', fact_id):
            issues.append(('출처 연결 오류', f'잘못되거나 중복된 사실 ID · {fact_id}'))
            continue
        proposed = field['status'] == '확인'
        sources = evidence(field['evidence'], available, issues)
        confirmed = proposed and len(sources) == len(field['evidence']) and bool(sources) and bool(field['value'].strip())
        if proposed and not confirmed:
            issues.append(('출처 연결 오류', f'{field["field"]} 값 또는 인용 근거 확인 필요'))
        value = field['value'] if confirmed else ''
        fact = {**field, 'evidence': sources, 'value': value,
                'status': '해석 불확실' if proposed and not confirmed else field['status'],
                'candidate': field['value'] if proposed and not confirmed else '',
                'reason': '값 또는 인용 근거 확인 필요' if proposed and not confirmed else field['reason']}
        text = value or fact['candidate'] or fact['reason']
        claim = field['field'], fact['status'], sample.compact(text).casefold()
        previous = distinct.get(claim)
        if previous is not None:
            existing_refs = {(s['ref'], s['quote']) for s in previous['evidence']}
            previous['evidence'].extend(s for s in sources if (s['ref'], s['quote']) not in existing_refs)
            facts[fact_id] = previous
            continue
        distinct[claim] = fact
        facts[fact_id] = fact
    for kind in sample.FIELDS:
        if not any(f['field'] == kind for f in facts.values()):
            fid = f'missing-{sample.FIELDS.index(kind) + 1}'
            facts[fid] = dict(id=fid, field=kind, value='', status='해석 불확실', reason='구조화 응답에서 항목 확인 필요', evidence=[])
    hypotheses = []
    seen_hypotheses = set()
    for hypothesis in company['hypotheses']:
        fact_ids = list(dict.fromkeys(hypothesis['facts']))
        linked = {facts[fid]['id']: facts[fid] for fid in fact_ids if fid in facts and facts[fid]['status'] == '확인'}
        unlinked = sum(fid not in facts or facts[fid]['status'] != '확인' for fid in fact_ids)
        if unlinked or not fact_ids:
            issues.append(('출처 연결 오류', f'{hypothesis["partner"]} 가설의 근거 사실 확인 필요'))
        signature = (hypothesis['partner'], hypothesis['plan'], tuple(linked))
        if signature in seen_hypotheses:
            continue
        seen_hypotheses.add(signature)
        hypotheses.append({**hypothesis, 'facts': list(linked.values()), 'unlinked': unlinked})
    unique_facts = {f['id']: f for f in facts.values()}
    for fact in unique_facts.values():
        for source in fact['evidence']:
            if source['location']:
                page = pages[(source['image_id'], source['page_id'])]
                preview = f'assets/evidence/{digest(source["ref"].encode())[:20]}.jpg'
                if (FULL / preview).exists():
                    source['preview'] = preview
                else:
                    sample.add_preview(source, [page], review=FULL)
    return dict(companies=[dict(id=group['id'], name=group['name'], facts=list(unique_facts.values()), hypotheses=hypotheses)],
                openai=dict(model=marker['model'], response=marker['response']),
                issues=list(dict.fromkeys(issues)), attempted=True, processed=True)
