'use strict';

const images = window.REVIEW_IMAGES ?? [];
const groups = window.REVIEW_GROUPS;
const imageById = new Map(images.map(item => [item.id, item]));
const $ = id => document.getElementById(id);
const viewport = $('viewport');
const stage = $('stage');
const scan = $('scan');
const outline = $('outline');
const context = outline.getContext('2d');
const parsePanel = $('parse-panel');
const parseResults = $('parse-results');
const modeNames = {standard: 'Standard', enhanced: 'Enhanced'};
let image;
let mode = 'standard';
let view;
let selection;
let parsePage;
let scale = 1;
let autoFit = true;
let catalog = 'groups';
let activeGroup;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function button(text, action, className) {
  const node = element('button', text, className);
  node.type = 'button';
  node.addEventListener('click', action);
  return node;
}

function displayStatus(status) {
  if (status.processed) return status.issues.length ? '처리 완료 · 검토 필요' : '처리 완료';
  if (status.pages.some(page => page.parsed)) return '파싱 응답 있음';
  return status.attempted ? '응답 확인 필요' : 'API 실행 대기';
}

function renderList() {
  const query = $('catalog-search').value.trim().normalize('NFKC').toLocaleLowerCase();
  const matches = (...values) => values.join(' ').normalize('NFKC').toLocaleLowerCase().includes(query);
  const items = groups && catalog === 'groups' ? groups.filter(group => matches(group.name, ...group.aliases)).map(group => {
    const item = button('', () => selectGroup(group), 'sample');
    item.setAttribute('aria-current', String(group.id === activeGroup?.id));
    const picture = imageById.get(group.image_ids[0]);
    const thumb = element('img');
    thumb.src = picture.thumbnail;
    thumb.loading = 'lazy';
    thumb.alt = '';
    const label = element('span');
    label.append(element('strong', group.name), element('small', `${group.image_ids.length}장 · ${group.result?.processed ? '구조화 완료' : group.status}`));
    item.append(thumb, label);
    return item;
  }) : images.filter(item => !groups || matches(item.filename, ...item.memberships.map(row => row.company_name)))
    .filter(item => catalog !== 'pending' || needsGroupReview(item)).map(sample => {
    const names = sample.modes.standard.companies.map(company => company.name).join(', ');
    const namesForImage = groups ? [...new Set(sample.memberships.filter(row => row.status !== '제외').map(row => row.company_name).filter(Boolean))].join(', ') : names;
    const status = groups ? (needsGroupReview(sample) ? '그룹 검토 필요' : '그룹 확인') : displayStatus(sample.modes.standard);
    const subtitle = `${status} · ${namesForImage || '업체 결과 대기'}`;
    const item = button('', () => selectImage(sample), 'sample');
    item.title = `${sample.filename}\n${subtitle}`;
    item.setAttribute('aria-current', sample.id === image.id ? 'true' : 'false');
    const thumb = element('img');
    thumb.src = sample.thumbnail ?? sample.pages[0].path;
    thumb.loading = 'lazy';
    thumb.alt = '';
    const label = element('span');
    label.append(element('strong', sample.filename), element('small', subtitle));
    item.append(thumb, label);
    return item;
  });
  $('samples').replaceChildren(...(items.length ? items : [element('p', '검색 결과 없음', 'catalog-empty')]));
}

function needsGroupReview(sample) {
  return sample.memberships.some(row => row.status === '후보' || row.status === '검토 필요');
}

function renderGroupNav() {
  const navigation = $('group-images');
  navigation.hidden = !activeGroup;
  if (!activeGroup) return;
  const buttons = activeGroup.image_ids.map(id => {
    const target = imageById.get(id);
    const item = button(target.filename, () => selectImage(target, false, true));
    item.setAttribute('aria-pressed', String(id === image.id));
    return item;
  });
  navigation.replaceChildren(element('span', `업체 이미지 ${buttons.length}장`), ...buttons);
}

function selectGroup(group) {
  if (!group) return;
  catalog = 'groups';
  activeGroup = group;
  renderCatalogModes();
  selectImage(imageById.get(group.image_ids[0]));
}

