#!/usr/bin/env python3
"""LCK Insight 04-8A: prepare auditable patch section review; NO API or DB writes.
Run: python scripts/04_8_prepare_patch_review.py
Review data/processed/04_8_patch_review.csv and 04_8_patch_previews.txt.
Do NOT treat heading matches or suggested boundaries as verified patch sections.
"""
from __future__ import annotations
import csv
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import argparse
import sys


def sha(s): return hashlib.sha256(s.encode('utf-8')).hexdigest()
def read_jsonl(p):
    if not p.is_file(): raise FileNotFoundError(str(p))
    return [json.loads(x) for x in p.read_text(encoding='utf-8-sig').splitlines() if x.strip()]
def save_json(p,v):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',type=Path,help='Default: script parent parent = LCK_Insight')
    parser.add_argument('--preview-lines',type=int,default=10)
    args=parser.parse_args()
    if args.preview_lines<1 or args.preview_lines>30: raise ValueError('preview-lines must be 1..30')
    root=(args.root or Path(__file__).resolve().parent.parent).resolve()
    input_dir=root/'data/processed'
    docs=read_jsonl(input_dir/'04_4_official_documents.jsonl')
    manifest=read_jsonl(input_dir/'04_4_official_manifest.jsonl')
    by_id={d['document_id']:d for d in docs}
    mm={d['document_id']:d for d in manifest}
    if len(docs)!=212 or len(by_id)!=212 or set(by_id)!=set(mm): raise ValueError('04-4 manifest mismatch; expected 212 distinct IDs')
    patch_docs={k:v for k,v in by_id.items() if v['document_type']=='patch_note'}
    if len(patch_docs)!=37: raise ValueError('Expected exactly 37 patch candidates')
    candidate_path=input_dir/'04_7_patch_section_candidates.json'
    candidates=json.loads(candidate_path.read_text(encoding='utf-8-sig'))['patches']
    if len(candidates)!=37: raise ValueError('Expected 37 patch review entries')
    rows=[]; previews=[]; flags=Counter()
    for entry in candidates:
        did=entry['document_id']
        if did not in patch_docs: raise ValueError(f'Unexpected patch ID {did}')
        doc=patch_docs[did]
        if doc['content_hash']!=mm[did]['content_hash'] or sha(doc['content'])!=doc['content_hash']:
            raise ValueError(f'Source text changed: {did}')
        lines=doc['content'].splitlines()
        matches=entry['heading_candidates']
        for pos,cand in enumerate(matches):
            line_no=int(cand['line_number'])
            cid=cand['champion_id']
            if not 1<=line_no<=len(lines) or lines[line_no-1].strip()!=cand['name_ko']:
                raise ValueError(f'Candidate heading changed: {did}:{line_no}')
            next_line=int(matches[pos+1]['line_number']) if pos+1<len(matches) else len(lines)+1
            # This is merely a suggested upper bound, NEVER a verified end-of-section.
            possible_end=next_line-1
            preview_end=min(len(lines),line_no+args.preview_lines)
            candidate_id='patchreview:'+sha(f'{did}|{cid}|{line_no}|{doc["content_hash"]}')[:24]
            # REVIEWER MUST WRITE exact verified end_line and change review_status to approved.
            # No metadata/sections are indexed by this script.
            row={'candidate_id':candidate_id,'document_id':did,'patch_version':doc.get('patch_version') or '',
                'champion_id':cid,'champion_name_ko':cand['name_ko'],
                'heading_line':line_no,'suggested_max_end_line_UNVERIFIED':possible_end,
                'verified_end_line':'','review_status':'pending','review_note':'',
                'document_content_hash':doc['content_hash'],'source_url':doc['source_url']}
            rows.append(row)
            flags['heading_candidates']+=1
            if pos==len(matches)-1: flags['last_candidate_in_patch']+=1
            if next_line<=line_no: raise ValueError(f'Nonascending candidates in {did}')
            previews.append(f'=== {candidate_id} | {did} | {cid} | heading {line_no} | unverified suggested upper bound {possible_end} ===')
            for n in range(max(1,line_no-2),preview_end+1):
                previews.append(f'{n:5d} | {lines[n-1]}')
            previews.append('')
    ids=[r['candidate_id'] for r in rows]
    if len(ids)!=len(set(ids)): raise ValueError('Nonunique candidate IDs')
    csv_file=input_dir/'04_8_patch_review.csv'
    preview_file=input_dir/'04_8_patch_previews.txt'
    report_file=root/'reports/04_8_patch_review_report.json'
    # Preserve human edits: never overwrite an existing review file.
    if csv_file.exists():
        raise FileExistsError(f'Review sheet already exists (preserved): {csv_file}. Rename or archive it before regenerating.')
    csv_file.parent.mkdir(parents=True,exist_ok=True)
    with csv_file.open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    preview_file.write_text('\n'.join(previews)+'\n',encoding='utf-8')
    report={'stage':'04-8A','status':'review_sheet_prepared_not_indexed',
        'created_at_utc':datetime.now(timezone.utc).isoformat(),
        'inputs':{'manifest':'data/processed/04_4_official_manifest.jsonl',
                  'documents':'data/processed/04_4_official_documents.jsonl',
                  'candidates':'data/processed/04_7_patch_section_candidates.json'},
        'counts':{'patch_documents':len(patch_docs),'heading_candidates':len(rows),'approved':0,'indexed':0},
        'checks':{'patch_ids_in_manifest':True,'document_hashes_match':True,'candidate_lines_match':True,'unique_candidate_ids':True},
        'outputs':{'review_csv':str(csv_file.relative_to(root)).replace('\\','/'),
                   'preview_txt':str(preview_file.relative_to(root)).replace('\\','/')},
        'review_instructions':['A heading match is not proof of a champion change section.',
            'Inspect full original patch content and find where each champion section actually ends.',
            'For confirmed changes only, enter exact verified_end_line and review_status=approved; use rejected or needs_review otherwise.',
            'Do not include unrelated item/system/skin changes or other champion sections.',
            'Do not index any patches until reviewed boundaries and source hashes are checked.',
            'Patch pages and release dates were not verified live; this checks local text only.'],
        'pending':['Human validation of boundaries/actual changes','04-8B reviewed-section indexing',
                   'Official URL/date verification','Fearless rules 2026 version verification']}
    save_json(report_file,report)
    print(f'[04-8A] status: {report["status"]}')
    print(f'[04-8A] patch docs: {len(patch_docs)}, heading candidates: {len(rows)}; indexed: 0')
    print(f'[04-8A] review: {csv_file.relative_to(root)}')
    print(f'[04-8A] previews: {preview_file.relative_to(root)}')
    print(f'[04-8A] report: {report_file.relative_to(root)}')

if __name__=='__main__':
    try:main()
    except Exception as e:
        print(f'[04-8A] FAILED: {type(e).__name__}: {e}',file=sys.stderr)
        sys.exit(1)
