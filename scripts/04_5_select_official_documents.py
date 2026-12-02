"""04-5: GMS Prompt1 -> cached local manifest search -> Prompt2 selection.
Run: python scripts/04_5_select_official_documents.py --champion Azir --question "아지르의 스킬과 피어리스 드래프트 규칙은?"
Offline structure test: add --dry-run (does NOT test Prompt1/Prompt2).
Reads 04-4 files without modification. No remote Riot collection, embedding, or indexing.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

DEFAULT_GMS_URL = 'https://gms.ssafy.io/gmsapi/api.openai.com/v1/'
QUERY_TYPES = {'item', 'champion_detail', 'patch_note', 'fearless_rule'}
INTENTS = {'knowledge', 'stats', 'mixed'}


def digest(x):
    return hashlib.sha256(x.encode('utf-8')).hexdigest()


def read_jsonl(path):
    if not path.is_file():
        raise FileNotFoundError(f'Missing 04-4 output: {path}')
    return [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]


def write_json(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def json_reply(text):
    text = str(text).strip()
    text = re.sub(r'^```(?:json)?\s*', '', text, flags=re.I)
    text = re.sub(r'\s*```$', '', text)
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError('LLM must return a JSON object')
    return obj


def validate_input(manifest, docs, champion_id):
    manifest_by_id = {x['document_id']: x for x in manifest}
    docs_by_id = {x['document_id']: x for x in docs}
    if len(manifest) != 212 or len(docs) != 212 or len(manifest_by_id) != 212 or set(manifest_by_id) != set(docs_by_id):
        raise ValueError('04-4 candidate manifest/documents count or ID set mismatch')
    required = f'champion_detail:{champion_id}'
    if required not in manifest_by_id:
        raise ValueError(f'Required champion detail is missing: {required}')
    for ident, rec in manifest_by_id.items():
        doc = docs_by_id[ident]
        if doc.get('content_hash') != rec.get('content_hash') or digest(doc.get('content', '')) != rec.get('content_hash'):
            raise ValueError(f'Content hash mismatch for {ident}')
    return manifest_by_id, docs_by_id, required


def llm_json(model, instruction, payload):
    from langchain_core.messages import SystemMessage, HumanMessage
    response = model.invoke([SystemMessage(content=instruction), HumanMessage(content=json.dumps(payload, ensure_ascii=False))])
    content = response.content
    if not isinstance(content, str):
        raise ValueError('Unexpected GMS response content type')
    return json_reply(content)


def prompt1(model, champion_id, name, question):
    instruction = ("너는 LCK/LoL 공식 자료 검색 전문가다. 다음 JSON 입력에서 검색어를 추출한다. "
        "JSON 객체만 반환한다. 스키마: {item_id:string, champion_id:string, intent:'knowledge'|'stats'|'mixed', "
        "queries:[{query:string,type:'item'|'champion_detail'|'patch_note'|'fearless_rule',required:boolean}]}. "
        "검색어는 1~4개, 반드시 해당 챔피언 공식 상세 검색어 1개를 포함한다. "
        "질문에 없는 패치번호·시점·규칙을 만들어내지 않는다. 전 시즌의 피어리스 적용을 가정하지 않는다.")
    obj = llm_json(model, instruction, {'item_id':f'champion:{champion_id}', 'champion_id':champion_id, 'champion_name_ko':name, 'question':question})
    if obj.get('item_id') != f'champion:{champion_id}' or obj.get('champion_id') != champion_id or obj.get('intent') not in INTENTS:
        raise ValueError('Prompt1 item/intent JSON schema mismatch')
    queries = obj.get('queries')
    if not isinstance(queries, list) or not 1 <= len(queries) <= 4:
        raise ValueError('Prompt1 must return 1-4 queries')
    seen, cleaned = set(), []
    for q in queries:
        if not isinstance(q, dict) or q.get('type') not in QUERY_TYPES or not isinstance(q.get('query'), str) or not q['query'].strip():
            raise ValueError('Malformed Prompt1 query')
        key = (q['query'].strip().casefold(), q['type'])
        if key in seen:
            continue
        seen.add(key)
        cleaned.append({'query':q['query'].strip(), 'type':q['type'], 'required':bool(q.get('required', False))})
    if not any(x['type'] in ('item','champion_detail') and (name in x['query'] or champion_id.casefold() in x['query'].casefold()) for x in cleaned):
        cleaned.insert(0, {'query':f'{name} {champion_id} 챔피언 공식 상세 스킬', 'type':'champion_detail', 'required':True})
    # Keep required query if the LLM used all four slots.
    obj['queries'] = cleaned[:4]
    return obj


def tokenize(text):
    return set(re.findall(r'[a-z0-9]+|[가-힣]{2,}', text.casefold()))


def local_search(manifest, queries, name, champion_id, required, max_candidates):
    terms = set().union(*(tokenize(x['query']) for x in queries))
    exclude = {'챔피언','공식','상세','정보','변경','스킬','리그','패치','2025','2026','lck','league','of','legends','the'}
    terms -= exclude
    question = ' '.join(q['query'] for q in queries).casefold()
    wants_rule = bool(re.search(r'피어리스|fearless|드래프트|draft|규칙', question))
    wants_patch = bool(re.search(r'패치|patch|변경|너프|버프', question))
    ranked = []
    for rec in manifest:
        docid = rec['document_id']
        typ = rec['document_type']
        if docid == required:
            ranked.append((100000, docid)); continue
        title = (rec.get('title') or '')
        # Full-patch text must not be used to assign champion-specific relations.
        # 04-6 will establish actual champion-section links before indexing.
        label = ' '.join(str(rec.get(k) or '') for k in ('document_id','title','patch_version','event','year'))
        score = sum(2 for term in terms if term in label.casefold())
        if typ == 'fearless_summary':
            if not wants_rule:
                continue
            score += 20
        elif typ == 'patch_note':
            if not wants_patch:
                continue
            score += 5
        elif typ == 'champion_detail':
            # Only the selected champion detail is relevant by default.
            continue
        if score > 0:
            ranked.append((score, docid))
    ranked.sort(key=lambda item:(-item[0],item[1]))
    ids = [rid for _, rid in ranked[:max_candidates]]
    if required not in ids:
        ids.insert(0, required)
    return ids[:max_candidates]


def prompt2(model, item_id, question, queries, candidate_ids, manifest_by_id, docs_by_id, required):
    candidates = []
    for rid in candidate_ids:
        m = manifest_by_id[rid]
        candidates.append({'document_id':rid, 'title':m.get('title'), 'document_type':m.get('document_type'),
            'source':m.get('source'), 'source_url':m.get('source_url'), 'year':m.get('year'),
            'patch_version':m.get('patch_version'), 'event':m.get('event'),
            'summary':(docs_by_id[rid].get('content') or '')[:280], 'source_kind':m.get('source_kind')})
    instruction = ("너는 LoL 공식 문서 선별 전문가다. 전달된 후보만 선택하고 정확한 JSON 객체만 반환한다. "
        "스키마: {selected_document_ids:[string],rejected_document_ids:[string],reasons:{document_id:string}}. "
        "선택된 챔피언의 상세 문서는 반드시 선택한다. 질문에 직접 관련 있는 후보만 추가한다. "
        "패치 전체에서 특정 챔피언 변경이 확인되지 않으면 패치의 챔피언 관련성을 단정하지 않는다. "
        "피어리스 문서는 공식 규정 원문이 아닌 발표 기반 요약임을 구분한다. 후보 외 ID·URL을 만들지 않는다.")
    obj = llm_json(model, instruction, {'item_id':item_id,'question':question,'queries':queries,'required_document_id':required,'candidates':candidates})
    selected = obj.get('selected_document_ids')
    rejected = obj.get('rejected_document_ids')
    reasons = obj.get('reasons')
    allowed = set(candidate_ids)
    if not isinstance(selected, list) or not isinstance(rejected, list) or not isinstance(reasons, dict):
        raise ValueError('Prompt2 JSON schema mismatch')
    if not all(isinstance(x, str) and x in allowed for x in selected + rejected):
        raise ValueError('Prompt2 returned an ID not in candidates')
    if len(selected) != len(set(selected)) or len(rejected) != len(set(rejected)) or set(selected)&set(rejected):
        raise ValueError('Prompt2 duplicated/overlapped IDs')
    # LLM may omit candidates: program completes the rejected list.
    selected_set = set(selected) | {required}
    obj['selected_document_ids'] = [x for x in candidate_ids if x in selected_set]
    obj['rejected_document_ids'] = [x for x in candidate_ids if x not in selected_set]
    obj['reasons'] = {x: str(reasons.get(x) or ('선택 챔피언 필수 상세 문서' if x == required else '선택되지 않은 후보'))[:300] for x in candidate_ids}
    return obj


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent)
    p.add_argument('--champion', default='Azir')
    p.add_argument('--question', default='아지르의 스킬과 2025 LCK Cup 피어리스 드래프트 규칙을 설명해 줘')
    p.add_argument('--max-candidates', type=int, default=12)
    p.add_argument('--dry-run', action='store_true', help='Check local structure only, without GMS Prompt1/2')
    args = p.parse_args()
    root = args.root.resolve()
    if not 2 <= args.max_candidates <= 30:
        p.error('--max-candidates must be 2..30')
    report_file = root/'reports/04_5_selection_report.json'
    output_file = root/'data/processed/04_5_selection_result.json'
    manifest = read_jsonl(root/'data/processed/04_4_official_manifest.jsonl')
    docs = read_jsonl(root/'data/processed/04_4_official_documents.jsonl')
    manifest_by_id, docs_by_id, required = validate_input(manifest, docs, args.champion)
    champion_name = next((d.get('title','').split(' 챔피언')[0] for d in manifest if d['document_id']==required),args.champion)
    model = None
    if not args.dry_run:
        from dotenv import load_dotenv
        load_dotenv(root/'.env')
        key = os.getenv('GMS_KEY')
        if not key:
            raise ValueError('Missing GMS_KEY in project .env')
        model_id = os.getenv('GMS_CHAT_MODEL')
        if not model_id:
            raise ValueError('Set GMS_CHAT_MODEL to a supported GMS chat model in .env')
        from langchain_openai import ChatOpenAI
        model = ChatOpenAI(model=model_id, api_key=key, base_url=os.getenv('GMS_BASE_URL',DEFAULT_GMS_URL), max_retries=1, timeout=40)
        # Cache Prompt 1 by stable user input, not by stochastic LLM output.
        # Prompt 2 is still run for every question execution.
        prompt1_dir = root/'data/processed/04_5_cache/prompt1'
        prompt1_dir.mkdir(parents=True, exist_ok=True)
        prompt1_key = digest(json.dumps({
            'item_id':f'champion:{args.champion}',
            'question':' '.join(args.question.split()),
            'model':model_id,
            'prompt_schema_version':'04-5-prompt1-v1',
        }, ensure_ascii=False, sort_keys=True))
        prompt1_file = prompt1_dir/(prompt1_key+'.json')
        prompt1_cache_hit = False
        if prompt1_file.is_file():
            cached = json.loads(prompt1_file.read_text(encoding='utf-8'))
            if cached.get('status') == 'completed' and isinstance(cached.get('result'),dict):
                result1 = cached['result']
                prompt1_cache_hit = True
            else:
                result1 = prompt1(model, args.champion, champion_name, args.question)
        else:
            result1 = prompt1(model, args.champion, champion_name, args.question)
        if not prompt1_cache_hit:
            write_json(prompt1_file, {'status':'completed','result':result1})
    else:
        prompt1_cache_hit = False
        # Offline synthetic query is solely for search plumbing and never a claimed LLM result.
        result1 = {'item_id':f'champion:{args.champion}','champion_id':args.champion,'intent':'knowledge',
            'queries':[{'query':f'{champion_name} {args.champion} 공식 상세 스킬','type':'champion_detail','required':True},
                {'query':args.question,'type':'fearless_rule' if '피어리스' in args.question else 'item','required':False}]}
    cache_dir = root/'data/processed/04_5_cache'
    cache_dir.mkdir(parents=True,exist_ok=True)
    cache_key = digest(json.dumps({'queries':result1['queries'],'scope':'local_04_4_212','max_candidates':args.max_candidates,'manifest_hash':digest((root/'data/processed/04_4_official_manifest.jsonl').read_text(encoding='utf-8'))},ensure_ascii=False,sort_keys=True))
    cache_file = cache_dir/(cache_key+'.json')
    cache_hit = cache_file.is_file()
    if cache_hit:
        candidates = json.loads(cache_file.read_text(encoding='utf-8'))['candidate_ids']
    else:
        candidates = local_search(manifest,result1['queries'],champion_name,args.champion,required,args.max_candidates)
        write_json(cache_file,{'state':'completed_found' if candidates else 'completed_empty','candidate_ids':candidates,'source':'local_04_4_manifest'})
    if required not in candidates:
        raise ValueError('Required champion detail omitted from candidate list')
    result2 = prompt2(model,f'champion:{args.champion}',args.question,result1['queries'],candidates,manifest_by_id,docs_by_id,required) if model else None
    status = 'local_checks_only_prompt_not_run' if args.dry_run else 'llm_selection_validated_pending_index'
    report = {'stage':'04-5','status':status,'created_at_utc':datetime.now(timezone.utc).isoformat(),
        'champion_id':args.champion,'question':args.question,'candidate_count':len(candidates),'candidate_ids':candidates,
        'required_document_id':required,'required_present':required in candidates,'query_cache_hit':cache_hit,
        'prompt1_cache_hit':prompt1_cache_hit,
        'prompt1':result1 if not args.dry_run else None,'prompt2':result2,
        'checks':{'manifest_212_valid':True,'required_champion_detail_present':True,
            'prompt1_executed':not args.dry_run,'prompt2_executed':not args.dry_run,
            'selected_ids_subset_of_candidates': bool(result2) if not args.dry_run else None},
        'pending':['04-6 청킹/색인 미실행','패치 챔피언별 섹션 연결 미검증','피어리스 규정 시점별 원문 재검증 필요',
                   '로컬 후보 문서 212건은 전체 LCK/패치 범위의 완전 목록이 아님']}
    if result2:
        write_json(output_file, {'item_id':f'champion:{args.champion}','question':args.question,
            'prompt1':result1,'prompt2':result2,'candidate_ids':candidates,
            'selected_documents':[{'document_id':rid,'content_hash':docs_by_id[rid]['content_hash'],
                'document_type':docs_by_id[rid]['document_type'],'source_url':docs_by_id[rid]['source_url']} for rid in result2['selected_document_ids']]})
    write_json(report_file,report)
    print(f'[04-5] status: {status}')
    print(f'[04-5] candidate count: {len(candidates)}, required: {required}')
    print(f'[04-5] prompt1 cache hit: {prompt1_cache_hit}')
    print(f'[04-5] local candidate cache hit: {cache_hit}')
    if result2:
        print(f'[04-5] selected: {len(result2["selected_document_ids"])}, rejected: {len(result2["rejected_document_ids"])}')
        print('[04-5] selection: data/processed/04_5_selection_result.json')
    print('[04-5] report: reports/04_5_selection_report.json')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        print(f'[04-5] FAILED: {type(exc).__name__}: {str(exc)[:280]}',file=sys.stderr)
        sys.exit(1)