function selectImage(sample, focusList = true, keepResults = false) {
  if (!sample) return;
  const wasInList = $('samples').contains(document.activeElement);
  image = sample;
  mode = 'standard';
  view = sample.pages[0].id;
  selection = null;
  parsePage = view;
  $('image-id').textContent = activeGroup ? `${activeGroup.status} · 업체 ${activeGroup.image_ids.length}장` : `${sample.id} · ${sample.pages.length}페이지`;
  $('filename').textContent = activeGroup?.name ?? sample.filename;
  const directionNote = sample.orientation_status === '방향 확인 필요' ? ' · 방향 확인 필요' : '';
  $('sample-reason').textContent = (activeGroup ? `${sample.filename} · ${sample.pages.length}페이지` : sample.reason) + directionNote;
  $('mode').replaceChildren(...Object.keys(sample.modes).map(key => new Option(modeNames[key], key)));
  $('mode-wrap').hidden = Object.keys(sample.modes).length < 2;
  renderList();
  renderGroupNav();
  if (focusList && wasInList) $('samples').querySelector('[aria-current="true"]')?.focus();
  if (!keepResults || !activeGroup) renderResults();
  renderImage();
}

function activePage() {
  return image.pages.find(page => page.id === view);
}

function activeRaster() {
  return activePage() ?? image.original;
}

function drawOutline() {
  context.clearRect(0, 0, outline.width, outline.height);
  const points = selection?.location?.[view === 'original' ? 'original' : 'page'];
  if (!points) return;
  context.beginPath();
  points.forEach(([x, y], index) => index ? context.lineTo(x, y) : context.moveTo(x, y));
  context.closePath();
  context.lineWidth = 6 / scale;
  context.strokeStyle = '#fff';
  context.stroke();
  context.lineWidth = 3 / scale;
  context.strokeStyle = '#c63425';
  context.stroke();
}

function applyZoom(next, center) {
  const raster = activeRaster();
  const defaultCenter = [(viewport.scrollLeft + viewport.clientWidth / 2 - stage.offsetLeft + viewport.offsetLeft) / scale,
    (viewport.scrollTop + viewport.clientHeight / 2) / scale];
  const [x, y] = center ?? defaultCenter;
  scale = Math.min(6, Math.max(0.025, next));
  stage.style.width = `${raster.width * scale}px`;
  stage.style.height = `${raster.height * scale}px`;
  viewport.scrollTo(Math.max(0, x * scale - viewport.clientWidth / 2), Math.max(0, y * scale - viewport.clientHeight / 2));
  $('zoom').textContent = `${Math.round(scale * 100)}%`;
  drawOutline();
}

function fit() {
  const raster = activeRaster();
  autoFit = true;
  applyZoom(Math.min(viewport.clientWidth / raster.width, viewport.clientHeight / raster.height, 1),
    [raster.width / 2, raster.height / 2]);
}

function zoomToEvidence() {
  const points = selection?.location?.[view === 'original' ? 'original' : 'page'];
  if (!points) return;
  const xs = points.map(p => p[0]);
  const ys = points.map(p => p[1]);
  const left = Math.min(...xs);
  const right = Math.max(...xs);
  const top = Math.min(...ys);
  const bottom = Math.max(...ys);
  autoFit = false;
  applyZoom(Math.min(2.2, viewport.clientWidth * 0.78 / (right - left), viewport.clientHeight * 0.7 / (bottom - top)),
    [(left + right) / 2, (top + bottom) / 2]);
}

function renderImage() {
  const page = activePage();
  const raster = activeRaster();
  if (scan.getAttribute('src') !== raster.path) {
    stage.setAttribute('aria-busy', 'true');
    stage.classList.remove('load-failed');
    scan.src = raster.path;
  }
  scan.alt = `${image.filename} ${page ? `${page.id} 전처리` : '원본 전체'}`;
  outline.width = raster.width;
  outline.height = raster.height;
  const switches = [['original', '원본 전체'], ...image.pages.map(p => [p.id, `전처리 · ${p.id}`])];
  $('views').replaceChildren(...switches.map(([id, name]) => {
    const toggle = button(name, () => {
      view = id;
      if (selection && view !== 'original' && view !== selection.page_id) selection = null;
      renderImage();
      $('views').querySelector('[aria-pressed="true"]').focus();
    });
    toggle.setAttribute('aria-pressed', String(id === view));
    return toggle;
  }));
  const active = page ?? image.pages.find(p => p.id === selection?.page_id);
  const transform = active ? ` · 반시계 ${active.rotation_ccw}° · 회전 후 자르기 (${active.crop_rotated.join(', ')})` : '';
  const evidence = selection ? ` · ${selection.page_id} 근거 ${selection.location ? '선택됨' : '위치 미확인'}` : '';
  $('scan-caption').textContent = `${raster.width} × ${raster.height} px${transform}${evidence}`;
  fit();
  zoomToEvidence();
  parsePage = page?.id ?? parsePage;
  updateParsePanel(parsePage);
}

