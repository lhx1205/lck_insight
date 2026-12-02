#!/usr/bin/env python3
"""LCK Insight 04-10A: connect Prompt1 -> local candidates -> Prompt2 -> RAG1/RAG2 retrieval.

Run at repository root:
  python scripts/04_10A_connect_prompt_retrieval.py --dry-run
  python scripts/04_10A_connect_prompt_retrieval.py

Read-only Chroma; never upserts, deletes, creates collections, or changes source CSV.
Dry-run exercises local search/metadata but DOES NOT test GMS prompts or semantic retrieval.
Prompt3 and LangGraph are explicitly outside this A step.
"""
import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

BASE = 'https://gms.ssafy.io/gmsapi/api.openai.com/v1/'
MODEL_EMBED = 'text-embedding-3-small'
DIM = 1536


def check(flag, message):
    if not flag:
        raise RuntimeError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load04_5(root):
    path = root / 'scripts/04_5_select_official_documents.py'
    check(path.is_file(), f'Missing existing Prompt1/2 script: {path}')
    spec = importlib.util.spec_from_file_location('lck_prompt_04_5', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def safe_regular_2025(meta):
    """Initial (superseded) rulebook is never authoritative for current regular format."""
    if meta.get('document_type') == 'rulebook_evidence' and meta.get('competition') == 'LCK_regular':
        return meta.get('applicability') == 'fearless_confirmed_current' and not meta.get('historical', False)
    return True


def safe_as_of(meta, as_of):
    if not as_of or meta.get('document_type') != 'rulebook_evidence':
        return True
    effective = str(meta.get('effective_date', ''))[:10]
    # Unknown date: don't treat rulebook clause as date-verified evidence.
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', effective):
        return False
    return date.fromisoformat(effective) <= date.fromisoformat(as_of)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--champion', default='Azir', help='Riot champion ID (default Azir)')
    parser.add_argument('--question', default='아지르의 스킬과 2025 LCK Cup 피어리스 드래프트 규칙을 설명해 줘')
    parser.add_argument('--as-of', help='Optional match/reference date YYYY-MM-DD')
    parser.add_argument('--patch-version', help='Optional exact patch metadata filter, e.g. 26.14')
    parser.add_argument('--dry-run', action='store_true', help='No GMS requests; structural checks only')
    args = parser.parse_args()
    if args.as_of:
        date.fromisoformat(args.as_of)
    root = Path(__file__).resolve().parent.parent
    code = load04_5(root)
    p = root / 'data/processed'
    manifest = code.read_jsonl(p / '04_4_official_manifest.jsonl')
    docs = code.read_jsonl(p / '04_4_official_documents.jsonl')
    manifest_by, docs_by, required = code.validate_input(manifest, docs, args.champion)
    name = next((x.get('title', '').split(' 챔피언')[0] for x in manifest if x['document_id'] == required), args.champion)

    from chromadb import PersistentClient
    chroma_path = root / 'data/chroma'
    check(chroma_path.is_dir(), 'Missing data/chroma directory')
    client = PersistentClient(path=str(chroma_path))
    rag1 = client.get_collection('lck_champion_meta')
    rag2 = client.get_collection('lck_official_docs')
    check(rag1.count() == 173, f'RAG1 expected 173, found {rag1.count()}')
    check(rag2.count() >= 244, f'RAG2 expected >=244, found {rag2.count()}')
    check((rag1.metadata or {}).get('embedding_dimension') == DIM, 'RAG1 dimension mismatch')
    check((rag2.metadata or {}).get('embedding_dimension') == DIM, 'RAG2 dimension mismatch')
    check((rag1.metadata or {}).get('embedding_model') == MODEL_EMBED, 'RAG1 model mismatch')
    check((rag2.metadata or {}).get('embedding_model') == MODEL_EMBED, 'RAG2 model mismatch')
    count1, count2 = rag1.count(), rag2.count()

    item = rag1.get(ids=[f'champion:{args.champion}'], include=['documents', 'metadatas'])
    check(len(item['ids']) == 1, f'RAG1 selected champion missing: {args.champion}')
    check(item['metadatas'][0].get('champion_id') == args.champion, 'RAG1 champion metadata mismatch')
    item_data = {'item_id': item['ids'][0], 'text': item['documents'][0], 'metadata': item['metadatas'][0]}
    if args.dry_run:
        parsed = {'item_id':f'champion:{args.champion}', 'champion_id':args.champion, 'intent':'knowledge',
                  'queries':[{'query':f'{name} {args.champion} 공식 상세 스킬','type':'champion_detail','required':True},
                             {'query':args.question,'type':'fearless_rule' if re.search('피어리스|fearless', args.question, re.I) else 'item','required':False}]}
        # Dry-run selection is deterministic and explicitly NOT Prompt2 output.
        model = None
    else:
        from dotenv import load_dotenv
        from langchain_openai import ChatOpenAI, OpenAIEmbeddings
        load_dotenv(root / '.env')
        key = os.getenv('GMS_KEY', '').strip()
        model_id = os.getenv('GMS_CHAT_MODEL', '').strip()
        check(bool(key), 'GMS_KEY missing in .env')
        check(bool(model_id), 'GMS_CHAT_MODEL missing; set your tested Prompt1/2 GMS model')
        model = ChatOpenAI(model=model_id, api_key=key, base_url=os.getenv('GMS_BASE_URL', BASE), timeout=45, max_retries=1)
        parsed = code.prompt1(model, args.champion, name, args.question)
    candidates = code.local_search(manifest, parsed['queries'], name, args.champion, required, 12)
    check(required in candidates, 'Required champion detail is missing from candidates')
    chosen = (code.prompt2(model, f'champion:{args.champion}', args.question, parsed['queries'], candidates,
                           manifest_by, docs_by, required)['selected_document_ids'] if model else
              [required] + [x for x in candidates if x.startswith('fearless_')][:1])
    check(required in chosen and set(chosen).issubset(set(candidates)), 'Prompt2 selection violates candidate rules')

    # Retrieve by stable document_id, including all validated chunks of selected source documents.
    selected_results = []
    for docid in chosen:
        found = rag2.get(where={'document_id':docid}, include=['documents', 'metadatas'])
        for rid, txt, metadata in zip(found['ids'], found['documents'], found['metadatas']):
            metadata = metadata or {}
            if not safe_regular_2025(metadata) or not safe_as_of(metadata, args.as_of):
                continue
            selected_results.append({'chunk_id':rid,'document_id':docid,'text':txt,'metadata':metadata})
    check(any(x['document_id'] == required for x in selected_results), 'Selected champion official detail not indexed')

    # Optional exact patch evidence is retrieved via metadata, not loose vector similarity.
    patch_results = []
    if args.patch_version:
        matches = rag2.get(where={'$and':[{'document_type':'patch_section'},
                                          {'patch_version':args.patch_version},
                                          {'champion_id':args.champion}]}, include=['documents','metadatas'])
        for rid,txt,md in zip(matches['ids'],matches['documents'],matches['metadatas']):
            patch_results.append({'chunk_id':rid,'document_id':md.get('document_id',''),
                                  'text':txt,'metadata':md})

    # Validate direct document evidence, but do not present general rulebook clauses as tournament applicability.
    # Semantic search is intentionally separate from Prompt2's 212 raw document candidate pack.
    semantic = []
    if model:
        embedding = OpenAIEmbeddings(model=MODEL_EMBED, dimensions=DIM, api_key=key,
                                   base_url=os.getenv('GMS_BASE_URL', BASE))
        vec = embedding.embed_query(args.question)
        check(len(vec) == DIM, 'Embedding dimension mismatch')
        hits = rag2.query(query_embeddings=[vec], n_results=min(15, count2),
                          include=['documents','metadatas','distances'])
        for rid, txt, md, distance in zip(hits['ids'][0],hits['documents'][0],hits['metadatas'][0],hits['distances'][0]):
            md = md or {}
            if not safe_regular_2025(md) or not safe_as_of(md,args.as_of):
                continue
            # If question specifies exact patch, no different patch may enter as patch evidence.
            if args.patch_version and md.get('document_type') == 'patch_section' and (
                md.get('patch_version') != args.patch_version or md.get('champion_id') != args.champion):
                continue
            # Other champions' details are irrelevant for selected champion baseline test.
            if md.get('document_type') == 'champion_detail' and md.get('champion_id') != args.champion:
                continue
            semantic.append({'chunk_id':rid,'document_id':md.get('document_id',''),
                             'distance':round(float(distance),6),'text':txt,'metadata':md})
            if len(semantic) >= 5:
                break

    check(rag1.count() == count1 and rag2.count() == count2, 'Chroma counts changed during read-only operation')
    out = {'stage':'04-10A', 'status':'dry_run_only_no_prompt_calls' if args.dry_run else 'prompt1_prompt2_retrieval_connected_pending_prompt3',
           'created_at_utc':datetime.now(timezone.utc).isoformat(), 'question':args.question,
           'champion_id':args.champion, 'as_of':args.as_of,'patch_version':args.patch_version,
           'rag1_count_before_after':[count1,rag1.count()], 'rag2_count_before_after':[count2,rag2.count()],
           'rag1_item':item_data,'prompt1':parsed if model else None,
           'candidate_ids':candidates,'selected_document_ids':chosen,
           'selected_chunks':selected_results,'exact_patch_chunks':patch_results,'semantic_top5':semantic,
           'checks':{'rag1_173':True,'rag2_at_least_244':True,'selected_champion_in_rag1':True,
                     'selected_champion_detail_in_rag2':True,'selected_ids_subset_candidates':True,
                     'no_chroma_writes':True,'historical_regular_exclusion_enabled':True,
                     'future_rulebook_exclusion_enabled':True,'exact_patch_filter_enabled':True},
           'limitations':['Prompt3 and LangGraph are not implemented in 04-10A',
                          '2025-03-28 amended announcement original not locally indexed',
                          '2026 early regulations and match-level applicability not yet verified',
                          'Prompt2 only selects original 212-document pack; rulebook evidence is retrieved via RAG2 separately',
                          'Semantic top5 is retrieved for diagnostics; not all results are independently approved for citation']}
    dest = p/'04_10A_retrieval_result.json'
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    report = {k:v for k,v in out.items() if k not in ('rag1_item','selected_chunks','exact_patch_chunks','semantic_top5')}
    report['rag1_item_id'] = item_data['item_id']
    report['selected_chunk_count'] = len(selected_results)
    report['exact_patch_chunk_count'] = len(patch_results)
    report['semantic_document_ids'] = [x['document_id'] for x in semantic]
    rp = root/'reports/04_10A_connection_report.json'
    rp.parent.mkdir(parents=True,exist_ok=True)
    rp.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[04-10A] {out["status"]}')
    print(f'[04-10A] rag1={count1} rag2={count2}; candidates={len(candidates)} selected={len(chosen)} chunks={len(selected_results)}')
    print(f'[04-10A] semantic={len(semantic)} exact_patch={len(patch_results)}; no Chroma writes')
    print('[04-10A] report: reports/04_10A_connection_report.json')
    print('[04-10A] detail: data/processed/04_10A_retrieval_result.json')


if __name__ == '__main__':
    try:
        main()
    except Exception as err:
        print(f'[04-10A] FAILED: {type(err).__name__}: {err}',file=sys.stderr)
        sys.exit(1)
