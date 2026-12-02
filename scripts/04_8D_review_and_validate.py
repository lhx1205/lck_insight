#!/usr/bin/env python3
"""04-8D: make review batch, validate explicit approvals. No Chroma/API writes."""
import argparse,csv,hashlib,json,collections
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
AUDIT=ROOT/'data/processed/04_8C_patch_audit.csv'
DOCS=ROOT/'data/processed/04_4_official_documents.jsonl'
OUT=ROOT/'data/processed/04_8D_review_decisions.csv'
REPORT=ROOT/'reports/04_8D_review_validation_report.json'
FIELDS=['candidate_id','document_id','patch_version','champion_id','champion_name_ko','heading_line','suggested_end_line_NOT_APPROVED','audit_queue','context_header','original_hash','source_url','reviewer_decision','reviewer_confirmed_end_line','verified_game_mode','reviewer_note']
def rows(path):
 with path.open('r',encoding='utf-8-sig',newline='') as f: return list(csv.DictReader(f))
def write(path,records,fields):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(records)
def docs():
 result={}
 with DOCS.open(encoding='utf8') as f:
  for line in f:
   d=json.loads(line)
   if d.get('document_type')=='patch_note':result[d['document_id']]=d
 return result
def main():
 p=argparse.ArgumentParser();p.add_argument('--batch-size',type=int,default=25);p.add_argument('--validate',action='store_true');a=p.parse_args()
 audit=rows(AUDIT); original=docs(); byid={x['candidate_id']:x for x in audit}
 assert len(byid)==len(audit),'duplicate candidate IDs'
 if not a.validate:
  if OUT.exists():
   print('[04-8D] Existing decisions file preserved:',OUT.relative_to(ROOT));return
  preferred=[r for r in audit if r['audit_queue']=='standard_manual_review'][:max(1,a.batch_size)]
  batch=[]
  for r in preferred:
   batch.append(dict(candidate_id=r['candidate_id'],document_id=r['document_id'],patch_version=r['patch_version'],champion_id=r['champion_id'],champion_name_ko=r['champion_name_ko'],heading_line=r['heading_line'],suggested_end_line_NOT_APPROVED=r['suggested_end_line_NOT_APPROVED'],audit_queue=r['audit_queue'],context_header=r['context_header'],original_hash=r['document_content_hash'],source_url=r['source_url'],reviewer_decision='needs_review',reviewer_confirmed_end_line='',verified_game_mode='',reviewer_note=''))
  write(OUT,batch,FIELDS)
  print(f'[04-8D] review batch created: {len(batch)}; approvals: 0; indexed: 0')
  print('[04-8D] edit:',OUT.relative_to(ROOT));print('[04-8D] original audit unchanged')
  return
 decisions=rows(OUT); approved=[]; errors=[]; results=[]
 for r in decisions:
  cid=r['candidate_id']; arow=byid.get(cid); reason=[]
  if not arow: reason.append('candidate not in audit');results.append({'id':cid,'status':'invalid','reasons':reason});errors.append(cid);continue
  doc=original.get(arow['document_id']);
  if not doc:reason.append('source document missing');
  else:
   content=doc['content']; actual=hashlib.sha256(content.encode('utf8')).hexdigest()
   if actual != arow['document_content_hash'] or r['original_hash'] != actual:reason.append('source hash mismatch')
   if r['document_id']!=arow['document_id'] or r['champion_id']!=arow['champion_id'] or r['heading_line']!=arow['heading_line']:reason.append('candidate identity mismatch')
   if r['source_url']!=arow['source_url']:reason.append('source URL mismatch')
  decision=r['reviewer_decision'].strip().lower()
  if decision not in ('approved','rejected','needs_review'):reason.append('invalid reviewer_decision')
  if decision=='approved' and doc:
   try: start=int(arow['heading_line']);end=int(r['reviewer_confirmed_end_line']);
   except ValueError: start=end=0;reason.append('missing numeric end line')
   lines=doc['content'].splitlines()
   if not (1<=start<=end<=len(lines)):reason.append('invalid line range')
   else:
    if lines[start-1].strip()!=arow['champion_name_ko'].strip():reason.append('heading text mismatch')
    block=lines[start:end]
    if not any('⇒' in s or '→' in s for s in block):reason.append('no explicit before-after change evidence')
    if end>int(arow['suggested_end_line_NOT_APPROVED']):reason.append('end beyond previous proposed boundary; requires separate original re-audit')
   if r['verified_game_mode']!='summoners_rift':reason.append('only explicitly confirmed summoners_rift accepted')
   if not r['reviewer_note'].strip():reason.append('reviewer_note required')
   if not reason:
    approved.append({'candidate_id':cid,'document_id':arow['document_id'],'champion_id':arow['champion_id'],'start_line':start,'end_line':end,'game_mode':'summoners_rift','source_url':arow['source_url'],'content_hash':doc['content_hash'],'patch_version':arow['patch_version'],'reviewer_note':r['reviewer_note']})
  status='approved' if decision=='approved' and not reason else 'blocked' if reason else decision
  if reason:errors.append(cid)
  results.append({'id':cid,'status':status,'reasons':reason})
 report={'stage':'04-8D','status':'review_validation_only_no_index','reviewed_rows':len(decisions),'approved':len(approved),'blocked':len(errors),'approved_sections':approved,'decisions':results,'cautions':['Local source structure only; URLs and match patch applicability unverified','No ChromaDB/API calls','Approve only after manual inspection of source and game mode']}
 write_path=ROOT/'data/processed/04_8D_approved_sections.json'
 write_path.write_text(json.dumps(approved,ensure_ascii=False,indent=2),encoding='utf8')
 REPORT.parent.mkdir(parents=True,exist_ok=True);REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(f'[04-8D] approved: {len(approved)}, blocked: {len(errors)}, indexed: 0')
 print('[04-8D] report:',REPORT.relative_to(ROOT))
if __name__=='__main__':main()