function jumpTo(source) {
  if (image.id !== source.image_id) selectImage(imageById.get(source.image_id), false, true);
  selection = source;
  view = source.page_id;
  renderImage();
  highlightParseElement(true);
  if (matchMedia('(max-width: 760px)').matches) viewport.scrollIntoView({block: 'center'});
}

function sourceCard(source) {
  const card = element('div', '', 'source');
  if (source.quote) card.append(element('blockquote', source.quote));
  const filename = groups && activeGroup ? imageById.get(source.image_id)?.filename : '';
  card.append(button(`근거 보기 · ${filename ? filename + ' · ' : ''}${source.page_id}`, () => jumpTo(source), 'source-button'));
  card.append(element('small', `${source.ref}${source.location ? '' : ' · 위치 미확인'}`, 'secondary'));
  if (source.preview) {
    const preview = element('details');
    preview.append(element('summary', '영역 미리보기'));
    const thumb = element('img');
    thumb.alt = '근거 문구 주변 이미지';
    thumb.src = source.preview;
    thumb.loading = 'lazy';
    preview.append(thumb);
    card.append(preview);
  }
  return card;
}

function factCard(item) {
  const fact = element('div', '', 'fact');
  fact.append(element('strong', item.field), element('p', item.value || item.status));
  if (item.candidate) fact.append(element('p', `확인 후보 · ${item.candidate}`));
  if (item.reason) fact.append(element('p', item.reason, 'secondary'));
  fact.append(...item.evidence.map(sourceCard));
  return fact;
}

function hypothesisCard(item) {
  const hypothesis = element('div', '', 'hypothesis');
  hypothesis.append(element('strong', item.partner), element('p', item.plan),
    element('p', `추론 이유 · ${item.reason}`), element('p', `불확실성 · ${item.uncertainty}`));
  hypothesis.append(element('p', '확인 질문', 'secondary'));
  const questions = element('ul');
  questions.append(...item.questions.map(question => element('li', question)));
  hypothesis.append(questions, element('p', '근거 사실', 'secondary'));
  hypothesis.append(...item.facts.map(factCard));
  if (!item.facts.length || item.unlinked) hypothesis.append(element('p', '확인 가능한 근거 사실이 빠져 있습니다.'));
  return hypothesis;
}

function companyCard(company) {
  const card = element('article', '', 'company');
  card.append(element('h4', company.name));
  const groups = [
    ['업체 정보', company.facts.filter(item => ['업체명', '브랜드명', '사업 정보', '연락처'].includes(item.field)).map(factCard)],
    ...['제품·서비스', '제공 역량', '명시된 니즈'].map(field => [field, company.facts.filter(item => item.field === field).map(factCard)]),
    ['협업 가설', company.hypotheses.map(hypothesisCard)],
  ];
  for (const [title, cards] of groups) {
    const group = element('section', '', 'group');
    group.append(element('h5', title));
    group.append(...(cards.length ? cards : [element('p', '구조화 결과에 항목 없음', 'secondary')]));
    card.append(group);
  }
  return card;
}

function providerDetails(api, description, linkLabel) {
  const info = element('div', '', 'provider-details');
  info.append(element('p', description));
  if (api?.model) info.append(element('code', api.model));
  if (api?.response) {
    const link = element('a', linkLabel);
    link.href = api.response;
    link.target = '_blank';
    link.rel = 'noopener';
    info.append(link);
  }
  return info;
}

function highlightParseElement(reveal = false) {
  if (parsePanel.hidden) return;
  for (const node of parseResults.querySelectorAll('[data-evidence-ref]')) {
    const selected = node.dataset.evidenceRef === selection?.ref;
    if (selected) node.setAttribute('aria-current', 'true');
    else node.removeAttribute('aria-current');
    if (!selected || !reveal) continue;
    const offset = node.getBoundingClientRect().top - parseResults.getBoundingClientRect().top;
    parseResults.scrollTop += offset - 12;
  }
}

