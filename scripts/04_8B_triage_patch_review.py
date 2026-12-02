#!/usr/bin/env python3
"""04-8B: classify patch-heading candidates for human review, NEVER auto-approve/index.
Input: 04-8A review CSV + 04-4 cleaned document JSONL.
Output: new triage CSV and JSON report. Original 04-8A CSV is untouched.
Run from LCK_Insight: python scripts/04_8B_triage_patch_review.py
"""
import csv, json, hashlib, re, sys
from collections import Counter, defaultdict
from pathlib import Path
from datetime import datetime, timezone

HEADER_MODE = {'아레나':'arena','무작위 총력전':'aram','칼바람 나락':'aram',
               '추천 룬':'recommended_runes', '아이템':'item', '아이템 상향':'item',
               '아이템 하향':'item', '버그 수정':'bugfix', '스킨':'skin',
               '정글 피해량 조정':'system','시스템':'system'}
RESET_HEADERS = {'챔피언', '챔피언 상향', '챔피언 하향', '챔피언 조정', '챔피언 변경 사항', '챔피언 업데이트'}
VALUE_PAT = re.compile(r'(?:⇒|→|\b증가\b|\b감소\b|상향|하향|변경|조정|개선|수정|이제|추가|삭제|재사용 대기시간|피해량|회복량)')

def load_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line.strip()]

def main():
    import argparse
    a=argparse.ArgumentParser(); a.add_argument('--root',type=Path); args=a.parse_args()
    root=(args.root or Path(__file__).resolve().parent.parent).resolve()
    base=root/'data'/'processed'
    source=base/'04_8_patch_review.csv'
    with source.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f); rows=list(reader); fields=reader.fieldnames
    if not rows or len(rows)!=1271: raise ValueError(f'Expected original 1271 candidates, got {len(rows)}')
    docs={d['document_id']:d for d in load_jsonl(base/'04_4_official_documents.jsonl') if d['document_type']=='patch_note'}
    if len(docs)!=37: raise ValueError('Expected 37 patch docs')
    grouped=defaultdict(list)
    for row in rows:
        if row['review_status'] != 'pending' or row['verified_end_line'].strip():
            raise ValueError('Input already contains review edits; preserve and manually adjudicate separately')
        grouped[row['document_id']].append(row)
    if set(grouped)!=set(docs): raise ValueError('Patch IDs mismatch')
    out=[]; counts=Counter(); examples=defaultdict(list)
    for did, doc in docs.items():
        body=doc['content']; digest=hashlib.sha256(body.encode('utf-8')).hexdigest()
        lines=body.splitlines(); group=sorted(grouped[did], key=lambda r:int(r['heading_line']))
        if any(r['document_content_hash']!=digest for r in group):raise ValueError(f'Content hash differs: {did}')
        headings={int(r['heading_line']):r for r in group}
        for k,r in enumerate(group):
            begin=int(r['heading_line']); proposed=int(r['suggested_max_end_line_UNVERIFIED'])
            if not 1<=begin<=len(lines) or lines[begin-1].strip()!=r['champion_name_ko']:raise ValueError(f'Changed heading: {did}:{begin}')
            next_champ=int(group[k+1]['heading_line']) if k+1<len(group) else len(lines)+1
            if proposed!=next_champ-1:raise ValueError(f'Candidate upper bound changed: {did}:{begin}')
            # Scan preceding short section labels to infer rough area, not an official mode classification.
            prior=[(j,lines[j-1].strip()) for j in range(1,begin) if lines[j-1].strip() in HEADER_MODE or lines[j-1].strip() in RESET_HEADERS]
            last=prior[-1][1] if prior else ''
            area=HEADER_MODE.get(last,'standard_or_unknown')
            # An intervening topic/header always means the proposed bound may include unrelated text.
            intervening=[(n,lines[n-1].strip()) for n in range(begin+1,proposed+1) if lines[n-1].strip() in HEADER_MODE or lines[n-1].strip() in RESET_HEADERS]
            upper_bound=intervening[0][0]-1 if intervening else proposed
            excerpt=' '.join(x.strip() for x in lines[begin: min(upper_bound, begin+16)] if x.strip())
            change_signal=bool(VALUE_PAT.search(excerpt))
            if area in {'arena','aram','recommended_runes','skin','item','system'}:
                decision='mode_or_nonstandard_review'; reason='Possible special game mode or nonstandard section; do not attach as standard LCK balance change'
            elif intervening:
                decision='boundary_review'; reason='Non-champion heading before next champion; verify actual section ends here'
            elif not change_signal:
                decision='weak_evidence_review'; reason='No straightforward modification signal within preview; full text review required'
            else:
                decision='standard_candidate_review'; reason='Change-like text exists but heading+boundary+mode still require review'
            record=dict(r)
            record.update({'triage_bucket':decision,'context_header':last,'context_mode_guess':area,
                           'intervening_heading_line':intervening[0][0] if intervening else '',
                           'intervening_heading_text':intervening[0][1] if intervening else '',
                           'proposed_cutoff_NOT_VERIFIED':upper_bound,
                           'contains_change_signal':str(change_signal).lower(),
                           'triage_reason':reason})
            out.append(record);counts[decision]+=1
            if len(examples[decision])<4:examples[decision].append(f'{did}:{r["champion_id"]}:{begin}')
    target=base/'04_8B_patch_triage.csv'
    if target.exists():raise FileExistsError(f'Preserve pre-existing triage: {target}')
    with target.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(out[0]));w.writeheader();w.writerows(out)
    report={'stage':'04-8B','status':'triage_prepared_no_sections_approved_or_indexed',
            'created_at_utc':datetime.now(timezone.utc).isoformat(),
            'counts':{'patch_documents':len(docs),'total_candidates':len(out),'triage_buckets':dict(counts),
                      'approved':0,'indexed':0},'examples':dict(examples),
            'checks':{'hash_verified':True,'heading_verified':True,'upper_bounds_verified':True,'original_csv_untouched':True},
            'outputs':{'triage_csv':'data/processed/04_8B_patch_triage.csv'},
            'cautions':['No triage category signifies approval or verified LoL game mode',
                        'Section cutoff is proposed only; reviewer must confirm exact end line',
                        'Do not treat patch publication as evidence of LCK match patch applicability',
                        'No GMS/API/Chroma write performed']}
    dest=root/'reports'/'04_8B_patch_triage_report.json'; dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[04-8B] status: {report["status"]}')
    print(f'[04-8B] candidates: {len(out)}, categories: {dict(counts)}')
    print('[04-8B] approved: 0, indexed: 0')
    print('[04-8B] triage: data/processed/04_8B_patch_triage.csv')
    print('[04-8B] report: reports/04_8B_patch_triage_report.json')

if __name__=='__main__':
    try: main()
    except Exception as exc:
        print(f'[04-8B] FAILED: {type(exc).__name__}: {exc}',file=sys.stderr);sys.exit(1)
