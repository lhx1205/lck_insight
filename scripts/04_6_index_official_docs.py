#!/usr/bin/env python3
"""LCK Insight 04-6: incremental, provenance-aware RAG2 indexing.

Run in LCK_Insight root:
 python scripts/04_6_index_official_docs.py --dry-run
 python scripts/04_6_index_official_docs.py
 python scripts/04_6_index_official_docs.py
 python scripts/04_6_index_official_docs.py --query '2025 LCK Cup 피어리스 규칙'

Only selected, verified item documents and global fearless summaries are indexed.
Patch notes require verified champion-section mapping (not yet implemented).
"""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys

COLLECTION = 'lck_official_docs'
MODEL = 'text-embedding-3-small'
DIMENSION = 1536
INDEX_VERSION = 'rag2_v1_1000_200'
GMS_DEFAULT = 'https://gms.ssafy.io/gmsapi/api.openai.com/v1/'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def read_jsonl(path):
    require(path.is_file(), f'Missing file: {path}')
    return [json.loads(x) for x in path.read_text(encoding='utf-8-sig').splitlines() if x.strip()]


def load_inputs(root):
    manifest = read_jsonl(root/'data/processed/04_4_official_manifest.jsonl')
    docs = read_jsonl(root/'data/processed/04_4_official_documents.jsonl')
    result_path = root/'data/processed/04_5_selection_result.json'
    require(result_path.is_file(), '04-5 selection result not found')
    selection = json.loads(result_path.read_text(encoding='utf-8-sig'))
    m = {x['document_id']: x for x in manifest}
    d = {x['document_id']: x for x in docs}
    require(len(m)==len(d)==len(manifest)==len(docs)==212 and set(m)==set(d), '04-4 manifest/documents do not match 212 candidates')
    for docid, row in d.items():
        require(row['content_hash']==m[docid]['content_hash']==sha(row['content']),f'Invalid content hash: {docid}')
    selected = selection.get('prompt2',{}).get('selected_document_ids')
    candidate = selection.get('candidate_ids')
    require(isinstance(selected,list) and selected and len(selected)==len(set(selected)), 'Invalid 04-5 selected IDs')
    require(isinstance(candidate,list) and set(selected)<=set(candidate)<=set(d),'04-5 selected/candidate IDs mismatch')
    itemid = selection.get('item_id')
    require(isinstance(itemid,str) and itemid.startswith('champion:'),'Invalid 04-5 item_id')
    required = f'champion_detail:{itemid.split(":",1)[1]}'
    require(required in selected, f'Required selected champion missing: {required}')
    for docid in selected:
        doc = d[docid]
        typ = doc['document_type']
        require(typ in {'champion_detail','fearless_summary'},f'UNVERIFIED PATCH or unsupported document {docid}: patch section linking required before indexing')
        if typ=='champion_detail':
            require(doc.get('item_id') == itemid and doc.get('scope')=='item',f'Item scope mismatch: {docid}')
        else:
            require(doc.get('scope')=='global' and not doc.get('item_id'),f'Global scope mismatch: {docid}')
    return selection, d, selected


def build_chunks(docs, selected, chunk_size, overlap):
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    require(0 <= overlap < chunk_size, 'chunk overlap must be less than size')
    splitter = RecursiveCharacterTextSplitter(chunk_size=chunk_size, chunk_overlap=overlap, separators=['\n\n','\n','. ',' ', ''])
    out = []
    for docid in selected:
        doc = docs[docid]
        parts = splitter.split_text(doc['content'])
        require(parts,'Empty split for '+docid)
        for i, text in enumerate(parts):
            scope = doc['scope']
            # Collision-proof ID, includes scope and item association and splitter config.
            identity = json.dumps({'scope':scope,'item_id':doc.get('item_id'),'document_id':docid,
                'section_id':'full','index_version':f'v1_{chunk_size}_{overlap}','chunk_index':i},sort_keys=True,ensure_ascii=False)
            chunkid = 'rag2:'+sha(identity)[:40]
            meta = {'chunk_id':chunkid,'document_id':docid,'document_type':doc['document_type'],
                'scope':scope,'title':doc['title'],'source':doc['source'],
                'source_kind':doc['source_kind'],'source_url':doc['source_url'],
                'source_file':doc['source_file'],'chunk_index':i,'section_id':'full',
                'index_version':f'v1_{chunk_size}_{overlap}', 'content_hash':sha(text),
                'document_content_hash':doc['content_hash'],'embedding_model':MODEL,
                'embedding_dimension':DIMENSION,'chunk_size':chunk_size,'chunk_overlap':overlap}
            for key in ('item_id','champion_id','year','event','patch_version','data_version','published_date'):
                val = doc.get(key)
                if val is not None and val != '':
                    meta[key]=val
            out.append({'id':chunkid,'text':text,'metadata':meta})
    require(len(set(x['id'] for x in out))==len(out),'Duplicate chunk IDs')
    return out


