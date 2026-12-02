#!/usr/bin/env python3
"""04-9C: index ONLY the 31 locally approved 2025-2026 patch sections.
Run: python scripts/04_9C_index_priority_patches.py --dry-run
     python scripts/04_9C_index_priority_patches.py
     python scripts/04_9C_index_priority_patches.py --query '26.10 아리 변경' --champion Ahri
Requires existing 04-9B files, 04-4 manifest/documents, Chroma collection, GMS .env.
No patch source or unrelated Chroma records will be modified or deleted.
"""
import argparse, csv, hashlib, json, os, sys
from pathlib import Path
from datetime import datetime, timezone
MODEL='text-embedding-3-small'; DIM=1536; COLLECTION='lck_official_docs'
BASE='https://gms.ssafy.io/gmsapi/api.openai.com/v1/'
def need(ok,msg):
    if not ok: raise ValueError(msg)
def sha(s): return hashlib.sha256(s.encode('utf-8')).hexdigest()
def readj(p):
    need(p.is_file(),f'Missing: {p}')
    return json.loads(p.read_text(encoding='utf-8-sig'))
def readjl(p):
    need(p.is_file(),f'Missing: {p}')
    return {x['document_id']:x for x in (json.loads(t) for t in p.read_text(encoding='utf-8-sig').splitlines() if t.strip())}
