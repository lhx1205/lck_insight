"""LCK Insight 04-4 — local official-source-based document manifest.
Run from anywhere: python scripts/04_4_build_official_manifest.py
Reads local source JSON only. Never downloads, embeds, or modifies source files.
"""
import argparse
import csv
import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from urllib.parse import urlparse


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def filehash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean(value):
    # Keep original line/paragraph boundaries for later section-aware chunking.
    value = unescape(str(value or ''))
    value = re.sub(r'<\s*br\s*/?\s*>', '\n', value, flags=re.I)
    value = re.sub(r'<[^>]*>', ' ', value)
    value = value.replace('\u200b', '').replace('\ufeff', '')
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in value.splitlines()]
    return '\n'.join(line for line in lines if line).strip()


def valid_url(url):
    try:
        p = urlparse(url)
        return p.scheme == 'https' and bool(p.netloc)
    except (TypeError, ValueError):
        return False


def dump_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def dump_jsonl(path, items):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8') as f:
        for item in items:
            f.write(json.dumps(item, ensure_ascii=False) + '\n')


def run(root):
    riot = root / 'data' / 'riot'
    processed = root / 'data' / 'processed'
    reportdir = root / 'reports'
    base_file = riot / 'champion.json'
    detail_file = riot / 'champion_details.json'
    patch_dir = riot / 'patch_notes'
    fearless_file = riot / 'fearless' / 'fearless_rules.json'
    reference_csv = processed / 'fearless_rules_03_4.csv'
    source_files = [base_file, detail_file, fearless_file]
    problems, warnings, pending = [], [], []
    for path in source_files:
        if not path.is_file():
            problems.append(f'필수 원본 파일 없음: {path.relative_to(root)}')
    if not patch_dir.is_dir():
        problems.append('패치 폴더 없음: data/riot/patch_notes')
    if problems:
        raise RuntimeError('; '.join(problems))

    base = json.loads(base_file.read_text(encoding='utf-8-sig'))
    details = json.loads(detail_file.read_text(encoding='utf-8-sig'))
    fearless = json.loads(fearless_file.read_text(encoding='utf-8-sig'))
    base_data = base.get('data', {})
    detail_data = details.get('data', {})
    if not isinstance(base_data, dict) or not isinstance(detail_data, dict):
        raise ValueError('Champion JSON data must be dictionaries')
    if set(base_data) != set(detail_data):
        problems.append('기본 정보와 상세 정보 챔피언 ID 집합 불일치')
    if base.get('version') != details.get('version'):
        problems.append('Data Dragon 버전 불일치')
    if len(base_data) != 173 or len(detail_data) != 173:
        problems.append('챔피언 후보 수가 173건이 아님')

    docs = []
    version = str(base.get('version', ''))
    for cid in sorted(set(base_data) & set(detail_data)):
        b, d = base_data[cid], detail_data[cid]
        if cid != d.get('id') or cid != b.get('id'):
            problems.append(f'ID 불일치: {cid}')
        if b.get('name') != d.get('name'):
            problems.append(f'챔피언 이름 불일치: {cid}')
        passive = d.get('passive') or {}
        skills = d.get('skills') or {}
        fields = [f'챔피언: {d.get("name", "")}', f'Riot ID: {cid}',
                  f'칭호: {d.get("title", "")}', f'배경: {d.get("lore", "")}',
                  f'패시브 {passive.get("name", "")}: {passive.get("description", "")}']
        if not clean(d.get('lore')) or not clean(passive.get('description')):
            problems.append(f'배경 또는 패시브 비어 있음: {cid}')
        for slot in 'QWER':
            skill = skills.get(slot) or {}
            if not clean(skill.get('name')) or not clean(skill.get('description')):
                problems.append(f'스킬 누락: {cid}/{slot}')
            fields.append(f'{slot} {skill.get("name", "")}: {skill.get("description", "")}')
        source_url = f'https://ddragon.leagueoflegends.com/cdn/{version}/data/ko_KR/champion/{cid}.json'
        docs.append(dict(document_id=f'champion_detail:{cid}', document_type='champion_detail',
            title=f'{d.get("name", cid)} 챔피언 상세 설명', language='ko-KR',
            source='Riot Data Dragon', source_kind='official_data_dragon_snapshot',
            source_url=source_url, source_file='data/riot/champion_details.json',
            source_record_id=cid, data_version=version, patch_version=None,
            published_date=None, year=None, event=None, scope='item',
            item_id=f'champion:{cid}', champion_id=cid,
            content=clean('\n'.join(fields))))

    patch_files = sorted(patch_dir.glob('patch_*.json'))
    if len(patch_files) != 37:
        problems.append(f'패치 파일 37개 기대, 실제 {len(patch_files)}')
    patch_dates_missing = []
    for path in patch_files:
        payload = json.loads(path.read_text(encoding='utf-8-sig'))
        patch = str(payload.get('patch', '')).strip()
        title = clean(payload.get('title'))
        raw_text = payload.get('content', '')
        content = clean(raw_text)
        url = str(payload.get('url', '')).strip()
        date_match = re.search(r'\b(20\d{2}-\d{2}-\d{2})(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z)?\b', str(raw_text)[:1500])
        published_date = date_match.group(1) if date_match else None
        if not published_date:
            patch_dates_missing.append(path.name)
        if patch != path.stem.removeprefix('patch_'):
            problems.append(f'패치명 불일치: {path.name} vs {patch}')
        if not content or not title:
            problems.append(f'패치 본문/제목 비어 있음: {path.name}')
        if not valid_url(url):
            problems.append(f'패치 URL 형식 오류: {path.name}')
        docs.append(dict(document_id=f'patch:{patch}', document_type='patch_note',
            title=title, language=str(payload.get('language', '')),
            source=str(payload.get('source', 'Riot Games')),
            source_kind='official_patch_article_local_copy', source_url=url,
            source_file=f'data/riot/patch_notes/{path.name}',
            source_record_id=patch, data_version=None, patch_version=patch,
            published_date=published_date, year=int('20' + patch.split('.')[0][-2:]) if patch.startswith('14.') else (2025 if patch.startswith('25.') else 2026 if patch.startswith('26.') else None),
            event=None, scope='unassigned', item_id=None, champion_id=None,
            content=content))

    fdocs = fearless.get('documents', [])
    if not isinstance(fdocs, list) or len(fdocs) != 2:
        problems.append('피어리스 요약 2건이 아님')
        fdocs = fdocs if isinstance(fdocs, list) else []
    for item in fdocs:
        docid = str(item.get('id', '')).strip()
        url = str(item.get('url', '')).strip()
        if not docid or not valid_url(url) or not clean(item.get('content')):
            problems.append(f'피어리스 문서 필수 필드 오류: {docid}')
        docs.append(dict(document_id=docid, document_type='fearless_summary',
            title=clean(item.get('title')), language='ko-KR' if 'ko-KR/' in url else 'en',
            source=str(item.get('source', 'LoL Esports')),
            source_kind='official_source_based_project_summary',
            source_url=url, source_file='data/riot/fearless/fearless_rules.json',
            source_record_id=docid, data_version=None, patch_version=None,
            published_date=item.get('published_date'), year=item.get('year'),
            event=item.get('event'), scope='global', item_id=None, champion_id=None,
            content=clean(item.get('content'))))

    ids = [x['document_id'] for x in docs]
    duplicate_ids = [k for k, n in Counter(ids).items() if n > 1]
    if duplicate_ids:
        problems.append(f'문서 ID 중복: {duplicate_ids}')
    if len(docs) != 212:
        problems.append(f'총 후보 수 212건 기대, 실제 {len(docs)}')
    types = Counter(x['document_type'] for x in docs)
    if dict(types) != {'champion_detail': 173, 'patch_note': 37, 'fearless_summary': 2}:
        problems.append(f'유형별 문서 수 불일치: {dict(types)}')
    if patch_dates_missing:
        warnings.append(f'패치 본문 앞부분에서 발행일 추출 불가: {patch_dates_missing}')
    invalid_source = [d['document_id'] for d in docs if not valid_url(d['source_url'])]
    if invalid_source:
        problems.append('소스 URL 형식 오류: ' + ','.join(invalid_source))
    hashes = [x['content_hash'] for x in []]  # kept explicit below
    for d in docs:
        d['content_hash'] = sha(d['content'])
        d['content_length'] = len(d['content'])
    if any(d['content_length'] == 0 for d in docs):
        problems.append('빈 본문 존재')

    refs = {'present': reference_csv.is_file(), 'rows': None, 'unknown_source_document_ids': [],
            'unverified_source_document_ids': []}
    if reference_csv.is_file():
        with reference_csv.open(newline='', encoding='utf-8-sig') as f:
            rows = list(csv.DictReader(f))
        refs['rows'] = len(rows)
        found = set(ids)
        refs['unknown_source_document_ids'] = sorted(set(row.get('source_document_id', '') for row in rows) - found)
        # This table's baseline may refer to a contextual ID, not an indexed document.
        if refs['unknown_source_document_ids']:
            warnings.append('03-4 CSV 참조 ID 일부는 현 212건의 document_id에 없음; 자동 문서 생성 금지')
    else:
        pending.append('03-4 적용기준 CSV가 로컬에 없어 교차 참조는 확인하지 못함')
    pending.extend([
        '공식 웹페이지 URL의 실시간 접속 및 본문/날짜 일치 여부 미검증',
        '패치 노트의 챔피언별 변경 섹션 연결/효과 해석은 후속 단계에서 검증',
        '피어리스 2건은 Riot 공식 규정 전문이 아니라 프로젝트 요약; 시점별 규정과 대회별 근거 재확인 필요',
        '문서 선별 Prompt 1/2 및 RAG 2 청킹/색인은 04-5/04-6에서 수행',
        '패치 37건은 확보된 부분집합이며 전체 LCK 적용 패치의 완전 커버리지를 의미하지 않음',
    ])
    manifest = []
    for d in docs:
        manifest.append({k:v for k,v in d.items() if k != 'content'})
    report = dict(stage='04-4', checked_at_utc=datetime.now(timezone.utc).isoformat(),
        status='local_checks_passed_with_pending_evidence' if not problems else 'failed',
        source_files={str(p.relative_to(root)).replace('\\','/'): filehash(p) for p in source_files},
        counts=dict(total_documents=len(docs), **dict(types), distinct_document_ids=len(set(ids)),
                    empty_documents=sum(x['content_length'] == 0 for x in docs),
                    patch_dates_extracted=len(patch_files)-len(patch_dates_missing)),
        checks=dict(candidate_count_212=len(docs)==212, unique_document_ids=len(ids)==len(set(ids)),
                    original_sources_read_only=True, manifest_content_separated=True,
                    all_have_source_urls=not invalid_source, all_have_text=all(d['content_length']>0 for d in docs)),
        fearless_rule_table_reference=refs, warnings=warnings, errors=problems, pending=pending,
        output_files=['data/processed/04_4_official_manifest.jsonl',
                      'data/processed/04_4_official_documents.jsonl',
                      'reports/04_4_official_manifest_report.json'])
    if problems:
        dump_json(reportdir/'04_4_official_manifest_report.json', report)
        print('[04-4] FAILED:', '; '.join(problems))
        return 1
    dump_jsonl(processed/'04_4_official_manifest.jsonl', manifest)
    dump_jsonl(processed/'04_4_official_documents.jsonl', docs)
    dump_json(reportdir/'04_4_official_manifest_report.json', report)
    print(f'[04-4] status: {report["status"]}')
    print(f'[04-4] candidate docs: {len(docs)} (champions={types["champion_detail"]}, patches={types["patch_note"]}, fearless={types["fearless_summary"]})')
    print(f'[04-4] unique IDs: {len(set(ids))}, empty docs: {report["counts"]["empty_documents"]}')
    print(f'[04-4] warnings: {len(warnings)}, pending: {len(pending)}')
    print('[04-4] manifest: data/processed/04_4_official_manifest.jsonl')
    print('[04-4] documents: data/processed/04_4_official_documents.jsonl')
    print('[04-4] report: reports/04_4_official_manifest_report.json')
    return 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    raise SystemExit(run(args.root.resolve()))
