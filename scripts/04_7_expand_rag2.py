#!/usr/bin/env python3
"""LCK Insight 04-7. Expand RAG2 champion detail coverage safely.

From LCK_Insight root:
 python scripts/04_7_expand_rag2.py --dry-run
 python scripts/04_7_expand_rag2.py
 python scripts/04_7_expand_rag2.py  # verify idempotency
 python scripts/04_7_expand_rag2.py --query '오리아나 스킬' --champion Orianna

Bulk details are indexed as mandatory per-item reference documents, not as
proof that Prompt 1/2 have been exercised for every champion. Patch notes are
only candidates for human section verification; never silently indexed.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sys

MODEL='text-embedding-3-small'
DIM=1536
COLLECTION='lck_official_docs'
GMS_DEFAULT='https://gms.ssafy.io/gmsapi/api.openai.com/v1/'


def must(value, explanation):
    if not value: raise ValueError(explanation)


def h(s): return hashlib.sha256(s.encode('utf-8')).hexdigest()


def read_jsonl(path):
    must(path.is_file(), f'Missing: {path}')
    return [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]


def dump_json(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def load(root):
    manifest=read_jsonl(root/'data/processed/04_4_official_manifest.jsonl')
    docs=read_jsonl(root/'data/processed/04_4_official_documents.jsonl')
    must(len(manifest)==len(docs)==212, 'Expected 212 candidate documents')
    mm={d['document_id']:d for d in manifest}
    dd={d['document_id']:d for d in docs}
    must(len(mm)==len(dd)==212 and set(mm)==set(dd),'Duplicate or mismatched IDs')
    for docid,doc in dd.items():
        must(doc['content_hash']==mm[docid]['content_hash']==h(doc['content']),f'Invalid content hash: {docid}')
    details=sorted((d for d in docs if d['document_type']=='champion_detail'),key=lambda x:x['document_id'])
    must(len(details)==173,'Expected 173 champion documents')
    for d in details:
        must(d['scope']=='item' and d['item_id']==f"champion:{d['champion_id']}" and d['document_id']==f"champion_detail:{d['champion_id']}",f'Champion scope mismatch: {d["document_id"]}')
    selected_path=root/'data/processed/04_5_selection_result.json'
    must(selected_path.is_file(),'04-5 selection result missing')
    selected=json.loads(selected_path.read_text(encoding='utf-8-sig'))
    selected_ids=selected.get('prompt2',{}).get('selected_document_ids',[])
    must(isinstance(selected_ids,list) and selected_ids,'04-5 selected document IDs missing')
    must(set(selected_ids)<=set(dd),'Selection references missing documents')
    must(f"champion_detail:{selected['item_id'].split(':',1)[1]}" in selected_ids,'04-5 required champion not selected')
    global_selected=sorted(d for d in docs if d['document_id'] in selected_ids and d['document_type']=='fearless_summary')
    for d in global_selected:
        must(d['scope']=='global' and not d.get('item_id'),'Invalid global document')
    return dd,details,global_selected


def build_chunks(selected,chunk_size,overlap):
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    must(chunk_size>0 and 0<=overlap<chunk_size,'Invalid chunk settings')
    splitter=RecursiveCharacterTextSplitter(chunk_size=chunk_size,chunk_overlap=overlap,separators=['\n\n','\n','. ',' ',''])
    result=[]
    for doc in selected:
        for idx,content in enumerate(splitter.split_text(doc['content'])):
            identity=json.dumps({'scope':doc['scope'],'item_id':doc.get('item_id'),'document_id':doc['document_id'], 'section_id':'full','index_version':f'v1_{chunk_size}_{overlap}','chunk_index':idx},sort_keys=True,ensure_ascii=False)
            chunkid='rag2:'+h(identity)[:40] # exactly the 04-6 stable-ID contract
            meta={'chunk_id':chunkid,'document_id':doc['document_id'],'document_type':doc['document_type'],
                'scope':doc['scope'],'title':doc['title'],'source':doc['source'],
                'source_kind':doc['source_kind'],'source_url':doc['source_url'],
                'source_file':doc['source_file'],'chunk_index':idx,'section_id':'full',
                'index_version':f'v1_{chunk_size}_{overlap}','content_hash':h(content),
                'document_content_hash':doc['content_hash'],'embedding_model':MODEL,
                'embedding_dimension':DIM,'chunk_size':chunk_size,'chunk_overlap':overlap}
            for field in ('item_id','champion_id','year','event','patch_version','data_version','published_date'):
                value=doc.get(field)
                if value is not None and value!='': meta[field]=value
            result.append({'id':chunkid,'text':content,'metadata':meta})
    must(len(set(r['id'] for r in result))==len(result),'Duplicate chunk IDs')
    return result


def candidate_patch_sections(docs,details):
    """Exact whole-line champion-heading hits are candidates ONLY, not validated boundaries."""
    import json as _json
    # Load localized names only from controlled champion documents, never infer synonyms.
    names={d['champion_id']: d['title'].replace(' 챔피언 상세 설명','') for d in details}
    output=[]
    for doc in sorted((x for x in docs.values() if x['document_type']=='patch_note'),key=lambda d:d['document_id']):
        lines=doc['content'].splitlines()
        matches=[]
        for idx,line in enumerate(lines):
            stripped=line.strip()
            if not stripped or len(stripped)>35:continue
            for cid,name in names.items():
                if stripped==name:
                    matches.append({'champion_id':cid,'name_ko':name,'line_number':idx+1,
                                    'previous_line':(lines[idx-1].strip()[:120] if idx else ''),
                                    'next_line':(lines[idx+1].strip()[:180] if idx+1<len(lines) else '')})
        output.append({'document_id':doc['document_id'],'patch_version':doc.get('patch_version'),
            'title':doc['title'],'source_url':doc['source_url'],'heading_candidates':matches,
            'candidate_count':len(matches),'review_status':'unverified_do_not_index'})
    return output


def records(col):
    got=col.get(include=['documents','metadatas'])
    return {rid:(txt,md or {}) for rid,txt,md in zip(got['ids'],got['documents'],got['metadatas'])}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--root',type=Path)
    ap.add_argument('--dry-run',action='store_true')
    ap.add_argument('--query',help='Optional semantic lookup; uses GMS credit')
    ap.add_argument('--champion',help='Optional Riot champion ID to restrict query scope, e.g. Orianna')
    ap.add_argument('--top-k',type=int,default=5)
    ap.add_argument('--chunk-size',type=int)
    ap.add_argument('--overlap',type=int)
    args=ap.parse_args()
    root=(args.root or Path(__file__).resolve().parent.parent).resolve()
    from dotenv import load_dotenv
    load_dotenv(root/'.env')
    chunk_size=args.chunk_size if args.chunk_size is not None else int(os.getenv('CHUNK_SIZE','1000'))
    overlap=args.overlap if args.overlap is not None else int(os.getenv('CHUNK_OVERLAP','200'))
    must(not(args.dry_run and args.query),'--dry-run cannot use --query')
    must(args.top_k>0,'--top-k must be positive')
    docs,details,globals_=load(root)
    review=candidate_patch_sections(docs,details)
    review_path=root/'data/processed/04_7_patch_section_candidates.json'
    dump_json(review_path,{'stage':'04-7','status':'review_required_not_indexed',
                            'method':'Exact whole-line Korean champion name detection; NOT validated champion sections',
                            'patches':review})
    chunks=build_chunks(details+globals_,chunk_size,overlap)
    target={row['id']:row for row in chunks}
    print(f'[04-7] details: {len(details)}, selected global summaries: {len(globals_)}, prepared chunks: {len(chunks)}')
    print(f'[04-7] patch notes: {len(review)} (review-only, never indexed)')
    if args.dry_run:
        print('[04-7] DRY RUN: no DB writes or API calls')
        print(f'[04-7] review: {review_path.relative_to(root)}')
        return
    import chromadb
    location=root/'data/chroma'
    location.mkdir(parents=True,exist_ok=True)
    client=chromadb.PersistentClient(path=str(location))
    col=client.get_or_create_collection(COLLECTION,metadata={'embedding_model':MODEL,'embedding_dimension':DIM,'hnsw:space':'cosine'})
    must((col.metadata or {}).get('embedding_model')==MODEL and (col.metadata or {}).get('embedding_dimension')==DIM,'RAG2 collection embedding settings mismatch')
    before=records(col)
    # Never delete unrelated or manually indexed patch chunks. Only replace stale chunks for the documents handled here.
    included_docs={d['document_id'] for d in details+globals_}
    to_upsert=[r for r in chunks if r['id'] not in before or before[r['id']][0]!=r['text'] or any(before[r['id']][1].get(k)!=v for k,v in r['metadata'].items())]
    stale=[rid for rid,(_,md) in before.items() if md.get('document_id') in included_docs and rid not in target]
    emb=None
    if to_upsert or args.query:
        key=os.getenv('GMS_KEY','').strip()
        must(key,'GMS_KEY missing in LCK_Insight/.env')
        from langchain_openai import OpenAIEmbeddings
        emb=OpenAIEmbeddings(model=MODEL,dimensions=DIM,api_key=key,base_url=os.getenv('GMS_BASE_URL',GMS_DEFAULT))
    for i in range(0,len(to_upsert),32):
        batch=to_upsert[i:i+32]
        vectors=emb.embed_documents([x['text'] for x in batch])
        must(len(vectors)==len(batch) and all(len(v)==DIM for v in vectors),'Invalid embedding dimension')
        col.upsert(ids=[x['id'] for x in batch],documents=[x['text'] for x in batch],metadatas=[x['metadata'] for x in batch],embeddings=vectors)
        print(f'[04-7] indexed {min(i+32,len(to_upsert))}/{len(to_upsert)}')
    if stale: col.delete(ids=stale)
    after=records(col)
    must(all(rid in after and after[rid][0]==r['text'] and all(after[rid][1].get(k)==v for k,v in r['metadata'].items()) for rid,r in target.items()),'RAG2 persisted data mismatch')
    have_champions={md.get('champion_id') for _,md in after.values() if md.get('document_type')=='champion_detail'}
    must(have_champions=={d['champion_id'] for d in details},'Not all 173 champion details indexed')
    must(not any(md.get('document_type')=='patch_note' for _,md in after.values()),'Unexpected unverified patch chunks already in collection; manual audit required')
    results=[]
    if args.query:
        if args.champion:
            must(args.champion in have_champions,'Unknown champion ID')
        v=emb.embed_query(args.query)
        must(len(v)==DIM,'Query vector dimension mismatch')
        if args.champion:
            where={'$or':[{'item_id':f'champion:{args.champion}'},{'scope':'global'}]}
        else:where=None
        got=col.query(query_embeddings=[v],n_results=min(args.top_k,len(after)),where=where,include=['metadatas','distances'])
        results=[{'document_id':m['document_id'],'scope':m['scope'],'title':m['title'],'source_url':m['source_url'],'distance':dist} for m,dist in zip(got['metadatas'][0],got['distances'][0])]
        for res in results:print(f'[04-7] retrieval: {res["document_id"]} ({res["scope"]}), distance={res["distance"]:.4f}')
    prior_runs=[]
    report_file=root/'reports/04_7_rag2_expansion_report.json'
    if report_file.exists():
        try:prior_runs=json.loads(report_file.read_text(encoding='utf-8')).get('run_history',[])
        except (ValueError,OSError):pass
    run={'at_utc':datetime.now(timezone.utc).isoformat(),'before':len(before),'upserted':len(to_upsert),
         'skipped':len(chunks)-len(to_upsert),'stale_deleted':len(stale),'after':len(after),
         'query':args.query,'query_results':results}
    report={'stage':'04-7','status':'champion_coverage_verified_patch_review_pending',
      'collection':COLLECTION,'embedding_model':MODEL,'dimension':DIM,'chunk_size':chunk_size,'overlap':overlap,
      'counts':{'champion_details':len(details),'selected_global_summaries':len(globals_),
                'prepared_chunks':len(chunks),'collection_count':len(after), 'champions_covered':len(have_champions),
                'patch_notes_pending_review':len(review)},
      'checks':{'champion_173_covered':True,'unverified_patch_not_indexed':True,'incremental_ids_preserved':True,
                'selection_global_only':True,'all_chunks_persisted':True},
      'patch_review_file':str(review_path.relative_to(root)).replace('\\','/'),
      'pending':['Patch heading candidates are NOT confirmed sections; boundaries and modifications require inspection',
                 '04-5 Prompt1 and Prompt2 need to run for each actual user question, bulk index is only reference preload',
                 'Fearless summaries are not official rulebook full text; 2026 rule documents remain unverified',
                 'Official source URLs have not been fetched/verified over network',
                 'Multi-champion retrieval precision and chunk-size-change experiments still pending'],
      'run_history':(prior_runs+[run])[-20:]}
    dump_json(report_file,report)
    print(f'[04-7] status: {report["status"]}')
    print(f'[04-7] before: {len(before)}, upserted: {len(to_upsert)}, skipped: {len(chunks)-len(to_upsert)}, deleted: {len(stale)}, after: {len(after)}')
    print(f'[04-7] report: {report_file.relative_to(root)}')

if __name__=='__main__':
    try:main()
    except Exception as exc:
        if isinstance(exc,(ValueError,KeyError,TypeError,FileNotFoundError)):
            print(f'[04-7] FAILED: {exc}',file=sys.stderr)
        else:
            print(f'[04-7] FAILED: {type(exc).__name__} in DB/API operation. Inspect locally without revealing keys or raw tracebacks.',file=sys.stderr)
        sys.exit(1)