def prepare(root,size,overlap):
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    p=root/'data/processed'
    csvpath=p/'04_9B_priority_patch_reviewed.csv'
    need(csvpath.is_file(),f'Missing: {csvpath}')
    with csvpath.open(encoding='utf-8-sig',newline='') as f: rows=list(csv.DictReader(f))
    validation=readj(root/'reports/04_9B_review_validation_report.json')
    need(len(rows)==40 and validation.get('status')=='local_review_validated_not_indexed' and validation.get('approved_local')==31 and validation.get('held')==9 and not validation.get('failures'),'04-9B validation mismatch')
    need(len({r['candidate_id'] for r in rows})==40,'Duplicated candidate ID')
    approved=[r for r in rows if r['reviewer_decision']=='approved']
    held=[r for r in rows if r['reviewer_decision']!='approved']
    need(len(approved)==31 and len(held)==9 and all(r['reviewer_decision']=='needs_review' for r in held),'Review decision mismatch')
    need(all(r['verified_game_mode']=='summoners_rift' for r in approved),'Non-Summoners Rift approval found')
    need(all(r['verified_game_mode']!='summoners_rift' for r in held),'Held scope unexpectedly marked Summoners Rift')
    docs=readjl(p/'04_4_official_documents.jsonl');manifest=readjl(p/'04_4_official_manifest.jsonl')
    need(len(docs)==len(manifest)==212 and docs.keys()==manifest.keys(),'04-4 manifest mismatch')
    splitter=RecursiveCharacterTextSplitter(chunk_size=size,chunk_overlap=overlap,separators=['\n\n','\n','. ',' ', ''])
    chunks=[]
    for r in approved:
        cid=r['candidate_id'];did=r['document_id']; champ=r['champion_id'];doc=docs.get(did);man=manifest.get(did)
        need(doc and man and doc['document_type']==man['document_type']=='patch_note',f'Unknown patch {cid}')
        need(str(r['patch_version'])==str(doc['patch_version'])==str(man['patch_version']),f'Version mismatch {cid}')
        need(str(r['patch_version']).split('.')[0] in ('25','26'),f'Outside priority period {cid}')
        need(r['document_content_hash']==doc['content_hash']==man['content_hash']==sha(doc['content']),f'Original source hash mismatch {cid}')
        need(r['source_url']==doc['source_url']==man['source_url'],f'Source URL mismatch {cid}')
        need(r.get('source_url_verified')=='NO' and r.get('lck_match_patch_verified')=='NO',f'Unexpected external verification status {cid}')
        need(r['reviewer_note'].strip(),f'Missing reviewer note {cid}')
        lines=doc['content'].splitlines();start=int(r['heading_line']);end=int(r['reviewer_confirmed_end_line'])
        need(1<=start<=end<=len(lines),f'Invalid boundary {cid}')
        need(lines[start-1].strip()==r['champion_name_ko'].strip(),f'Champion heading mismatch {cid}')
        block=lines[start-1:end]
        need(any(('⇒' in x or '→' in x or '이제' in x or '아닌' in x or '변경' in x or '수정' in x) for x in block[1:]),f'Missing explicit or descriptive change statement {cid}')
        text='\n'.join(block).strip()
        need(text,f'Empty section {cid}')
        for n,part in enumerate(splitter.split_text(text)):
            identity=json.dumps({'candidate_id':cid,'start':start,'end':end,'index':n,'size':size,'overlap':overlap},sort_keys=True)
            rid='rag2patch:'+sha(identity)[:40]
            meta={'chunk_id':rid,'document_id':did,'document_type':'patch_section','section_id':cid,'scope':'item',
                'item_id':f'champion:{champ}','champion_id':champ,'game_mode':'summoners_rift','patch_version':str(r['patch_version']),
                'source_url':r['source_url'],'source':doc.get('source','Riot Games'),'source_kind':doc.get('source_kind','official_patch_note'),
                'title':f'패치 {r["patch_version"]}: {r["champion_name_ko"]}','original_start_line':start,'original_end_line':end,
                'chunk_index':n,'content_hash':sha(part),'document_content_hash':r['document_content_hash'],
                'embedding_model':MODEL,'embedding_dimension':DIM,'chunk_size':size,'chunk_overlap':overlap,
                'index_version':f'patch_priority_049c_v1_{size}_{overlap}',
                'source_verified_live':False,'lck_patch_applicability_verified':False}
            chunks.append({'id':rid,'text':part,'metadata':meta})
    need(len({x['id'] for x in chunks})==len(chunks),'Duplicate chunk IDs')
    return chunks,len(approved),len(held)
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--dry-run',action='store_true');ap.add_argument('--query');ap.add_argument('--champion');ap.add_argument('--top-k',type=int,default=5)
    args=ap.parse_args();root=Path(__file__).resolve().parents[1]
    from dotenv import load_dotenv
    load_dotenv(root/'.env')
    size=int(os.getenv('CHUNK_SIZE','1000')); overlap=int(os.getenv('CHUNK_OVERLAP','200'))
    need(size>0 and 0<=overlap<size,'Invalid chunk settings')
    chunks,n,held=prepare(root,size,overlap)
    print(f'[04-9C] validated approved: {n}, held: {held}, prepared chunks: {len(chunks)}')
    if args.dry_run:
        print('[04-9C] DRY RUN: no API calls, no DB writes')
        return
    import chromadb
    client=chromadb.PersistentClient(path=str(root/'data/chroma'));col=client.get_collection(COLLECTION)
    cm=col.metadata or {}
    need(cm.get('embedding_model')==MODEL and cm.get('embedding_dimension')==DIM,'Collection embedding settings mismatch')
    before=col.count();need(before>=205,f'Expected previous 205 Chroma records, got {before}')
    existing={};ids=[x['id'] for x in chunks]
    for off in range(0,len(ids),100):
        res=col.get(ids=ids[off:off+100],include=['documents','metadatas'])
        existing.update({rid:(d,m) for rid,d,m in zip(res['ids'],res['documents'],res['metadatas'])})
    for x in chunks:
        if x['id'] in existing:
            d,m=existing[x['id']];need(d==x['text'] and m==x['metadata'],f'Existing ID content differs, refusing overwrite: {x["id"]}')
    added=[x for x in chunks if x['id'] not in existing]
    embedding=None
    if added or args.query:
        key=os.getenv('GMS_KEY','').strip();need(key,'GMS_KEY missing')
        from langchain_openai import OpenAIEmbeddings
        embedding=OpenAIEmbeddings(model=MODEL,dimensions=DIM,api_key=key,base_url=os.getenv('GMS_BASE_URL',BASE))
    for offset in range(0,len(added),32):
        batch=added[offset:offset+32];vectors=embedding.embed_documents([x['text'] for x in batch])
        need(len(vectors)==len(batch) and all(len(v)==DIM for v in vectors),'Invalid embedding dimension')
        col.upsert(ids=[x['id'] for x in batch],documents=[x['text'] for x in batch],metadatas=[x['metadata'] for x in batch],embeddings=vectors)
        print(f'[04-9C] indexed {min(offset+32,len(added))}/{len(added)}')
    after=col.count();need(after==before+len(added),'Unexpected DB count / possible external change')
    qres=[]
    if args.query:
        need(args.top_k>0,'top-k must be positive')
        where={'document_type':'patch_section'} if not args.champion else {'$and':[{'document_type':'patch_section'},{'champion_id':args.champion}]}
        available=col.get(where=where,include=[])
        if available['ids']:
            out=col.query(query_embeddings=[embedding.embed_query(args.query)],n_results=min(args.top_k,len(available['ids'])),where=where,include=['metadatas','distances'])
            for meta,d in zip(out['metadatas'][0],out['distances'][0]):
                row={k:meta[k] for k in ('document_id','champion_id','patch_version','section_id','source_url')};row['distance']=d
                qres.append(row);print(f'[04-9C] retrieval: {row["document_id"]} {row["champion_id"]}, distance={d:.4f}')
    reportfile=root/'reports/04_9C_patch_index_report.json';old=readj(reportfile) if reportfile.exists() else {}
    history=(old.get('run_history') or [])[-49:];run={'at_utc':datetime.now(timezone.utc).isoformat(),'before':before,'upserted':len(added),'skipped':len(chunks)-len(added),'after':after,'retrieval':qres};history.append(run)
    status='local_index_and_sample_retrieval_verified' if args.query and qres else 'local_index_verified_retrieval_pending' if not args.query else 'local_index_verified_no_filtered_results'
    report={'stage':'04-9C','status':status,'collection':COLLECTION,'embedding_model':MODEL,'embedding_dimension':DIM,
            'approved_sections':n,'held_sections':held,'prepared_chunks':len(chunks),
            'checks':{'original_hash_and_bounds_revalidated':True,'held_sections_not_indexed':True,'unrelated_records_preserved':True,'reexecution_duplicates_prevented':True},
            'latest_run':run,'run_history':history,
            'pending':['Official URL reachability not verified','Historical LCK match patch applicability unverified','Other 2025-2026 patch candidates and Fearless original rulebooks not fully reviewed']}
    reportfile.parent.mkdir(parents=True,exist_ok=True);reportfile.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[04-9C] status: {status}')
    print(f'[04-9C] before: {before}, upserted: {len(added)}, skipped: {len(chunks)-len(added)}, after: {after}')
    print('[04-9C] report:',reportfile.relative_to(root))
if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(f'[04-9C] FAILED: {type(exc).__name__}: {exc}',file=sys.stderr);sys.exit(1)
