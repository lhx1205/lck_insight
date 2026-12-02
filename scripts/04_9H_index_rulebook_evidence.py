#!/usr/bin/env python3
"""LCK Insight 04-9H: source-verified, version-aware incremental rulebook indexing.

python scripts/04_9H_index_rulebook_evidence.py --dry-run
python scripts/04_9H_index_rulebook_evidence.py
python scripts/04_9H_index_rulebook_evidence.py --query '피어리스 이전 세트 챔피언' --year 2026

No source rewriting, no removal/re-embedding of existing ChromaDB records.
The 2025-03-28 announcement has no preserved verbatim text, so is NOT indexed.
"""
import argparse, hashlib, json, os, re, sys
from datetime import datetime, timezone
from pathlib import Path

MODEL='text-embedding-3-small'; DIM=1536; COLLECTION='lck_official_docs'
BASE='https://gms.ssafy.io/gmsapi/api.openai.com/v1/'

def check(ok, msg):
    if not ok: raise ValueError(msg)

def digest(blob): return hashlib.sha256(blob).hexdigest()
def norm(txt): return re.sub(r'\s+', ' ', txt.replace('\u200b','').replace('\ufeff','')).strip()
def load_jsonl(path):
    check(path.is_file(),f'Missing {path}')
    return [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]
def read_json(path):
    check(path.is_file(),f'Missing {path}')
    return json.loads(path.read_text(encoding='utf-8-sig'))

def extract_pdf_clause(pdf):
    import pymupdf
    with pymupdf.open(pdf) as doc:
        pages=[norm(p.get_text()) for p in doc]
    hits=[i for i,p in enumerate(pages) if re.search(r'7\s*\.\s*7\s*\.\s*1\s*\.\s*2\s*피어리스',p)]
    check(len(hits)==1,f'Cannot isolate unique Fearless clause in {pdf.name}: {hits}')
    idx=hits[0]
    merged=' '.join(pages[idx:idx+3])
    m=re.search(r'7\s*\.\s*7\s*\.\s*1\s*\.\s*2\s*피어리스',merged)
    end=re.search(r'7\s*\.\s*7\s*\.\s*1\s*\.\s*3(?!\d)',merged[m.end():])
    check(end is not None,f'Missing next section heading in {pdf.name}')
    text=merged[m.start():m.end()+end.start()]
    for i in range(1,6):
        check(re.search(rf'7\s*\.\s*7\s*\.\s*1\s*\.\s*2\s*\.\s*{i}(?!\d)',text),f'Missing 7.7.1.2.{i} in {pdf.name}')
    return text

