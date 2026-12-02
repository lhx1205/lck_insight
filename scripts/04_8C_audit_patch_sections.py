#!/usr/bin/env python3
"""04-8C: conservative section boundary audit, NO automatic approval or indexing.
Run from LCK_Insight: python scripts/04_8C_audit_patch_sections.py
Reads 04-8B CSV, 04-4 official documents; writes audit proposals + report only.
"""
import csv, json, hashlib, re, argparse, sys
from pathlib import Path
from collections import Counter
from datetime import datetime, timezone

STOP_HEADERS = {'아이템','아이템 상향','아이템 하향','아레나','무작위 총력전','칼바람 나락','추천 룬','스킨','버그 수정','정글 피해량 조정','시스템','챔피언','챔피언 상향','챔피언 하향','챔피언 조정','챔피언 변경 사항','챔피언 업데이트','룬','게임 모드','기타'}
CHANGE = re.compile(r'⇒|→|증가|감소|상향|하향|변경|조정|개선|수정|추가|삭제|재사용 대기시간|피해량|회복량')

def sha(s): return hashlib.sha256(s.encode('utf-8')).hexdigest()
def load_jsonl(path):
    return [json.loads(s) for s in path.read_text(encoding='utf-8-sig').splitlines() if s.strip()]

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--root',type=Path);a=ap.parse_args()
    root=(a.root or Path(__file__).resolve().parent.parent).resolve(); base=root/'data'/'processed'
    with (base/'04_8B_patch_triage.csv').open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f); rows=list(reader)
    if len(rows)!=1271 or len({r['candidate_id'] for r in rows})!=1271:raise ValueError('Expected 1271 unique candidates')
    docs={x['document_id']:x for x in load_jsonl(base/'04_4_official_documents.jsonl') if x['document_type']=='patch_note'}
    if len(docs)!=37:raise ValueError('Expected 37 patch documents')
    audited=[];counts=Counter(); samples=[]
    for r in rows:
        did=r['document_id'];doc=docs[did]; content=doc['content'];lines=content.splitlines()
        if sha(content)!=r['document_content_hash'] or doc['content_hash']!=r['document_content_hash']:
            raise ValueError(f'Content hash mismatch: {did}')
        start=int(r['heading_line']);stop=int(r['suggested_max_end_line_UNVERIFIED'])
        if not (1<=start<=stop<=len(lines)) or lines[start-1].strip()!=r['champion_name_ko']:
            raise ValueError(f'Invalid heading/bounds: {r["candidate_id"]}')
        blockers=[i for i in range(start+1,stop+1) if lines[i-1].strip() in STOP_HEADERS]
        proposed=(blockers[0]-1 if blockers else stop)
        body='\n'.join(lines[start:proposed]); change=bool(CHANGE.search(body))
        special=r['triage_bucket']=='mode_or_nonstandard_review' or r['context_mode_guess']!='standard_or_unknown'
        if special:queue='special_mode_or_scope_review'
        elif blockers:queue='boundary_review'
        elif not change:queue='weak_change_evidence_review'
        elif proposed-start>55:queue='long_section_review'
        else:queue='standard_manual_review'
        counts[queue]+=1
        x=dict(r)
        x.update({'audit_queue':queue,'suggested_end_line_NOT_APPROVED':proposed,
                  'first_blocker_line':blockers[0] if blockers else '',
                  'first_blocker_text':lines[blockers[0]-1].strip() if blockers else '',
                  'actual_change_signal':str(change).lower(),
                  'audit_excerpt':body[:350].replace('\n',' | '),
                  'approved_for_index':'NO', 'reviewer_confirmed_end_line':'',
                  'reviewer_decision':'needs_review'})
        audited.append(x)
        if len(samples)<8 and queue in ('boundary_review','special_mode_or_scope_review'):samples.append({'candidate_id':r['candidate_id'],'queue':queue,'cutoff':proposed})
    out=base/'04_8C_patch_audit.csv';report=root/'reports'/'04_8C_patch_audit_report.json'
    if out.exists():raise FileExistsError(f'Preserve existing review edits: {out}')
    out.parent.mkdir(parents=True,exist_ok=True)
    with out.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(audited[0]));writer.writeheader();writer.writerows(audited)
    result={'stage':'04-8C','status':'audit_prepared_human_review_required',
            'created_at_utc':datetime.now(timezone.utc).isoformat(),
            'counts':{'patch_documents':len(docs),'candidates':len(audited),'audit_queues':dict(counts),'approved':0,'indexed':0},
            'checks':{'candidate_ids_unique':True,'patch_hashes_match':True,'heading_lines_match':True,'section_bounds_valid':True,'source_review_csv_preserved':True},
            'sample_flags':samples,
            'outputs':{'audit_csv':'data/processed/04_8C_patch_audit.csv','report':'reports/04_8C_patch_audit_report.json'},
            'pending':['No section approved automatically. Review mode, effective patch, boundaries and real changes.',
                       'Ensure ARAM/Arena/rune/item text is not indexed as Summoner Rift balance changes.',
                       'Verify official URL and publication date before historical claims.',
                       'After human approval, implement separate fail-closed indexing with immutable source hashes.']}
    report.parent.mkdir(parents=True,exist_ok=True)
    report.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('[04-8C] status:',result['status'])
    print('[04-8C] candidates:',len(audited),'queues:',dict(counts))
    print('[04-8C] approved: 0, indexed: 0')
    print('[04-8C] audit:',out.relative_to(root))
    print('[04-8C] report:',report.relative_to(root))
if __name__=='__main__':
    try:main()
    except Exception as e:print(f'[04-8C] FAILED: {type(e).__name__}: {e}',file=sys.stderr);sys.exit(1)
