#!/usr/bin/env python3
"""05-6D: read-only inventory of rule / patch evidence for generic questions.

Run at LCK_Insight root:
  python scripts/05_6D_evidence_audit.py

This is NOT Prompt2 approval or semantic verification. Never changes Chroma,
CSV, source documents or earlier reports. Writes one new report only.
"""
from __future__ import annotations
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'reports/05_6D_evidence_audit.json'
FIELDS = ('document_id','document_type','title','source','source_url','source_kind','scope',
          'competition','event','year','stage','effective_date','published_date','historical',
          'applicability','patch_version','champion_id','source_file','source_page')


def main():
    from chromadb import PersistentClient
    chroma = ROOT/'data/chroma'
    if not chroma.is_dir():
        raise RuntimeError('Missing data/chroma; no report was written')
    col = PersistentClient(path=str(chroma)).get_collection('lck_official_docs')
    before = col.count()
    manifest_path = ROOT/'data/processed/04_4_official_manifest.jsonl'
    if not manifest_path.is_file():
        raise RuntimeError('Missing manifest; no report was written')
    manifest = [json.loads(s) for s in manifest_path.read_text(encoding='utf-8-sig').splitlines() if s.strip()]
    candidates = [x for x in manifest if x.get('document_type') in ('fearless_summary','patch_note')]
    checks = []
    for record in candidates:
        docid = record['document_id']
        found = col.get(where={'document_id':docid}, include=['metadatas'])
        metas = found.get('metadatas') or []
        example = [{k:md.get(k) for k in FIELDS if md.get(k) is not None} for md in metas[:3] if md]
        kinds = dict(Counter(str((md or {}).get('document_type','<missing>')) for md in metas))
        checks.append({'document_id':docid,'candidate_type':record.get('document_type'),
                       'source_url':record.get('source_url'), 'indexed_chunks':len(found['ids']),
                       'indexed_document_types':kinds,'metadata_samples':example})
    # Rulebook evidence may be indexed separately from the 212-document original manifest.
    all_data = col.get(include=['metadatas'])
    inventory = Counter(str((m or {}).get('document_type','<missing>')) for m in all_data['metadatas'])
    rule_evidence = []
    for rid, md in zip(all_data['ids'], all_data['metadatas']):
        md = md or {}
        if md.get('document_type') == 'rulebook_evidence':
            rule_evidence.append({'chunk_id':rid, **{k:md.get(k) for k in FIELDS if md.get(k) is not None}})
    after = col.count()
    if before != after:
        raise RuntimeError('Chroma count changed during inspection; report not written')
    report = {'stage':'05-6D-evidence-audit','status':'inventory_only_not_approved',
              'checked_at_utc':datetime.now(timezone.utc).isoformat(),
              'rag2_count_before_after':[before,after],
              'rag2_document_type_counts':dict(inventory),
              'candidate_documents_inspected':len(checks),
              'candidate_documents_with_chunks':sum(x['indexed_chunks']>0 for x in checks),
              'candidate_document_index_checks':checks,
              'rulebook_evidence_chunks':rule_evidence,
              'warnings':['This is metadata inventory, NOT Prompt2 document approval.',
                          'Metadata dates do not independently prove match-level applicability.',
                          'Do not treat official-source-based project summaries as official rulebook text.',
                          'Exact patch metadata is not proof that a given LCK match used that patch.'],
              'reads_only':['04_4 official manifest','Chroma lck_official_docs'],
              'writes':['reports/05_6D_evidence_audit.json']}
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('[05-6D] inventory_only_not_approved')
    print(f'[05-6D] RAG2 unchanged: {before} -> {after}')
    print(f'[05-6D] original rule/patch candidates: {len(checks)}; indexed: {report["candidate_documents_with_chunks"]}')
    print(f'[05-6D] additional rulebook evidence chunks: {len(rule_evidence)}')
    print('[05-6D] report: reports/05_6D_evidence_audit.json')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit(f'[05-6D] FAILED: {type(exc).__name__}: {str(exc)[:200]}') from None
