#!/usr/bin/env python3
"""LCK Insight 04-9E: preserve provenance and extract only clause 7.7.1.2.
Read-only for original PDFs and ChromaDB. Run from project root.
Requires: pymupdf (pip install pymupdf).
"""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
import pymupdf

ROOT = Path(__file__).resolve().parent.parent if Path(__file__).resolve().parent.name == 'scripts' else Path.cwd()
SPECS = [
    ('2026-06', 'lck_rulebook_2026_06.pdf', '2026-06-29', '2026-07-29'),
    ('2026-08', 'lck_rulebook_2026_08.pdf', '2026-08-19', '2026-09-18'),
]

def sha256(blob): return hashlib.sha256(blob).hexdigest()

def clean(s):
    return re.sub(r'\s+', ' ', s.replace('\u200b','').replace('\ufeff','')).strip()

def extract(path, version, revised, effective):
    raw=path.read_bytes()
    doc=pymupdf.open(stream=raw,filetype='pdf')
    pages=[clean(page.get_text()) for page in doc]
    # Limit to the substantive rules chapter; do not search the TOC.
    hits=[i for i, s in enumerate(pages) if re.search(r'7\s*\.\s*7\s*\.\s*1\s*\.\s*2\s*피어리스',s)]
    if len(hits)!=1:
        raise ValueError(f'{version}: expected one clause heading after whitespace normalization, got {hits}')
    start=hits[0]
    joined=' '.join(pages[start:min(len(pages),start+3)])
    begin=re.search(r'7\s*\.\s*7\s*\.\s*1\s*\.\s*2\s*피어리스',joined)
    end=re.search(r'7\s*\.\s*7\s*\.\s*1\s*\.\s*3(?!\d)',joined[begin.end():])
    if not end: raise ValueError(f'{version}: missing clause 7.7.1.3 boundary')
    segment=joined[begin.start():begin.end()+end.start()]
    # Explicitly check all five numbered subclauses; no silent acceptance.
    for n in range(1,6):
        if not re.search(rf'7\s*\.\s*7\s*\.\s*1\s*\.\s*2\s*\.\s*{n}(?!\d)',segment):
            raise ValueError(f'{version}: missing 7.7.1.2.{n}')
    endpage=next(i+1 for i in range(start,min(start+3,len(pages))) if '7.7.1.3' in pages[i] or re.search(r'7\s*\.\s*7\s*\.\s*1\s*\.\s*3',pages[i]))
    return {
      'document_id':f'lck_rulebook:{version}:7.7.1.2', 'source_type':'official_rulebook_pdf',
      'version':version,'revision_date':revised,'effective_date':effective,
      'pdf_file':path.name,'pdf_sha256':sha256(raw),'pdf_pages':len(doc),
      'clause':'7.7.1.2', 'page_start':start+1,'page_end':endpage,
      'text':segment, 'text_sha256':sha256(segment.encode('utf-8')),
      'source_url_status':'not_verified_by_script',
      'competition_scope_status':'separate_tournament_rulebook_required',
      'match_applicability_status':'unverified',
      'rag2_index_status':'not_indexed',
    }

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--input-dir',default='data/raw/riot_rulebooks')
    args=ap.parse_args()
    folder=ROOT/args.input_dir
    out=ROOT/'data/processed'; reports=ROOT/'reports'
    out.mkdir(parents=True,exist_ok=True); reports.mkdir(parents=True,exist_ok=True)
    try:
        rec=[]
        for version,filename,rev,eff in SPECS:
            path=folder/filename
            if not path.is_file(): raise FileNotFoundError(f'Missing {path}')
            r=extract(path,version,rev,eff);rec.append(r)
        manifest=out/'04_9E_rulebook_evidence.jsonl'
        manifest.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rec),encoding='utf-8')
        report={'stage':'04-9E','status':'local_pdf_clauses_extracted_pending_coverage_and_index',
           'checked_at_utc':datetime.now(timezone.utc).isoformat(),
           'count':len(rec),'records':[{k:r[k] for k in ('document_id','revision_date','effective_date','pdf_sha256','page_start','page_end','text_sha256')} for r in rec],
           'checks':{'both_pdfs_parsed':True,'clauses_1_through_5_present':True,'unique_ids':len({r['document_id'] for r in rec})==len(rec)},
           'pending':['2025 official rulebook source and clauses','2026 initial/early revision and tournament-specific rulebooks','Review clause meaning and differences before RAG2 indexing','Match-by-match effective date verification','Verify original PDF download URLs']}
        p=reports/'04_9E_rulebook_evidence_report.json';p.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(f'[04-9E] status: {report["status"]}')
        for r in rec:print(f'[04-9E] {r["version"]}: clause {r["clause"]}, PDF pages {r["page_start"]}-{r["page_end"]}')
        print(f'[04-9E] manifest: {manifest.relative_to(ROOT)}')
        print(f'[04-9E] report: {p.relative_to(ROOT)}')
    except Exception as exc:
        print(f'[04-9E] FAILED: {type(exc).__name__}: {exc}')
        raise SystemExit(1)
if __name__=='__main__':main()
