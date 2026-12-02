from __future__ import annotations
import argparse, hashlib, json, re
from datetime import datetime, timezone
from pathlib import Path

FILES = [
    ('2025_general_initial', '[2025] LCK 공식 규정집_20241216.docx', '2024-12-16', '2025-01-15', 'general'),
    ('2025_general_march', '[2025] LCK 공식 규정집_Clean_20250303.pdf', '2025-03-03', '2025-04-02', 'general'),
    ('2025_tournament_initial', '[2025] LCK 대회별 규정집_20241216 (1).docx', '2024-12-16', None, 'tournament'),
]
PATTERN = re.compile(r'피어리스|Fearless\s*Draft|토너먼트 드래프트|7\.7\.1\.2', re.I)

def read_docx(path):
    from docx import Document
    doc=Document(path)
    out=[]
    for i,p in enumerate(doc.paragraphs,1):
        s=p.text.strip()
        if s: out.append({'location':f'paragraph:{i}', 'text':s})
    for ti,t in enumerate(doc.tables,1):
        for ri,row in enumerate(t.rows,1):
            s=' | '.join(c.text.strip() for c in row.cells)
            if s.strip(' |'): out.append({'location':f'table:{ti}:row:{ri}','text':s})
    return out

def read_pdf(path):
    import fitz
    doc=fitz.open(path)
    return [{'location':f'pdf_page:{i+1}', 'text':p.get_text('text')} for i,p in enumerate(doc)]

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--root',default='.')
    ap.add_argument('--source-dir',default='data/raw/riot_rulebooks')
    args=ap.parse_args()
    root=Path(args.root).resolve(); src=root/args.source_dir
    processed=root/'data/processed'; reports=root/'reports'; processed.mkdir(parents=True,exist_ok=True);reports.mkdir(parents=True,exist_ok=True)
    records=[]; missing=[]
    for rid,name,revised,effective,category in FILES:
        p=src/name
        if not p.is_file(): missing.append(str(p.relative_to(root)));continue
        raw=p.read_bytes(); segments=read_pdf(p) if p.suffix.lower()=='.pdf' else read_docx(p)
        evidence=[]
        for seg in segments:
            lines=seg['text'].splitlines()
            matched=[x.strip() for x in lines if PATTERN.search(x)]
            if matched:
                evidence.append({'location':seg['location'],'matching_lines':matched[:20], 'context_excerpt':seg['text'][:1600]})
        records.append({'id':rid,'filename':name,'category':category,'revision_date':revised,'effective_date':effective,
          'effective_date_status':'document_verified' if effective else 'not_verified',
          'sha256':hashlib.sha256(raw).hexdigest(),'source_origin':'user_supplied_local_copy',
          'match_count':sum(len(x['matching_lines']) for x in evidence),'evidence':evidence,
          'verification_scope':'local_text_only; not retroactive application; not indexed'})
    out=processed/'04_9F_2025_rulebook_evidence.jsonl'; rep=reports/'04_9F_2025_rulebook_report.json'
    if missing:
        print('[04-9F] missing files:');[print(' - '+x) for x in missing]
        raise SystemExit('Copy all three original files into '+str(src)+' (preserve original filenames). No outputs written.')
    out.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records),encoding='utf-8')
    report={'status':'local_evidence_extracted_pending_revision_comparison_and_index','documents':len(records),'evidence_hits':sum(r['match_count'] for r in records),
       'no_chromadb_writes':True,'existing_03_4_classifications_unchanged':True,
       'pending':['2025 regular season amended effective tournament rules','2026 early rulebook versions', 'official source URL per historical file', 'match-level effective rule application'],
       'manifest':str(out.relative_to(root))}
    rep.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f"[04-9F] status: {report['status']}")
    print(f"[04-9F] documents: {len(records)}, matching lines: {report['evidence_hits']}")
    print(f"[04-9F] evidence: {out.relative_to(root)}")
    print(f"[04-9F] report: {rep.relative_to(root)}")
if __name__=='__main__': main()