def prepare(root,chunk_size=1000,overlap=200):
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    p=root/'data/processed'; raw=root/'data/raw/riot_rulebooks'
    e25=load_jsonl(p/'04_9F_2025_rulebook_evidence.jsonl')
    e26=load_jsonl(p/'04_9E_rulebook_evidence.jsonl')
    timeline=read_json(p/'04_9G_rule_version_timeline.json')
    report=read_json(root/'reports/04_9G_rule_comparison_report.json')
    check(report.get('stage')=='04-9G' and len(e25)==3 and len(e26)==2 and len(timeline)==6,'04-9G input mismatch')
    check(all(report.get('checks',{}).values()),'04-9G checks not all passed')
    by25={x['id']:x for x in e25}; check(len(by25)==3,'Duplicate 2025 document')
    sources=[]
    # 2025 March: re-read full PDF and verify byte-for-byte origin.
    march=by25['2025_general_march']; mp=raw/march['filename']
    check(mp.is_file() and digest(mp.read_bytes())==march['sha256'], '2025 March PDF SHA mismatch')
    mtext=extract_pdf_clause(mp)
    sources.append(('2025_general_march_7.7.1.2',mtext,{
        'year':2025,'document_kind':'general_rulebook','rulebook_version':'2025-03','revision_date':'2025-03-03',
        'effective_date':'2025-04-02','competition':'LCK_general','applicability':'clause_only',
        'section':'7.7.1.2','source_file':mp.name,'source_page':'36',
        'source_sha256':march['sha256'],'evidence_status':'local_original_verified_scope_pending',
        'historical':True}))
    # 2025 initial tournament: paragraph(s) are verbatim, extracted from original DOCX.
    tour=by25['2025_tournament_initial']; tp=raw/tour['filename']
    check(tp.is_file() and digest(tp.read_bytes())==tour['sha256'],'2025 tournament DOCX SHA mismatch')
    from docx import Document
    paras=[para.text.strip() for para in Document(tp).paragraphs]
    specs=[('cup_group','3.1.1','LCK_Cup','fearless','그룹 배틀은 Fearless', 'Cup group battle'),
           ('cup_playin','3.2.1','LCK_Cup','fearless','Fearless Draft 모드', 'Cup play-in'),
           ('cup_playoff','3.3.1','LCK_Cup','fearless','Fearless', 'Cup playoffs'),
           ('regular_1_2','4.1.1.1','LCK_regular','tournament_draft_historical','토너먼트 드래프트','Initial regular 1-2'),
           ('regular_3_5','4.1.1.2','LCK_regular','tournament_draft_historical','토너먼트 드래프트','Initial regular 3-5')]
    for code,sec,competition,draft,needle,label in specs:
        # Select exact section context from nearby paragraph by expected key phrase.
        found=[]
        for idx,t in enumerate(paras):
            if needle.lower() in norm(t).lower() and (('Cup' in label and ('Fearless' in t or '피어리스' in t)) or ('regular' in label.lower() and '토너먼트 드래프트' in t)):
                found.append((idx+1,norm(t)))
        # Choose stable explicit phrases by section, not arbitrary first among duplicates.
        if code=='cup_group': found=[x for x in found if '그룹 배틀' in x[1] and '10개' in x[1]]
        elif code=='cup_playin': found=[x for x in found if x[1].startswith('그룹 배틀 성적을 바탕으로 플레이-인에 진출한 6개 팀')]
        elif code=='cup_playoff': found=[x for x in found if x[1].startswith('그룹 배틀과 플레이-인 성적을 바탕으로 플레이오프에 진출한 6개 팀')]
        elif code=='regular_1_2': found=[x for x in found if '1~2라운드' in x[1] and '3~5라운드' not in x[1]]
        elif code=='regular_3_5': found=[x for x in found if '3~5라운드' in x[1]]
        check(len(found)==1,f'Expected unique DOCX paragraph for {code}, found {len(found)}; requires review')
        number,text=found[0]
        sources.append((f'2025_tournament_initial_{code}',text,{
            'year':2025,'document_kind':'tournament_rulebook','rulebook_version':'2024-12_initial',
            'revision_date':'2024-12-16','effective_date':'unknown','competition':competition,
            'applicability':draft,'section':sec,'source_file':tp.name,'source_page':f'paragraph:{number}',
            'source_sha256':tour['sha256'],'evidence_status':'historical_initial_local_original_verified',
            'historical':True}))
    # 2026: exact saved 04-9E extraction text, independently verify PDF and text hashes.
    for d in e26:
        pdf=raw/d['pdf_file'];check(pdf.is_file(),f'Missing {pdf}')
        check(digest(pdf.read_bytes())==d['pdf_sha256'],f'2026 PDF mismatch {d["version"]}')
        text=extract_pdf_clause(pdf)
        check(digest(text.encode('utf-8'))==d['text_sha256'],f'2026 clause hash mismatch {d["version"]}')
        sources.append((d['document_id'],text,{
            'year':2026,'document_kind':'general_rulebook','rulebook_version':d['version'],
            'revision_date':d['revision_date'],'effective_date':d['effective_date'],
            'competition':'LCK_general','applicability':'clause_only','section':'7.7.1.2',
            'source_file':pdf.name,'source_page':str(d['page_start'])+'-'+str(d['page_end']),
            'source_sha256':d['pdf_sha256'],'evidence_status':'local_original_verified_competition_pending',
            'historical':True}))
    splitter=RecursiveCharacterTextSplitter(chunk_size=chunk_size,chunk_overlap=overlap)
    chunks=[]
    for src_id,plain,meta in sources:
        check(bool(plain),'Empty text')
        for i,part in enumerate(splitter.split_text(plain)):
            key=json.dumps({'source_id':src_id,'text_hash':digest(part.encode()),'part':i,'size':chunk_size,'overlap':overlap},sort_keys=True)
            chunk_id='rag2rule:'+digest(key.encode())[:40]
            metadata={**meta,'document_id':src_id,'document_type':'rulebook_evidence',
                      'scope':'global','item_id':'global:fearless','chunk_index':i,
                      'content_hash':digest(part.encode()),'embedding_model':MODEL,'embedding_dimension':DIM,
                      'chunk_size':chunk_size,'chunk_overlap':overlap,'index_version':'rulebook_049h_v1'}
            chunks.append({'id':chunk_id,'text':part,'meta':metadata})
    check(len({c['id'] for c in chunks})==len(chunks),'Duplicate planned chunk IDs')
    return chunks,sources

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--dry-run',action='store_true');ap.add_argument('--query');ap.add_argument('--year',type=int,choices=[2025,2026]);ap.add_argument('--top-k',type=int,default=5)
    a=ap.parse_args();root=Path(__file__).resolve().parents[1]
    from dotenv import load_dotenv
    load_dotenv(root/'.env')
    size=int(os.getenv('CHUNK_SIZE','1000'));overlap=int(os.getenv('CHUNK_OVERLAP','200'))
    check(size>0 and 0<=overlap<size,'Invalid chunk sizes')
    chunks,sources=prepare(root,size,overlap)
    print(f'[04-9H] original sections: {len(sources)}, prepared chunks: {len(chunks)}')
    print('[04-9H] announcement: excluded (original page text not locally preserved)')
    if a.dry_run:
        print('[04-9H] DRY RUN: no GMS calls; no Chroma writes');return
    import chromadb
    col=chromadb.PersistentClient(path=str(root/'data/chroma')).get_collection(COLLECTION)
    cm=col.metadata or {}
    check(cm.get('embedding_model')==MODEL and cm.get('embedding_dimension')==DIM,'Chroma collection embedding mismatch')
    before=col.count();check(before>=236,f'Existing collection count unexpectedly <236: {before}')
    existing={}
    for start in range(0,len(chunks),100):
        res=col.get(ids=[x['id'] for x in chunks[start:start+100]],include=['documents','metadatas'])
        existing.update({i:(doc,met) for i,doc,met in zip(res['ids'],res['documents'],res['metadatas'])})
    for c in chunks:
        if c['id'] in existing:
            check(existing[c['id']]==(c['text'],c['meta']),f'Existing ID differs: {c["id"]}')
    new=[x for x in chunks if x['id'] not in existing]
    emb=None
    if new or a.query:
        key=os.getenv('GMS_KEY','').strip();check(key,'GMS_KEY missing in environment')
        from langchain_openai import OpenAIEmbeddings
        emb=OpenAIEmbeddings(model=MODEL,dimensions=DIM,api_key=key,base_url=os.getenv('GMS_BASE_URL',BASE))
    for start in range(0,len(new),32):
        batch=new[start:start+32]
        vec=emb.embed_documents([x['text'] for x in batch]);check(all(len(v)==DIM for v in vec),'Embedding dimension mismatch')
        col.upsert(ids=[x['id'] for x in batch],documents=[x['text'] for x in batch],metadatas=[x['meta'] for x in batch],embeddings=vec)
    after=col.count();check(after==before+len(new),'Unexpected collection count after insert')
    retrieval=[]
    if a.query:
        filter_items=[{'document_type':'rulebook_evidence'}]
        if a.year: filter_items.append({'year':a.year})
        where=filter_items[0] if len(filter_items)==1 else {'$and':filter_items}
        count=len(col.get(where=where,include=[])['ids'])
        if count:
            result=col.query(query_embeddings=[emb.embed_query(a.query)],n_results=min(max(1,a.top_k),count),where=where,include=['metadatas','distances'])
            for m,dist in zip(result['metadatas'][0],result['distances'][0]):
                r={'document_id':m['document_id'],'year':m['year'],'competition':m['competition'],'effective_date':m['effective_date'],'applicability':m['applicability'],'distance':round(dist,6)}
                retrieval.append(r);print('[04-9H] result:',json.dumps(r,ensure_ascii=False))
    report={'stage':'04-9H','status':'indexed_search_tested' if retrieval else 'indexed_search_pending',
            'executed_at_utc':datetime.now(timezone.utc).isoformat(), 'collection':COLLECTION,
            'embedding_model':MODEL,'original_sections':len(sources),'prepared_chunks':len(chunks),
            'before':before,'upserted':len(new),'skipped':len(chunks)-len(new),'after':after,'retrieval':retrieval,
            'checks':{'original_source_hashes_checked':True,'original_2026_text_hashes_checked':True,'existing_records_not_deleted':True,'idempotent_fixed_ids':True},
            'excluded':['2025-03-28 announcement: verbatim original text not saved locally'],
            'pending':['2025 revised tournament PDF unavailable','2026 early editions unavailable','Individual match applicability not verified','Source URLs of historical local PDFs not independently verified']}
    out=root/'reports/04_9H_rulebook_index_report.json';out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[04-9H] before={before} upserted={len(new)} skipped={len(chunks)-len(new)} after={after}')
    print('[04-9H] report:',out.relative_to(root))

if __name__=='__main__':
    try:main()
    except Exception as e:
        print(f'[04-9H] FAILED: {type(e).__name__}: {e}',file=sys.stderr);sys.exit(1)
