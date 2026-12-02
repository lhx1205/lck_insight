# -*- coding: utf-8 -*-
"""04-9G: Version-aware evidence registry; no modifications to original data/ChromaDB."""
from __future__ import annotations
import argparse, csv, hashlib, json, re
from pathlib import Path
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / 'data' / 'processed'
REPORTS = ROOT / 'reports'
NOTICE_URL = 'https://lolesports.com/ko-KR/news/2025-lck-rule-book-update'
NOTICE_DATE = '2025-03-28'

def sha256(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def load_jsonl(p):
    with p.open('r', encoding='utf-8-sig') as f:
        return [json.loads(line) for line in f if line.strip()]

def norm(s):
    return re.sub(r'\s+', '', s or '').lower()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--strict', action='store_true', help='fail if expected input missing')
    args = ap.parse_args()
    p25 = PROCESSED / '04_9F_2025_rulebook_evidence.jsonl'
    p26 = PROCESSED / '04_9E_rulebook_evidence.jsonl'
    pcsv = PROCESSED / 'fearless_rules_03_4.csv'
    missing = [str(p.relative_to(ROOT)) for p in [p25,p26,pcsv] if not p.is_file()]
    if missing:
        print('[04-9G] missing required inputs:', ', '.join(missing))
        raise SystemExit(2)
    d25 = load_jsonl(p25)
    d26 = load_jsonl(p26)
    original_csv_hash = sha256(pcsv)
    with pcsv.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    if len(d25) != 3 or len(d26) != 2 or len(rows) != 16:
        print(f'[04-9G] FAIL: unexpected input counts 2025={len(d25)}, 2026={len(d26)}, rules={len(rows)}')
        raise SystemExit(2)
    byid={d['id']:d for d in d25}
    required={'2025_general_initial','2025_general_march','2025_tournament_initial'}
    if set(byid)!=required:
        raise ValueError(f'Unexpected document IDs: {set(byid)}')
    for d in d25:
        if not d.get('sha256') or len(d['sha256']) != 64:
            raise ValueError('Missing document hash: '+d['id'])
    for d in d26:
        if not d.get('pdf_sha256') or not d.get('text_sha256'):
            raise ValueError('Missing PDF/text hash in 04-9E manifest')
    # 04-9F contains keyword hits, not full authoritative clause text.
    tournament=byid['2025_tournament_initial']
    excerpts = [line for e in tournament.get('evidence',[]) for line in e.get('matching_lines',[])]
    cup_found=any('Fearless' in t and ('그룹 배틀' in t or '그룹' in t) for t in excerpts)
    regular_found=any('토너먼트 드래프트' in t and '정규 시즌' in t for t in excerpts)
    clause25=any('7.7.1.2' in line for e in byid['2025_general_march'].get('evidence',[]) for line in e.get('matching_lines',[]))
    # Versioned evidence: local docs vs official public announcement, independent status.
    timeline = [
      {'evidence_id':'2025_initial_tournament_cup','year':2025,'competition':'LCK Cup','scope':'group battle, play-in, playoffs',
       'draft':'fearless','evidence_type':'local_tournament_rulebook','source_document_id':'2025_tournament_initial',
       'evidence_status':'local_text_checked' if cup_found else 'needs_review',
       'notes':'Initial tournament rulebook explicitly specifies Fearless for Cup stages'},
      {'evidence_id':'2025_initial_tournament_regular','year':2025,'competition':'LCK regular season','scope':'rounds 1-5',
       'draft':'tournament_draft_in_early_version','evidence_type':'local_tournament_rulebook','source_document_id':'2025_tournament_initial',
       'evidence_status':'historical_version_superseded_by_later_announcement' if regular_found else 'needs_review',
       'notes':'Historical text only. DO NOT infer this was the actual format of subsequent regular-season matches'},
      {'evidence_id':'2025_march_rule_clause','year':2025,'competition':'LCK general','scope':'clause 7.7.1.2',
       'draft':'fearless_clause_exists','evidence_type':'local_general_rulebook','source_document_id':'2025_general_march',
       'evidence_status':'local_clause_heading_checked' if clause25 else 'needs_review',
       'notes':'Clause presence does not independently establish tournament applicability'},
      {'evidence_id':'2025_march28_official_notice','year':2025,'competition':'LCK regular season and Road to MSI','scope':'competition-level format',
       'draft':'fearless','evidence_type':'official_announcement','source_url':NOTICE_URL,'announced_on':NOTICE_DATE,
       'evidence_status':'official_announcement_confirmed_local_pdf_not_retrieved',
       'notes':'Official announcement explicitly states amendment of tournament-specific rules; precise amended PDF and effective clauses not loaded'},
    ]
    for d in d26:
        timeline.append({'evidence_id':d['document_id'],'year':2026,'competition':'LCK/LCK CL general rules',
        'scope':'clause 7.7.1.2','draft':'fearless_clause_exists','evidence_type':'local_general_rulebook',
        'source_document_id':d['document_id'],'revision_date':d.get('revision_date'),
        'effective_date':d.get('effective_date'),'page_start':d.get('page_start'),'page_end':d.get('page_end'),
        'pdf_sha256':d['pdf_sha256'],'text_sha256':d['text_sha256'],
        'evidence_status':'local_clause_extracted_competition_scope_pending',
        'notes':'Do not apply retroactively or infer competition-specific format'})
    linked=[]
    for i,row in enumerate(rows,1):
        yr=str(row.get('year',''))
        if yr=='2024':
            ids=['2025_march28_official_notice']; status='historical_baseline_indirect'
        elif yr=='2025':
            ids=['2025_initial_tournament_cup','2025_march28_official_notice']; status='announcement_and_initial_rules_match_specificity_pending'
        elif yr=='2026':
            ids=[d['document_id'] for d in d26]; status='general_rule_clauses_present_tournament_specific_pending'
        else:
            ids=[]; status='unknown_year'
        linked.append({'rule_row':i,'year':row.get('year'),'split':row.get('split'),
        'playoffs':row.get('playoffs'),'effective_from':row.get('effective_from'),
        'effective_to':row.get('effective_to'),'original_fearless_status':row.get('fearless_status'),
        'source_document_id_original':row.get('source_document_id'),
        'linked_evidence_ids':ids,'verification_status':status,
        'match_level_verified':False})
    REPORTS.mkdir(parents=True,exist_ok=True)
    PROCESSED.mkdir(parents=True,exist_ok=True)
    timeline_path=PROCESSED/'04_9G_rule_version_timeline.json'
    link_path=PROCESSED/'04_9G_fearless_rule_evidence_links.csv'
    report_path=REPORTS/'04_9G_rule_comparison_report.json'
    timeline_path.write_text(json.dumps(timeline,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    with link_path.open('w',encoding='utf-8-sig',newline='') as f:
        cols=['rule_row','year','split','playoffs','effective_from','effective_to','original_fearless_status','source_document_id_original','linked_evidence_ids','verification_status','match_level_verified']
        w=csv.DictWriter(f,fieldnames=cols);w.writeheader()
        for x in linked:
            y=dict(x);y['linked_evidence_ids']=';'.join(x['linked_evidence_ids']);w.writerow(y)
    report={'stage':'04-9G','status':'rule_version_comparison_prepared_pending_amended_tournament_pdf_and_match_validation',
      'checked_at_utc':datetime.now(timezone.utc).isoformat(),
      'input_counts':{'rulebook_2025':len(d25),'rulebook_2026':len(d26),'classification_rows':len(rows)},
      'input_sha256':{str(p.relative_to(ROOT)):sha256(p) for p in [p25,p26,pcsv]},
      'checks':{'2025_cup_fearless_keyword_found':cup_found,'2025_initial_regular_tournament_draft_found':regular_found,
                '2025_general_clause_heading_found':clause25,'all_rules_linked':len(linked)==16,
                'source_classification_unchanged':original_csv_hash==sha256(pcsv)},
      'cautions':['Keyword checks validate that excerpts are present, not the full legal clause meaning.',
                  '2025-03-28 official announcement verified separately; online data is not fetched at runtime.',
                  'Old version tournament draft does not override later official notice.',
                  '2026 mid/late rulebook not retroactive. 2026 initial/early revisions unverified.',
                  'No match-level classifications changed; official revised competition PDF remains desirable.',
                  'RAG2 indexing intentionally not performed.'],
      'outputs':{'timeline':str(timeline_path.relative_to(ROOT)), 'links':str(link_path.relative_to(ROOT))}}
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('[04-9G] status:',report['status'])
    print(f'[04-9G] documents: {len(d25)+len(d26)}, classification rows: {len(rows)}, linked: {len(linked)}')
    print(f'[04-9G] 2025 cup text: {cup_found}, initial regular text: {regular_found}, clause heading: {clause25}')
    print('[04-9G] no API calls, no ChromaDB writes, original CSV unchanged')
    print('[04-9G] timeline:', timeline_path.relative_to(ROOT).as_posix())
    print('[04-9G] links:', link_path.relative_to(ROOT).as_posix())
    print('[04-9G] report:', report_path.relative_to(ROOT).as_posix())

if __name__=='__main__':main()
