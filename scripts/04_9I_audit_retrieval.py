#!/usr/bin/env python3
"""04-9I | Read-only LCK Insight RAG2 search / temporal-scope audit.

Run from LCK_Insight project root:
  python scripts/04_9I_audit_retrieval.py --inventory-only
  python scripts/04_9I_audit_retrieval.py

No Chroma collection is created/updated/deleted. No 03 data changes.
Uses GMS embeddings only for four test queries (unless --inventory-only).
"""
import argparse
import csv
import hashlib
import json
import math
import os
import sys
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

COLLECTION = 'lck_official_docs'
MODEL = 'text-embedding-3-small'
DIM = 1536
BASE = 'https://gms.ssafy.io/gmsapi/api.openai.com/v1/'


def ensure(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def date_or_none(value):
    if not isinstance(value, str) or not value or value.lower() in ('unknown', 'none', 'null'):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(collection):
    """Retrieve records + vectors in batches without Chroma mutations."""
    rows = []
    limit = 200
    offset = 0
    while True:
        batch = collection.get(limit=limit, offset=offset,
                               include=['metadatas', 'documents', 'embeddings'])
        ids = batch['ids']
        if not ids:
            break
        for i, rid in enumerate(ids):
            vec = batch['embeddings'][i]
            meta = batch['metadatas'][i] or {}
            rows.append({'id': rid, 'meta': meta, 'text': batch['documents'][i] or '',
                         'vec': [float(x) for x in vec] if vec is not None else None})
        offset += len(ids)
        if len(ids) < limit:
            break
    ensure(len({r['id'] for r in rows}) == len(rows), 'duplicate collection IDs')
    return rows


def similarity(query_vector, vector):
    if not vector or len(query_vector) != len(vector):
        return None
    dot = sum(a*b for a,b in zip(query_vector,vector))
    nq = math.sqrt(sum(a*a for a in query_vector))
    nv = math.sqrt(sum(b*b for b in vector))
    return dot / (nq*nv) if nq > 0 and nv > 0 else None


def ranked(rows, query_vector, predicate=None, k=5):
    scored=[]
    for r in rows:
        if predicate is not None and not predicate(r):
            continue
        s=similarity(query_vector,r['vec'])
        if s is not None:
            scored.append((s,r))
    scored.sort(key=lambda z:(-z[0], z[1]['id']))
    return [{'id':r['id'], 'score':round(score,6),
             'document_id':str(r['meta'].get('document_id','')),
             'document_type':str(r['meta'].get('document_type','')),
             'year':r['meta'].get('year'), 'competition':str(r['meta'].get('competition','')),
             'patch_version':str(r['meta'].get('patch_version','')),
             'champion_id':str(r['meta'].get('champion_id','')),
             'effective_date':str(r['meta'].get('effective_date','')),
             'applicability':str(r['meta'].get('applicability','')),
             'evidence_status':str(r['meta'].get('evidence_status','')),
             'source_file':str(r['meta'].get('source_file','')),
             'source_page':str(r['meta'].get('source_page','')),
             'source_url':str(r['meta'].get('source_url','')),
            } for score,r in scored[:k]]


def is_rule(r):
    return r['meta'].get('document_type') == 'rulebook_evidence'


def testcases(rows, embedder):
    cases=[]
    tasks=[
        ('2025_regular_current', '2025 LCK 정규시즌 피어리스 드래프트 적용 여부', None),
        ('2026_early', '2026 LCK 3월 피어리스 드래프트 규정', '2026-03-15'),
        ('2026_aug', '2026 LCK 8월 피어리스 드래프트 이전 세트 챔피언 재사용 금지', '2026-08-15'),
        ('patch_26_14_azir', '26.14 아지르 W 스킬 버그 수정', None),
    ]
    qvectors=embedder.embed_documents([x[1] for x in tasks])
    ensure(len(qvectors)==len(tasks) and all(len(v)==DIM for v in qvectors), 'GMS embedding dimension mismatch')
    for (case_id,question,as_of),qv in zip(tasks,qvectors):
        baseline=ranked(rows,qv,k=5)
        item={'case_id':case_id,'query':question,'as_of':as_of,'baseline_top5':baseline,
              'status':'requires_manual_review','notes':[]}
        if case_id=='2025_regular_current':
            # Neither the initial Cup clauses nor initial regular-season clauses are current applicability evidence.
            safe=[r for r in rows if is_rule(r) and r['meta'].get('year')==2025
                  and r['meta'].get('competition')=='LCK_regular'
                  and r['meta'].get('applicability')=='fearless_confirmed_current'
                  and not r['meta'].get('historical', False)]
            item['safe_candidate_count']=len(safe)
            item['filtered_top5']=ranked(safe,qv,k=5)
            item['status']='safely_abstained' if not safe else 'requires_manual_review'
            item['notes'].append('The 2025-03-28 official notice is not in local Chroma: do not infer current regular-season rules from old tournament_draft_historical text or Cup rules.')
        elif case_id in ('2026_early','2026_aug'):
            target=date.fromisoformat(as_of)
            rule2026=[r for r in rows if is_rule(r) and r['meta'].get('year')==2026]
            # A general rulebook describes a clause, not a tournament-wide applied format.
            valid=[r for r in rule2026 if date_or_none(r['meta'].get('effective_date'))
                   and date_or_none(r['meta'].get('effective_date'))<=target]
            item['all_2026_rule_chunks']=len(rule2026)
            item['date_eligible_chunks']=len(valid)
            item['filtered_top5']=ranked(valid,qv,k=5)
            item['status']='safely_abstained' if not valid else 'date_filter_pass'
            item['notes'].append('Effective-date eligible means the legal clause existed as of that date, NOT that this exact LCK competition used Fearless.')
        else:
            def exact_patch(r):
                m=r['meta']
                return str(m.get('patch_version','')).strip()=='26.14' and str(m.get('champion_id','')).strip().lower()=='azir'
            matched=[r for r in rows if exact_patch(r)]
            item['exact_patch_and_champion_candidates']=len(matched)
            item['filtered_top5']=ranked(matched,qv,k=5)
            item['status']='exact_metadata_filter_pass' if matched else 'no_verified_exact_metadata_match'
            item['notes'].append('If no exact patch+champion metadata matches, do NOT claim that nearest semantically retrieved other patches are 26.14 evidence. Separate patch coverage issue.')
        cases.append(item)
    return cases


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--inventory-only',action='store_true',help='No GMS call; metadata and vector audit only')
    args=ap.parse_args()
    root=Path(__file__).resolve().parents[1]
    report_path=root/'reports/04_9I_retrieval_audit_report.json'
    detail_path=root/'data/processed/04_9I_retrieval_audit_cases.json'
    source=root/'data/processed/fearless_rules_03_4.csv'
    ensure(source.is_file(),f'Missing {source}')
    src_before=sha256(source)
    import chromadb
    directory=root/'data/chroma'
    ensure(directory.is_dir(),f'Missing Chroma directory {directory}')
    client=chromadb.PersistentClient(path=str(directory))
    col=client.get_collection(COLLECTION)
    cm=col.metadata or {}
    ensure(cm.get('embedding_model')==MODEL and cm.get('embedding_dimension')==DIM,
           f'Collection embedding metadata mismatch: {cm}')
    before=col.count()
    ensure(before>=244,f'Expected at least 244 existing chunks, got {before}')
    rows=inventory(col)
    ensure(len(rows)==before,'Inventory count differs from collection count')
    missing_vectors=sum(r['vec'] is None for r in rows)
    wrong_dimensions=sum(bool(r['vec']) and len(r['vec'])!=DIM for r in rows)
    ensure(missing_vectors==0 and wrong_dimensions==0,'Missing/invalid existing vectors')
    kinds=Counter(str(r['meta'].get('document_type','missing')) for r in rows)
    rules=[r for r in rows if is_rule(r)]
    version_counts=Counter(str(r['meta'].get('rulebook_version','missing')) for r in rules)
    historical_draft=[r for r in rules if r['meta'].get('applicability')=='tournament_draft_historical']
    inconsistencies=[]
    for r in rules:
        m=r['meta']
        for k in ('document_id','source_sha256','source_file','source_page','revision_date','effective_date','competition','applicability','evidence_status'):
            if not str(m.get(k,'')).strip():
                inconsistencies.append({'id':r['id'],'missing_field':k})
    print(f'[04-9I] inventory count={before}; rule chunks={len(rules)}; historical regular={len(historical_draft)}')
    cases=[]
    if not args.inventory_only:
        from dotenv import load_dotenv
        load_dotenv(root/'.env')
        key=os.getenv('GMS_KEY','').strip()
        ensure(key,'GMS_KEY missing in .env')
        from langchain_openai import OpenAIEmbeddings
        emb=OpenAIEmbeddings(model=MODEL,dimensions=DIM,api_key=key,
                             base_url=os.getenv('GMS_BASE_URL',BASE))
        cases=testcases(rows,emb)
        for case in cases:
            print(f'[04-9I] {case["case_id"]}: {case["status"]}; filtered={len(case["filtered_top5"])}')
        detail_path.parent.mkdir(parents=True,exist_ok=True)
        detail_path.write_text(json.dumps(cases,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    after=col.count()
    ensure(before==after,'Chroma collection count changed unexpectedly')
    ensure(sha256(source)==src_before,'03-4 CSV changed unexpectedly')
    report={
        'stage':'04-9I', 'status':'inventory_only' if args.inventory_only else 'retrieval_safety_audited_pending_manual_review',
        'checked_at_utc':datetime.now(timezone.utc).isoformat(),
        'collection':COLLECTION,'embedding_model':MODEL,'embedding_dimension':DIM,
        'chroma_count_before':before,'chroma_count_after':after,'total_rulebook_chunks':len(rules),
        'historical_regular_chunks':len(historical_draft),
        'document_type_counts':dict(sorted(kinds.items())),
        'rulebook_version_counts':dict(sorted(version_counts.items())),
        'rulebook_metadata_issues':inconsistencies,
        'source_csv_sha256_before_after':[src_before,sha256(source)],
        'source_csv_unchanged':True,'chroma_writes':False,
        'test_summaries':[{'case_id':c['case_id'],'status':c['status'],
                           'safe_candidate_count':c.get('safe_candidate_count'),
                           'date_eligible_chunks':c.get('date_eligible_chunks'),
                           'exact_patch_and_champion_candidates':c.get('exact_patch_and_champion_candidates'),
                           'baseline_top_document_ids':[x['document_id'] for x in c['baseline_top5']]}
                          for c in cases],
        'cautions':[
            'This is a READ-ONLY audit and does not change application retrieval behavior.',
            'No match-level applicability has been verified.',
            '2025 March 28 amended notice text not in local collection; old 2025 regular tournament draft is historical only.',
            '2026 mid/late general rules cannot establish early-2026 or competition-specific adoption.',
            'Exact patch metadata filter can return zero when coverage or metadata is absent.',
            'Cosine similarities calculated locally; scores are not Chroma collection distances.'
        ]}
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[04-9I] no Chroma writes; before={before} after={after}; 03-4 CSV unchanged')
    print(f'[04-9I] report: {report_path.relative_to(root)}')
    if not args.inventory_only:
        print(f'[04-9I] cases: {detail_path.relative_to(root)}')

if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print(f'[04-9I] FAILED: {type(exc).__name__}: {exc}',file=sys.stderr)
        sys.exit(1)
