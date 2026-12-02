#!/usr/bin/env python3
"""05-6E: read-only evidence eligibility gate, NOT Prompt2 approval or semantic verification.

Usage (from project root):
 python scripts/05_6E_rule_evidence_gate.py --self-test
 python scripts/05_6E_rule_evidence_gate.py --question "2025 LCK Cup 피어리스 드래프트 규칙은?" --as-of 2025-02-01

No GMS requests, no DB writes, no writes outside reports/05_6E_evidence_gate.json.
"""
from __future__ import annotations
import argparse
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / 'reports/05_6E_evidence_gate.json'

def date_leq(text, as_of):
    if not as_of:
        return True
    try:
        return date.fromisoformat(str(text)[:10]) <= date.fromisoformat(as_of)
    except (ValueError, TypeError):
        return False

def classify(question):
    low = question.casefold()
    is_rule = bool(re.search(r'피어리스|fearless|드래프트|draft|규정|규칙', low))
    cup = bool(re.search(r'\blck\s*cup\b|lck\s*컵|\bcup\b|\b컵\b', low))
    regular = bool(re.search(r'정규|regular|rounds?\s*[1-5]|라운드', low))
    return is_rule, cup, regular

def decide(md, question, as_of):
    """Return (eligible, reason). Eligibility is only structural, not approval."""
    is_rule, cup, regular = classify(question)
    if not is_rule:
        return False, 'not_rule_question'
    typ = md.get('document_type')
    doc_id = md.get('document_id','')
    if typ == 'fearless_summary':
        if md.get('source_kind') != 'official_source_based_project_summary':
            return False, 'unknown_summary_provenance'
        if cup and doc_id == 'fearless_lck_2025_intro':
            published = md.get('published_date')
            if as_of and not date_leq(published, as_of):
                return False, 'published_after_as_of_or_unknown'
            return True, 'cup_announcement_project_summary_not_rulebook'
        return False, 'summary_event_scope_unverified'
    if typ != 'rulebook_evidence':
        return False, 'not_regulation_evidence'
    if md.get('applicability') == 'tournament_draft_historical':
        return False, 'historical_tournament_not_current'
    comp = md.get('competition')
    applicability = md.get('applicability')
    if applicability == 'clause_only':
        if not date_leq(md.get('effective_date'), as_of):
            return False, 'effective_date_not_verified_for_as_of'
        return True, 'definition_clause_only_not_event_adoption'
    if applicability == 'fearless' and comp == 'LCK_Cup' and cup and not regular:
        # Source is historical initial tournament document with unknown effective date.
        # It cannot be used to assert applicability at a particular time.
        return False, 'initial_rulebook_unknown_effective_date'
    return False, 'competition_or_applicability_not_verified'

def exercise():
    q = '2025 LCK Cup 피어리스 드래프트 규칙은?'
    base = {'document_type':'fearless_summary','document_id':'fearless_lck_2025_intro',
            'source_kind':'official_source_based_project_summary','published_date':'2024-10-29'}
    cases = [
        ('cup_announcement',base,q,'2025-02-01',True),
        ('pre_publication',base,q,'2024-09-01',False),
        ('regular_not_cup',base,'2025 LCK 정규시즌 피어리스 규칙','2025-05-01',False),
        ('future_clause',{'document_type':'rulebook_evidence','applicability':'clause_only','competition':'LCK_general', 'effective_date':'2026-09-18'},'2026 LCK 피어리스 규정','2026-02-01',False),
        ('current_definition',{'document_type':'rulebook_evidence','applicability':'clause_only','competition':'LCK_general', 'effective_date':'2025-04-02'},'2025 LCK 피어리스 정의','2025-05-01',True),
        ('historical_regular',{'document_type':'rulebook_evidence','applicability':'tournament_draft_historical','competition':'LCK_regular'},'2025 정규 피어리스 규칙','2025-05-01',False),
        ('unknown_initial_cup',{'document_type':'rulebook_evidence','applicability':'fearless','competition':'LCK_Cup','effective_date':'unknown'},q,'2025-02-01',False),
    ]
    return [{'name':name,'passed':decide(md,ques,dt)[0]==expected} for name,md,ques,dt,expected in cases]

def run():
    p=argparse.ArgumentParser()
    p.add_argument('--self-test',action='store_true')
    p.add_argument('--question',default='2025 LCK Cup 피어리스 드래프트 규칙은?')
    p.add_argument('--as-of',default=None,help='YYYY-MM-DD; temporal constraint, NOT patch version')
    args=p.parse_args()
    if args.as_of: date.fromisoformat(args.as_of)
    if args.self_test:
        tests=exercise(); ok=sum(x['passed'] for x in tests)
        report={'stage':'05-6E','status':'offline_eligibility_test_pass' if ok==len(tests) else 'offline_eligibility_test_fail',
                'checked_at_utc':datetime.now(timezone.utc).isoformat(),'passed':ok,'total':len(tests),'tests':tests,
                'limitations':['Only structural/date gating; no Prompt2 approval, source-text entailment, or LLM calls']}
        OUTPUT.parent.mkdir(parents=True,exist_ok=True)
        OUTPUT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f'[05-6E] eligibility_self_test: {ok}/{len(tests)}')
        print('[05-6E] report: reports/05_6E_evidence_gate.json')
        if ok!=len(tests): raise SystemExit(1)
        return
    from chromadb import PersistentClient
    db=ROOT/'data/chroma'
    if not db.is_dir(): raise RuntimeError('Missing data/chroma')
    col=PersistentClient(path=str(db)).get_collection('lck_official_docs')
    before=col.count()
    all_chunks=col.get(include=['metadatas'])
    records=[]
    for chunk_id, md in zip(all_chunks['ids'],all_chunks['metadatas']):
        md=md or {}
        if md.get('document_type') not in ('rulebook_evidence','fearless_summary'):
            continue
        ok,reason=decide(md,args.question,args.as_of)
        records.append({'chunk_id':chunk_id,'document_id':md.get('document_id'),
            'document_type':md.get('document_type'),'source_kind':md.get('source_kind'),
            'competition':md.get('competition'),'event':md.get('event'),
            'effective_date':md.get('effective_date'),'published_date':md.get('published_date'),
            'source_url':md.get('source_url'),'source_file':md.get('source_file'),
            'eligible_for_followup_review':ok,'reason':reason})
    after=col.count()
    if before!=after: raise RuntimeError('Chroma count unexpectedly changed')
    report={'stage':'05-6E','status':'eligibility_inventory_not_approved',
        'checked_at_utc':datetime.now(timezone.utc).isoformat(),
        'question':args.question,'as_of':args.as_of,
        'rag2_count_before_after':[before,after],
        'eligible_count':sum(x['eligible_for_followup_review'] for x in records),
        'ineligible_count':sum(not x['eligible_for_followup_review'] for x in records),
        'records':records,
        'limitations':['Eligibility does not equal Prompt2 approval or verified support of answer claims.',
          'Clause-only rulebook content cannot prove tournament adoption.',
          'Project summary is not verbatim Riot rulebook text.',
          'This does not inspect source text, call GMS, or prove match applicability.'],
        'writes':['reports/05_6E_evidence_gate.json']}
    OUTPUT.parent.mkdir(parents=True,exist_ok=True)
    OUTPUT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[05-6E] eligibility_inventory_not_approved: eligible={report["eligible_count"]}, excluded={report["ineligible_count"]}')
    print(f'[05-6E] RAG2 unchanged: {before} -> {after}')
    print('[05-6E] report: reports/05_6E_evidence_gate.json')

if __name__=='__main__':
    run()
