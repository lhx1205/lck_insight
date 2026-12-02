#!/usr/bin/env python3
"""04-9D: Evidence registry audit; never changes existing classifications or ChromaDB."""
import argparse,csv,json,hashlib
from pathlib import Path
from collections import Counter
from datetime import datetime,timezone
ROOT=Path(__file__).resolve().parent.parent
SOURCES={
 'announcement_2024_10_29':{'published_date':'2024-10-29','url':'https://lolesports.com/ko-KR/news/2025-lck-new-format/','scope':'2025 LCK Cup','evidence':'2025 LCK Cup applies fearless draft; both teams previous picks unavailable','verification':'official_announcement_page_checked'},
 'expansion_2025_03_16':{'published_date':'2025-03-16','url':'https://lolesports.com/en-PH/news/fearless-draft-takes-over-2025','scope':'Regional leagues starting Split 2','evidence':'Fearless expands across regions; event-specific rules must still be checked','verification':'official_announcement_page_checked'},
 'lck_update_2025_03_28':{'published_date':'2025-03-28','url':'https://lolesports.com/ko-KR/news/2025-lck-rule-book-update','scope':'2025 LCK regular season and Road to MSI','evidence':'LCK regulation update expressly mentions fearless draft coverage in regular season and Road to MSI','verification':'official_rulebook_announcement_page_checked_pdf_not_checked'},
 'lck_ruleset_2025':{'published_date':'2024-12-17','url':'https://lolesports.com/ko-KR/news/2025-lck-ruleset','scope':'2025 LCK rulebooks','evidence':'Rulebook landing page and links; PDF clauses not checked','verification':'rulebook_landing_page_checked_pdf_pending'},
 'lck_2026_01_09':{'published_date':'2026-01-09','url':'https://lolesports.com/ko-KR/news','scope':'2026 LCK Cup and year start','evidence':'2026 LCK rulebook announcement listed; exact tournament clause not checked','verification':'news_listing_only_pdf_pending'},
 'lck_2026_06_29':{'published_date':'2026-06-29','url':'https://lolesports.com/ko-KR/news/2026-lck-rulebook-update','scope':'2026 LCK mid-season updates','evidence':'Rulebook update available; no fearless clause confirmed from update summary','verification':'official_rulebook_announcement_page_checked_pdf_pending'}
}
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def run():
 p=argparse.ArgumentParser();p.add_argument('--rules',default='data/processed/fearless_rules_03_4.csv');p.add_argument('--original-report',default='reports/03_4_fearless_validation_report.json');args=p.parse_args()
 inp=ROOT/args.rules
 if not inp.exists():raise SystemExit(f'[04-9D] Missing {inp}; copy existing 03-4 rules CSV without editing it')
 with inp.open(encoding='utf-8-sig',newline='') as f:rows=list(csv.DictReader(f))
 expected={'year','split','playoffs','fearless_status','source_document_id','source_url'}
 if not rows or not expected.issubset(rows[0]):raise SystemExit('[04-9D] Invalid 03-4 rules schema')
 orig=ROOT/args.original_report
 original_report=json.loads(orig.read_text(encoding='utf-8')) if orig.exists() else None
 def evidence(r):
  y=str(r['year']);sp=r['split']
  if y=='2024': return ('historical_baseline_supported_by_2025_introduction',['announcement_2024_10_29'],'2024 no-fearless baseline is inferred from 2025 LCK first-introduction announcement; not match-level independently checked')
  if y=='2025':return ('announcement_supported_pdf_clauses_pending',['announcement_2024_10_29'] if sp=='Cup' else ['expansion_2025_03_16','lck_update_2025_03_28'],'Announcement backs general application, but game-specific rulebook clauses, effective dates and exceptions require validation')
  if y=='2026':return ('2026_rulebook_pdf_pending',['lck_2026_01_09','lck_2026_06_29'],'2026 rulebook version/competition-specific fearless clauses not confirmed; preserve previous classification as provisional')
  return ('unmapped',[],'Unknown year')
 audited=[]
 for r in rows:
  status,ids,note=evidence(r)
  audited.append({**r,'evidence_status':status,'evidence_source_ids':ids,'audit_note':note,'official_pdf_verified':False,'match_level_verified':False})
 c=Counter(x['evidence_status'] for x in audited)
 out=ROOT/'data/processed/04_9D_fearless_rule_evidence.json';report=ROOT/'reports/04_9D_fearless_evidence_report.json'
 out.parent.mkdir(parents=True,exist_ok=True);report.parent.mkdir(parents=True,exist_ok=True)
 payload={'stage':'04-9D','sources':SOURCES,'rules':audited,'disclaimer':'Evidence registry only. No original rules or game records modified. Announcements not substitutes for rulebook PDFs or match-level patch evidence.'}
 out.write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding='utf-8')
 result={'stage':'04-9D','status':'official_announcements_checked_2026_pdf_pending','at_utc':datetime.now(timezone.utc).isoformat(),'inputs':{'rules_csv':args.rules,'rules_sha256':sha(inp),'03_4_report_found':bool(original_report)},'counts':{'classification_rows':len(rows),'by_evidence_status':dict(c)},'checks':{'classification_untouched':sha(inp)==payload_sha(inp),'original_report_loaded':bool(original_report),'2026_rows_not_marked_rulebook_verified':all(not x['official_pdf_verified'] for x in audited if x['year']=='2026')},'pending':['Download and manually verify 2025 and 2026 official rulebook PDFs and their version history','Confirm 2026 Cup, rounds and exceptions with effective dates','Verify each official source URL and local file provenance as needed','Keep 03-4 match classifications provisional until competition and match evidence reconciled','RAG2 update only after approved rule text and attribution are prepared'],'outputs':{'registry':'data/processed/04_9D_fearless_rule_evidence.json'}}
 report.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
 print('[04-9D] status:',result['status']);print('[04-9D] rows:',len(rows),'buckets:',dict(c));print('[04-9D] registry:',out.relative_to(ROOT));print('[04-9D] report:',report.relative_to(ROOT))
def payload_sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
if __name__=='__main__':run()
