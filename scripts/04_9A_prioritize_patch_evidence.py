#!/usr/bin/env python3
"""LCK Insight 04-9A: prioritize 2025/2026 patch section review, read-only inputs.
No automatic approvals, embedding, API requests, or ChromaDB writes.
"""
import argparse
import collections
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / 'data/processed/04_8C_patch_audit.csv'
APPROVED = ROOT / 'data/processed/04_8D_approved_sections.json'
OUTPUT = ROOT / 'data/processed/04_9A_priority_patch_review.csv'
COVERAGE = ROOT / 'data/processed/04_9A_patch_coverage.json'
REPORT = ROOT / 'reports/04_9A_priority_report.json'
HEADERS = ['candidate_id','document_id','patch_version','champion_id','champion_name_ko','heading_line','suggested_end_line_NOT_APPROVED','audit_queue','context_header','document_content_hash','source_url','reviewer_decision','reviewer_confirmed_end_line','verified_game_mode','source_url_verified','lck_match_patch_verified','reviewer_note']

def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def version_key(v):
    try:
        a,b,*_ = v.split('.')
        return (int(a),int(b))
    except (ValueError,TypeError):
        return (-1,-1)

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--batch-size',type=int,default=40)
    args=p.parse_args()
    if args.batch_size<1:
        p.error('--batch-size must be >=1')
    if not AUDIT.exists():
        p.error(f'Missing {AUDIT}; run 04-8C first')
    rows=read_csv(AUDIT)
    ids=[r['candidate_id'] for r in rows]
    if len(ids)!=len(set(ids)):
        p.error('Duplicate candidate IDs')
    approved=[]
    if APPROVED.exists():
        raw=json.loads(APPROVED.read_text(encoding='utf-8'))
        if not isinstance(raw,list):
            p.error('Approved sections must be JSON array')
        approved=raw
    approved_ids={r['candidate_id'] for r in approved}
    all_ids=set(ids)
    if approved_ids-all_ids:
        p.error('Previously approved section not found in audit')
    year_stats=collections.Counter()
    by_version=collections.Counter()
    pending=[]
    for row in rows:
        year=version_key(row['patch_version'])[0]
        year_stats[str(year)]+=1
        by_version[row['patch_version']]+=1
        if year in (25,26) and row['candidate_id'] not in approved_ids:
            pending.append(row)
    # Prioritize confidence bucket, then newer patch versions, and sample across patches.
    priority={'standard_manual_review':0,'boundary_review':1,'long_section_review':2,'special_mode_or_scope_review':3,'weak_change_evidence_review':4}
    pending.sort(key=lambda r:(priority.get(r['audit_queue'],5),-version_key(r['patch_version'])[0],-version_key(r['patch_version'])[1],r['champion_id'],int(r['heading_line'])))
    by_patch=collections.OrderedDict()
    for row in pending:
        by_patch.setdefault(row['patch_version'],[]).append(row)
    # Round robin prevents a single patch consuming the whole review batch.
    selected=[]
    while len(selected)<args.batch_size and any(by_patch.values()):
        for version,group in by_patch.items():
            if group and len(selected)<args.batch_size:
                selected.append(group.pop(0))
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    with OUTPUT.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=HEADERS)
        w.writeheader()
        for r in selected:
            w.writerow({'candidate_id':r['candidate_id'],'document_id':r['document_id'],'patch_version':r['patch_version'],'champion_id':r['champion_id'],'champion_name_ko':r['champion_name_ko'],'heading_line':r['heading_line'],'suggested_end_line_NOT_APPROVED':r['suggested_end_line_NOT_APPROVED'],'audit_queue':r['audit_queue'],'context_header':r['context_header'],'document_content_hash':r['document_content_hash'],'source_url':r['source_url'],'reviewer_decision':'needs_review','reviewer_confirmed_end_line':'','verified_game_mode':'','source_url_verified':'NO','lck_match_patch_verified':'NO','reviewer_note':''})
    coverage={'stage':'04-9A','year_candidate_counts':dict(sorted(year_stats.items())),'patch_version_candidate_counts':dict(sorted(by_version.items(),key=lambda x:version_key(x[0]))),'previously_approved_sections':len(approved),'pending_2025_2026':len(pending),'priority_batch':len(selected),'selected_versions':dict(collections.Counter(r['patch_version'] for r in selected)),'scope_note':'Counts are unverified heading candidates, not approved patch changes or LCK match coverage'}
    COVERAGE.write_text(json.dumps(coverage,ensure_ascii=False,indent=2),encoding='utf-8')
    report={'stage':'04-9A','status':'priority_review_prepared_no_new_approvals_or_index','created_at_utc':datetime.now(timezone.utc).isoformat(),'inputs':{'audit':str(AUDIT.relative_to(ROOT)),'sha256':hashlib.sha256(AUDIT.read_bytes()).hexdigest()},'counts':{'candidate_total':len(rows),'year_2024':year_stats['14'],'year_2025':year_stats['25'],'year_2026':year_stats['26'],'priority_period_candidates':year_stats['25']+year_stats['26'],'review_batch':len(selected),'already_approved':len(approved),'new_approvals':0,'new_indexed_chunks':0},'checks':{'unique_ids':True,'batch_subset_of_audit':all(x['candidate_id'] in all_ids for x in selected),'batch_only_2025_2026':all(version_key(x['patch_version'])[0] in (25,26) for x in selected),'batch_excludes_approved':all(x['candidate_id'] not in approved_ids for x in selected)},'outputs':{'review_batch':str(OUTPUT.relative_to(ROOT)),'coverage':str(COVERAGE.relative_to(ROOT))},'pending':['Manual mode, heading and section end-line verification','Official source URL and publication-date checks','2025-2026 Fearless official rulebook and effective dates','Patch version to individual LCK match linkage','Approved sections incremental indexing in a later substep']}
    REPORT.parent.mkdir(parents=True,exist_ok=True)
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('[04-9A] status:',report['status'])
    print(f"[04-9A] candidates: {len(rows)}, 2025={year_stats['25']}, 2026={year_stats['26']}")
    print(f'[04-9A] review batch: {len(selected)}, newly approved: 0, indexed: 0')
    print('[04-9A] batch:',OUTPUT.relative_to(ROOT))
    print('[04-9A] coverage:',COVERAGE.relative_to(ROOT))
    print('[04-9A] report:',REPORT.relative_to(ROOT))

if __name__=='__main__':
    main()