function updateParsePanel(pageId) {
  if (parsePanel.hidden) return;
  const pages = image.modes[mode].pages;
  const page = pages.find(item => item.id === pageId) ?? pages[0];
  parsePage = page.id;
  const pageKey = `${mode}/${image.id}/${page.id}`;
  if (parseResults.dataset.page !== pageKey) {
    const pageSelect = $('parse-page');
    pageSelect.replaceChildren(...pages.map(item => new Option(item.id, item.id)));
    pageSelect.value = page.id;
    pageSelect.hidden = pages.length < 2;
    const cards = [providerDetails(page, `${modeNames[mode]} · ${page.id} · 인식 요소 ${page.structure.length}개`, 'Upstage 응답 JSON')];
    if (page.parsed) {
      const fullText = element('details', '', 'detail');
      fullText.append(element('summary', '페이지 전체 인식 텍스트'), element('pre', page.text || '인식 텍스트 미확인'));
      cards.push(fullText);
      for (const node of page.structure) {
        const card = sourceCard({...node, quote: node.text});
        card.classList.add('parse-node');
        card.dataset.evidenceRef = node.ref;
        card.prepend(element('strong', `요소 ${node.element_id} · ${node.category}`, 'parse-node-heading'));
        cards.push(card);
      }
    } else cards.push(element('p', '파싱 응답 대기'));
    parseResults.replaceChildren(...cards);
    parseResults.dataset.page = pageKey;
    parseResults.scrollTop = 0;
  }
  highlightParseElement();
}

function renderResults() {
  const imageResult = image.modes[mode];
  const result = activeGroup?.result ?? imageResult;
  $('results').scrollTop = 0;
  $('status').textContent = activeGroup ? (result.processed ? '업체 구조화 완료' : activeGroup.status) : displayStatus(imageResult);
  const cards = [providerDetails(result.openai, '이미지와 Upstage 결과를 바탕으로 업체 정보와 협업 가설을 구조화합니다.', 'OpenAI 응답 JSON')];
  if (groups && !activeGroup) {
    const section = element('section', '', 'guide');
    section.append(element('h4', '연결된 업체와 페이지'));
    for (const row of image.memberships) {
      const entry = element('div', '', 'fact');
      const target = groups.find(group => group.id === row.company_id);
      if (target && row.status !== '제외') entry.append(button(target.name, () => selectGroup(target), 'source-button'));
      else entry.append(element('strong', row.company_name || '업체 확인 필요'));
      entry.append(element('p', `${row.page_id} · ${row.role} · ${row.status}`, 'secondary'));
      const [providerMode, sourceImageId, pageId] = (row.evidence_reference || '').split('/');
      const sourcePage = imageById.get(sourceImageId)?.modes[providerMode]?.pages.find(page => page.id === pageId);
      const source = sourcePage?.structure.find(node => node.ref === row.evidence_reference);
      if (source) entry.append(sourceCard({...source, quote: source.text}));
      else if (row.evidence_reference) entry.append(element('p', row.evidence_reference));
      if (row.reviewer_note) entry.append(element('p', row.reviewer_note));
      section.append(entry);
    }
    cards.push(section);
  } else if (!result.companies.length) {
    const empty = element('div', '', 'empty');
    const pending = activeGroup && activeGroup.status !== '확정' ? '그룹 확인 후 업체별 구조화를 실행합니다.' : '파싱과 구조화 응답을 받으면 이곳에 업체별 항목과 근거를 표시합니다.';
    empty.append(element('h4', result.processed ? '식별된 업체 없음' : '업체 결과 대기'),
      element('p', result.processed ? '이미지 전체를 읽고 업체 누락 여부를 확인하세요.' : pending));
    cards.push(empty);
  }
  if (result.issues.length) {
    const issues = element('aside', '', 'issues');
    const list = element('ul');
    list.append(...result.issues.map(([type, note]) => element('li', `${type} · ${note}`)));
    issues.append(element('h4', '검토 필요 사항'), list);
    cards.push(issues);
  }
  cards.push(...result.companies.map(companyCard));
  if (image.coordinate_checks.length) {
    const checks = element('details', '', 'detail');
    checks.open = !result.processed;
    checks.append(element('summary', '좌표 사전 확인'), element('p', '원본과 전처리 이미지의 대응을 확인한 문구입니다.'));
    checks.append(...image.coordinate_checks.map(sourceCard));
    cards.push(checks);
  }
  for (const page of activeGroup ? [] : imageResult.pages) {
    const text = element('details', '', 'detail parse-detail');
    text.append(element('summary', `${page.id} 전체 인식 텍스트와 구조`));
    if (page.parsed) {
      text.append(element('pre', page.text || '페이지 전체 인식 텍스트 미확인'));
      const raw = element('a', `Upstage 응답 파일 · ${page.model || '모델 미확인'}`);
      raw.href = page.response;
      const rawLink = element('p');
      rawLink.append(raw);
      text.append(rawLink);
      const structure = element('details');
      structure.append(element('summary', `인식 요소 ${page.structure.length}개 · 응답 순서`));
      structure.append(...page.structure.map(node => sourceCard({...node, quote: node.text || node.category})));
      text.append(structure);
    } else text.append(element('p', '파싱 응답 대기'));
    cards.push(text);
  }
  const guide = element('section', '', 'guide');
  guide.append(element('h4', '검토 순서'));
  const steps = element('ol');
  steps.append(...['원본을 읽고 업체 누락·혼입, 브랜드와 제품 관계, 연락처와 읽기 순서를 확인합니다.',
    '근거를 눌러 문구, 위치, 의미와 업체 귀속을 확인합니다.',
    '협업 가설의 근거와 구체성, 확인 질문을 보고 평가 CSV에 기록합니다.'].map(step => element('li', step)));
  const example = element('a', '누락 행 작성법과 판정값');
  example.href = 'summary.md';
  const note = element('p');
  note.append(example);
  guide.append(steps, note);
  cards.push(guide);
  $('results').replaceChildren(...cards);
}

