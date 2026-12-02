#!/usr/bin/env python3
"""05-6 preparation audit: read-only, no GMS calls or secret reads.

Run from LCK_Insight root: python scripts/05_6_preflight.py
Only writes reports/05_6_preflight.json.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / 'data' / 'processed'
SCRIPTS = ROOT / 'scripts'


def sample_jsonl(path: Path, limit: int = 20000):
    fields = set()
    kinds = Counter()
    scopes = Counter()
    rows = 0
    errors = []
    with path.open(encoding='utf-8-sig') as handle:
        for idx, line in enumerate(handle, 1):
            if not line.strip():
                continue
            if rows >= limit:
                errors.append('Inspection capped at 20,000 rows')
                break
            try:
                obj = json.loads(line)
                if not isinstance(obj, dict):
                    raise ValueError('Row is not an object')
            except (ValueError, json.JSONDecodeError) as exc:
                errors.append(f'Invalid JSON at line {idx}: {type(exc).__name__}')
                continue
            rows += 1
            fields.update(obj.keys())
            kinds[str(obj.get('document_type', obj.get('type', '<unset>')))[:80]] += 1
            scopes[str(obj.get('scope', '<unset>'))[:80]] += 1
    return {'rows_sampled': rows, 'fields': sorted(fields), 'document_types': dict(kinds),
            'scopes': dict(scopes), 'errors': errors}


def main():
    required = [
        'scripts/04_5_select_official_documents.py',
        'scripts/04_10A_connect_prompt_retrieval.py',
        'scripts/04_10B_generate_grounded_answer.py',
        'scripts/04_10C_langgraph_pipeline.py',
        'data/processed/04_4_official_manifest.jsonl',
        'data/processed/04_4_official_documents.jsonl',
        'data/processed/lck_players_clean.csv',
        'data/processed/lck_teams_clean.csv',
    ]
    file_exists = {name: (ROOT / name).is_file() for name in required}
    report = {
        'stage': '05-6 preflight',
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'status': 'preflight_only_no_runtime_rag_validation',
        'files_present': file_exists,
        'missing_files': [name for name, exists in file_exists.items() if not exists],
        'manifest': None,
        'documents': None,
        'chroma': {'directory_exists': (ROOT / 'data/chroma').is_dir(),
                   'collections': {}, 'error_type': None},
        'security': {'api_called': False, 'env_file_read': False, 'chroma_write_requested': False,
                     'csv_modified': False},
        'limitations': ['No Prompt1/Prompt2/Prompt3 execution',
                        'No semantic correctness or tournament applicability validation',
                        'No Chat UI changes'],
    }
    for title, filename in [('manifest', '04_4_official_manifest.jsonl'),
                            ('documents', '04_4_official_documents.jsonl')]:
        path = PROCESSED / filename
        if path.is_file():
            try:
                report[title] = sample_jsonl(path)
            except (OSError, UnicodeError) as exc:
                report[title] = {'error_type': type(exc).__name__}
    if report['chroma']['directory_exists']:
        try:
            import chromadb
            client = chromadb.PersistentClient(path=str(ROOT / 'data/chroma'))
            for name in ('lck_champion_meta', 'lck_official_docs'):
                try:
                    col = client.get_collection(name)
                    metadata = col.metadata or {}
                    report['chroma']['collections'][name] = {
                        'count': col.count(),
                        'embedding_model': metadata.get('embedding_model'),
                        'embedding_dimension': metadata.get('embedding_dimension'),
                    }
                except Exception as exc:
                    report['chroma']['collections'][name] = {'error_type': type(exc).__name__}
        except Exception as exc:
            report['chroma']['error_type'] = type(exc).__name__
    out = ROOT / 'reports/05_6_preflight.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('[05-6] File inventory:', sum(file_exists.values()), '/', len(required))
    print('[05-6] Missing:', ', '.join(report['missing_files']) or 'none')
    for title in ('manifest', 'documents'):
        detail = report[title] or {}
        print(f'[05-6] {title}: sampled={detail.get("rows_sampled", "N/A")}; types={detail.get("document_types", {})}')
    for name, detail in report['chroma']['collections'].items():
        print(f'[05-6] {name}: {detail.get("count", "N/A")}')
    print('[05-6] Preflight only; no GMS requests or Chroma writes')
    print('[05-6] Report: reports/05_6_preflight.json')
    if report['missing_files'] or report['chroma']['error_type'] or any('error_type' in x for x in report['chroma']['collections'].values()):
        return 1
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:
        print(f'[05-6] FAILED: {type(exc).__name__}: {exc}', file=sys.stderr)
        sys.exit(1)
