#!/usr/bin/env python3
"""04-8E: fail-closed incremental indexing of 04-8D locally approved patch sections.
Run from LCK_Insight: python scripts/04_8E_index_approved_patches.py --dry-run
                       python scripts/04_8E_index_approved_patches.py
                       python scripts/04_8E_index_approved_patches.py --query '14.11 케이틀린 변경' --champion Caitlyn
No original files are written, no unrelated Chroma records are deleted.
"""
import argparse, hashlib, json, os, sys
from datetime import datetime, timezone
from pathlib import Path

MODEL='text-embedding-3-small'; DIM=1536; COLLECTION='lck_official_docs'
BASE='https://gms.ssafy.io/gmsapi/api.openai.com/v1/'

def need(flag,msg):
    if not flag: raise ValueError(msg)
def sha(s): return hashlib.sha256(s.encode('utf-8')).hexdigest()
def read_json(path):
    need(path.is_file(),f'Missing {path}'); return json.loads(path.read_text(encoding='utf-8-sig'))
def read_jsonl(path):
    need(path.is_file(),f'Missing {path}'); return [json.loads(x) for x in path.read_text(encoding='utf-8-sig').splitlines() if x.strip()]

def prepare(root,size,overlap):
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    proc=root/'data/processed'
    approvals=read_json(proc/'04_8D_approved_sections.json')
    report=read_json(root/'reports/04_8D_review_validation_report.json')
    need(isinstance(approvals,list) and len(approvals)==24,'Expected 24 approved sections; stop and inspect')
    need(report.get('approved')==24 and report.get('blocked')==0 and report.get('status')=='review_validation_only_no_index','04-8D validation is not successful')
    need(report.get('approved_sections')==approvals,'Approved file differs from validation report')
    manifest={x['document_id']:x for x in read_jsonl(proc/'04_4_official_manifest.jsonl')}
    docs={x['document_id']:x for x in read_jsonl(proc/'04_4_official_documents.jsonl')}
    need(len(manifest)==len(docs)==212 and set(manifest)==set(docs),'04-4 source inventory mismatch')
    split=RecursiveCharacterTextSplitter(chunk_size=size,chunk_overlap=overlap,separators=['\n\n','\n','. ',' ', ''])
    chunks=[]; ids=set()
    for a in approvals:
        cid=a['candidate_id']; docid=a['document_id']; champ=a['champion_id']
        need(cid not in ids,f'Duplicate approval {cid}'); ids.add(cid)
        need(a['game_mode']=='summoners_rift',f'Unsupported mode {cid}')
        need(docid in docs and docid in manifest,f'Missing patch {docid}')
        doc=docs[docid]; man=manifest[docid]
        need(doc['document_type']=='patch_note' and man['document_type']=='patch_note',f'Not a patch {docid}')
        need(doc['content_hash']==man['content_hash']==a['content_hash']==sha(doc['content']),f'Hash mismatch {cid}')
        need(doc['source_url']==man['source_url']==a['source_url'],f'URL mismatch {cid}')
        need(str(doc.get('patch_version'))==str(a['patch_version']),f'Patch version mismatch {cid}')
        lines=doc['content'].splitlines(); s=int(a['start_line']); e=int(a['end_line'])
        need(1<=s<=e<=len(lines),f'Invalid line bounds {cid}')
        block=lines[s-1:e]
        need(any('⇒' in x or '→' in x for x in block),f'No explicit change {cid}')
        need(a.get('reviewer_note','').strip(),f'Missing manual review note {cid}')
        text='\n'.join(block).strip(); need(text,f'Empty block {cid}')
        for idx,part in enumerate(split.split_text(text)):
            identity=json.dumps({'candidate_id':cid,'document_id':docid,'start':s,'end':e,'chunk':idx,'size':size,'overlap':overlap},sort_keys=True)
            rid='rag2patch:'+sha(identity)[:40]
            metadata={'chunk_id':rid,'document_id':docid,'document_type':'patch_section','section_id':cid,
                'scope':'item','item_id':f'champion:{champ}','champion_id':champ,'game_mode':'summoners_rift',
                'patch_version':str(a['patch_version']),'source_url':a['source_url'],'source':doc.get('source','Riot Games'),
                'source_kind':doc.get('source_kind','official_patch_note'),'title':f'패치 {a["patch_version"]}: {champ}',
                'original_start_line':s,'original_end_line':e,'chunk_index':idx,'content_hash':sha(part),
                'document_content_hash':a['content_hash'],'embedding_model':MODEL,'embedding_dimension':DIM,
                'chunk_size':size,'chunk_overlap':overlap,'index_version':f'patch_reviewed_v1_{size}_{overlap}',
                'source_verified_live':False,'lck_patch_applicability_verified':False}
            chunks.append({'id':rid,'text':part,'metadata':metadata})
    need(len({x['id'] for x in chunks})==len(chunks),'Duplicate chunk IDs')
    return chunks, len(approvals)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path)
    p.add_argument('--dry-run',action='store_true')
    p.add_argument('--query',type=str)
    p.add_argument('--champion',type=str,help='Filter retrieval to a Riot champion ID')
    p.add_argument('--top-k',type=int,default=5)
    args=p.parse_args()
    root=(args.root or Path(__file__).resolve().parents[1]).resolve()
    from dotenv import load_dotenv
    load_dotenv(root/'.env')
    size=int(os.getenv('CHUNK_SIZE','1000')); overlap=int(os.getenv('CHUNK_OVERLAP','200'))
    need(size>0 and 0<=overlap<size,'Invalid chunk settings')
    chunks,n=prepare(root,size,overlap)
    print(f'[04-8E] validated approved sections: {n}; prepared chunks: {len(chunks)}')
    if args.dry_run:
        print('[04-8E] DRY RUN: no GMS API calls and no database writes')
        return
    import chromadb
    client=chromadb.PersistentClient(path=str(root/'data/chroma'))
    col=client.get_collection(COLLECTION)
    cm=col.metadata or {}
    need(cm.get('embedding_model')==MODEL and cm.get('embedding_dimension')==DIM,'Embedding model/dimension mismatch')
    before_count=col.count()
    ids=[x['id'] for x in chunks]
    known={}
    for off in range(0,len(ids),100):
        g=col.get(ids=ids[off:off+100],include=['documents','metadatas'])
        known.update({i:(d,m) for i,d,m in zip(g['ids'],g['documents'],g['metadatas'])})
    # Refuse to overwrite changed IDs; manual review of modified approvals is required.
    for x in chunks:
        if x['id'] in known:
            d,m=known[x['id']]
            need(d==x['text'] and m==x['metadata'],f'Existing chunk differs; stop instead of overwriting {x["id"]}')
    added=[x for x in chunks if x['id'] not in known]
    embed=None
    if added or args.query:
        key=os.getenv('GMS_KEY','').strip();need(key,'GMS_KEY is missing from .env')
        from langchain_openai import OpenAIEmbeddings
        embed=OpenAIEmbeddings(model=MODEL,dimensions=DIM,api_key=key,base_url=os.getenv('GMS_BASE_URL',BASE))
    for i in range(0,len(added),32):
        batch=added[i:i+32]
        vec=embed.embed_documents([x['text'] for x in batch]); need(len(vec)==len(batch) and all(len(v)==DIM for v in vec),'Invalid embedding dimensions')
        col.upsert(ids=[x['id'] for x in batch],documents=[x['text'] for x in batch],metadatas=[x['metadata'] for x in batch],embeddings=vec)
        print(f'[04-8E] indexed {min(i+32,len(added))}/{len(added)}')
    after_count=col.count()
    need(after_count==before_count+len(added),'Unexpected collection count: no deletion or unrelated write should occur')
    qr=[]
    if args.query:
        need(args.top_k>=1,'top-k must be positive')
        where={'document_type':'patch_section'} if not args.champion else {'$and':[{'document_type':'patch_section'},{'champion_id':args.champion}]}
        query_vector=embed.embed_query(args.query)
        # Avoid querying more than available filtered records
        matches=col.get(where=where,include=[])
        if matches['ids']:
            found=col.query(query_embeddings=[query_vector],n_results=min(args.top_k,len(matches['ids'])),where=where,include=['metadatas','distances'])
            qr=[{'document_id':m['document_id'],'champion_id':m['champion_id'],'patch_version':m['patch_version'],
                'section_id':m['section_id'],'distance':d,'source_url':m['source_url']} for m,d in zip(found['metadatas'][0],found['distances'][0])]
            for x in qr:print(f'[04-8E] retrieval: {x["document_id"]} {x["champion_id"]} distance={x["distance"]:.4f}')
    reportpath=root/'reports/04_8E_patch_index_report.json';reportpath.parent.mkdir(parents=True,exist_ok=True)
    old=read_json(reportpath) if reportpath.exists() else {}
    history=(old.get('run_history') or [])[-49:]
    run={'at_utc':datetime.now(timezone.utc).isoformat(),'before':before_count,'upserted':len(added),'skipped':len(chunks)-len(added),'after':after_count,'retrieval':qr}
    history.append(run)
    status='local_index_and_sample_retrieval_verified' if args.query and qr else 'local_index_verified_retrieval_pending' if not args.query else 'local_index_verified_no_filtered_results'
    report={'stage':'04-8E','status':status,'collection':COLLECTION,'embedding_model':MODEL,'embedding_dimension':DIM,
        'approved_sections':n,'prepared_chunks':len(chunks),'checks':{'hash_and_bounds_revalidated':True,'unrelated_records_preserved':True,'duplicate_index_prevented':True},
        'latest_run':run,'run_history':history,'pending':['URLs not verified live','Historical LCK match patch applicability not verified','Only first 24 manually approved sections indexed; 37 patch sources not fully covered']}
    reportpath.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[04-8E] status: {status}')
    print(f'[04-8E] before: {before_count}, upserted: {len(added)}, skipped: {len(chunks)-len(added)}, after: {after_count}')
    print('[04-8E] report:',reportpath.relative_to(root))

if __name__=='__main__':
    try: main()
    except Exception as e:
        print(f'[04-8E] FAILED: {type(e).__name__}: {e}',file=sys.stderr); sys.exit(1)