function renderCatalogModes() {
  const choices = [['groups', '업체 그룹'], ['all', '전체 이미지'], ['pending', '그룹 검토 필요']];
  $('catalog-modes').replaceChildren(...choices.map(([value, label]) => {
    const control = button(label, () => {
      catalog = value;
      activeGroup = null;
      $('catalog-search').value = '';
      if (value === 'groups' && groups.length) selectGroup(groups[0]);
      else selectImage(images.find(item => value !== 'pending' || needsGroupReview(item)) ?? image);
      renderCatalogModes();
      $('catalog-modes').querySelector('[aria-pressed="true"]').focus();
    });
    control.setAttribute('aria-pressed', String(value === catalog));
    return control;
  }));
}

$('plus').addEventListener('click', () => { autoFit = false; applyZoom(scale * 1.35); });
$('minus').addEventListener('click', () => { autoFit = false; applyZoom(scale / 1.35); });
$('fit').addEventListener('click', fit);
scan.addEventListener('load', () => {
  if (scan.currentSrc === scan.src) stage.setAttribute('aria-busy', 'false');
});
scan.addEventListener('error', () => {
  stage.setAttribute('aria-busy', 'false');
  stage.classList.add('load-failed');
});
$('mode').addEventListener('change', event => { mode = event.target.value; selection = null; renderImage(); renderResults(); });
$('compare').addEventListener('click', event => {
  const show = parsePanel.hidden;
  parsePanel.hidden = !show;
  $('columns').classList.toggle('compare', show);
  event.currentTarget.setAttribute('aria-pressed', String(show));
  if (!image) return;
  updateParsePanel(activePage()?.id ?? parsePage);
  highlightParseElement(true);
  if (selection?.location) zoomToEvidence();
  else if (autoFit) fit();
});
$('parse-page').addEventListener('change', event => {
  view = event.target.value;
  if (selection?.page_id !== view) selection = null;
  renderImage();
});
let drag;
viewport.addEventListener('pointerdown', event => {
  if (event.button !== 0 || event.pointerType === 'touch' || event.target !== viewport && event.target !== stage) return;
  drag = {x: event.clientX, y: event.clientY, left: viewport.scrollLeft, top: viewport.scrollTop};
  viewport.setPointerCapture(event.pointerId);
  viewport.classList.add('dragging');
});
viewport.addEventListener('pointermove', event => {
  if (drag) viewport.scrollTo(drag.left + drag.x - event.clientX, drag.top + drag.y - event.clientY);
});
viewport.addEventListener('lostpointercapture', () => { drag = null; viewport.classList.remove('dragging'); });
new ResizeObserver(() => { if (image && autoFit) fit(); }).observe(viewport);

$('overall').textContent = `이미지 ${images.length}장 · 구조화 ${images.filter(sample => sample.modes.standard.processed).length}장`;
if (groups && images.length) {
  document.title = '전체 이미지 업체별 검토';
  document.querySelector('h1').textContent = '전체 이미지 검토';
  $('overall').textContent = `이미지 ${images.length}장 · 그룹 ${groups.length}개 · 구조화 ${groups.filter(group => group.result?.processed).length}개`;
  $('catalog-controls').hidden = false;
  $('grouping-link').hidden = false;
  $('report-switch').textContent = '샘플';
  $('report-switch').href = '../index.html';
  $('catalog-search').addEventListener('input', renderList);
  renderCatalogModes();
  if (groups.length) selectGroup(groups[0]);
  else { catalog = 'all'; renderCatalogModes(); selectImage(images[0]); }
} else if (images.length) selectImage(images[0]);
else $('results').textContent = '보고서 데이터 파일을 확인하세요.';