def get_records(collection):
    got = collection.get(include=['documents','metadatas'])
    return {rid:(content,meta or {}) for rid,content,meta in zip(got['ids'],got['documents'],got['metadatas'])}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path)
    p.add_argument('--dry-run',action='store_true')
    p.add_argument('--query',help='Optional real semantic test, GMS API credit used')
    p.add_argument('--top-k',type=int,default=3)
    p.add_argument('--chunk-size',type=int,default=None)
    p.add_argument('--overlap',type=int,default=None)
    args=p.parse_args()
    root=(args.root or Path(__file__).resolve().parent.parent).resolve()
    from dotenv import load_dotenv
    load_dotenv(root/'.env')
    chunk_size=args.chunk_size or int(os.getenv('CHUNK_SIZE','1000'))
    overlap=args.overlap if args.overlap is not None else int(os.getenv('CHUNK_OVERLAP','200'))
    require(chunk_size>0 and 0<=overlap<chunk_size,'Invalid chunk settings')
    selection, docs, selected = load_inputs(root)
    chunks=build_chunks(docs,selected,chunk_size,overlap)
    run={'at_utc':datetime.now(timezone.utc).isoformat(),'selected_document_ids':selected,
         'prepared_chunks':len(chunks),'chunk_size':chunk_size,'chunk_overlap':overlap,
         'model':MODEL,'dimension':DIMENSION,'dry_run':args.dry_run}
    report_path=root/'reports/04_6_rag2_index_report.json'
    if args.dry_run:
        print(f'[04-6] DRY RUN: selected docs={len(selected)}, prepared chunks={len(chunks)}; no API / DB write')
        for d in selected:
            print(f'[04-6] source: {d}, scope={docs[d]["scope"]}')
        return

    import chromadb
    directory=root/'data/chroma'
    directory.mkdir(parents=True,exist_ok=True)
    client=chromadb.PersistentClient(path=str(directory))
    col=client.get_or_create_collection(COLLECTION,metadata={'embedding_model':MODEL,'embedding_dimension':DIMENSION,'hnsw:space':'cosine'})
    cm=col.metadata or {}
    require(cm.get('embedding_model')==MODEL and cm.get('embedding_dimension')==DIMENSION,'Existing collection embedding model/dimension mismatch')
    before=get_records(col)
    expected={x['id']:x for x in chunks}
    # Upsert only modified/new contents. Preserve other champions already indexed by prior 04-5 runs.
    to_upsert=[x for x in chunks if x['id'] not in before or before[x['id']][0]!=x['text'] or any(before[x['id']][1].get(k)!=v for k,v in x['metadata'].items())]
    stale=[]
    selected_set=set(selected)
    for rid,(text,meta) in before.items():
        if meta.get('document_id') in selected_set and rid not in expected:
            stale.append(rid)
    if to_upsert or args.query:
        key=os.getenv('GMS_KEY','').strip()
        require(key,'GMS_KEY missing: configure project .env')
        from langchain_openai import OpenAIEmbeddings
        embed=OpenAIEmbeddings(model=MODEL,dimensions=DIMENSION,api_key=key,base_url=os.getenv('GMS_BASE_URL',GMS_DEFAULT))
    if to_upsert:
        for start in range(0,len(to_upsert),32):
            batch=to_upsert[start:start+32]
            vectors=embed.embed_documents([x['text'] for x in batch])
            require(len(vectors)==len(batch) and all(len(vec)==DIMENSION for vec in vectors),'Invalid embedding result')
            col.upsert(ids=[x['id'] for x in batch],documents=[x['text'] for x in batch],metadatas=[x['metadata'] for x in batch],embeddings=vectors)
            print(f'[04-6] indexed {min(start+32,len(to_upsert))}/{len(to_upsert)}')
    if stale:
        col.delete(ids=stale)
    after=get_records(col)
    require(all(rid in after and after[rid][0]==x['text'] and all(after[rid][1].get(k)==v for k,v in x['metadata'].items()) for rid,x in expected.items()),'Persisted chunks mismatch')
    require(not any(after[rid][1].get('document_id') in selected_set and rid not in expected for rid in after),'Stale chunks remain')
    query_result=None
    if args.query:
        vector=embed.embed_query(args.query)
        found=col.query(query_embeddings=[vector],n_results=min(args.top_k,col.count()),include=['documents','metadatas','distances'])
        query_result=[{'document_id':meta['document_id'],'scope':meta['scope'],'title':meta['title'],
            'source_url':meta['source_url'],'distance':dist} for meta,dist in zip(found['metadatas'][0],found['distances'][0])]
        for x in query_result:
            print(f'[04-6] retrieval: {x["document_id"]} ({x["scope"]}), distance={x["distance"]:.4f}')
    run.update({'before':len(before),'upserted':len(to_upsert),'skipped':len(chunks)-len(to_upsert),
        'stale_deleted':len(stale),'after':len(after),'query_result':query_result})
    history=[]
    if report_path.is_file():
        try:
            existing=json.loads(report_path.read_text(encoding='utf-8'))
            history=existing.get('run_history',[]) if existing.get('stage')=='04-6' else []
        except (ValueError,OSError):
            pass
    history.append(run)
    report={'stage':'04-6','status':'local_index_verified_pending_retrieval' if not args.query else 'local_index_and_sample_retrieval_verified',
        'collection':COLLECTION,'model':MODEL,'embedding_dimension':DIMENSION,
        'source_selection':'data/processed/04_5_selection_result.json',
        'selected_document_ids':selected,'counts':{'selected_documents':len(selected),'prepared_chunks':len(chunks),
        'collection_count':len(after),'upserted':len(to_upsert),'skipped':len(chunks)-len(to_upsert),'stale_deleted':len(stale)},
        'checks':{'selected_subset_only':True,'required_champion_detail_present':True,'global_scope_preserved':True,
           'no_unverified_patch_indexed':True,'stable_chunk_ids':True,'persisted_chunks_match':True},
        'run_history':history,'pending':['All 173 champions are not automatically covered by the Azir selection test',
        'Patch notes need verified champion-section boundaries and item links',
        'Fearless official rule versions and source URL reachability not fully verified',
        'Change chunk settings deliberately; this script retires old chunks for selected source documents only',
        'Semantic retrieval is untested unless --query was run']}
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[04-6] status: {report["status"]}')
    print(f'[04-6] before: {len(before)}, upserted: {len(to_upsert)}, skipped: {len(chunks)-len(to_upsert)}, deleted: {len(stale)}, after: {len(after)}')
    print(f'[04-6] collection: {COLLECTION}, model: {MODEL}, dimension: {DIMENSION}')
    print(f'[04-6] report: {report_path.relative_to(root)}')


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        if isinstance(exc,(ValueError,FileNotFoundError,KeyError,TypeError,json.JSONDecodeError)):
            print(f'[04-6] FAILED: {exc}',file=sys.stderr)
        else:
            print(f'[04-6] FAILED: {type(exc).__name__} during DB/embedding. Check API settings locally; do not share credentials/tracebacks.',file=sys.stderr)
        sys.exit(1)
