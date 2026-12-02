#!/usr/bin/env python3
"""05-1: read-only project inventory. Run from LCK_Insight root.

Writes only reports/05_1_project_audit.json; never reads secret contents,
modifies CSV/Chroma, or invokes GMS.
"""
import csv
import importlib.metadata as metadata
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPORT = ROOT / 'reports' / '05_1_project_audit.json'

REQUIRED = [
    'docs/REQUIREMENTS.md', 'docs/RAG_DESIGN.md', 'docs/DATA_SOURCES.md',
    'README.md',
    'scripts/04_10A_connect_prompt_retrieval.py',
    'scripts/04_10B_generate_grounded_answer.py',
    'scripts/04_10C_langgraph_pipeline.py',
    'scripts/04_5_select_official_documents.py',
    'data/processed/04_4_official_manifest.jsonl',
    'data/processed/04_4_official_documents.jsonl',
]
PACKAGES = ['streamlit', 'pandas', 'langchain', 'langgraph', 'langchain-core',
            'langchain-openai', 'langchain-chroma', 'chromadb', 'openai',
            'python-dotenv']
EXPECTED = {'streamlit': '1.62.0'}


def rel(path):
    return path.relative_to(ROOT).as_posix()


def inventory_csv(base):
    rows = []
    if not base.exists():
        return rows
    for file in sorted(base.rglob('*.csv')):
        if not file.is_file():
            continue
        try:
            with file.open('r', encoding='utf-8-sig', newline='') as f:
                reader = csv.reader(f)
                columns = next(reader, [])
            rows.append({'path': rel(file), 'bytes': file.stat().st_size,
                         'column_count': len(columns), 'columns': columns[:200]})
        except (OSError, UnicodeError, csv.Error) as exc:
            rows.append({'path': rel(file), 'read_error_type': type(exc).__name__})
    return rows


def main():
    if ROOT.name != 'LCK_Insight':
        print('[05-1] WARNING: expected root named LCK_Insight; detected', ROOT.name)
    files = {name: (ROOT / name).is_file() for name in REQUIRED}
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = None
    csv_files = inventory_csv(ROOT / 'data' / 'processed')
    chroma = ROOT / 'data' / 'chroma'
    dotenv = ROOT / '.env'
    gitignore = ROOT / '.gitignore'
    ignore_content = gitignore.read_text(encoding='utf-8', errors='replace') if gitignore.is_file() else ''
    ignored_env = any(line.strip().split('#', 1)[0].strip() in {'.env', '.env*', '**/.env'}
                      for line in ignore_content.splitlines())
    report = {
        'stage': '05-1', 'status': 'inventory_only_pending_user_review',
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'root': str(ROOT), 'python': sys.version.split()[0],
        'required_files': files, 'missing_files': [key for key, ok in files.items() if not ok],
        'package_versions': versions,
        'expected_version_mismatches': {p: {'expected': v, 'installed': versions[p]}
                                        for p, v in EXPECTED.items() if versions[p] != v},
        'processed_csv_files': csv_files, 'processed_csv_count': len(csv_files),
        'chroma_directory_exists': chroma.is_dir(),
        'chroma_file_count': sum(1 for p in chroma.rglob('*') if p.is_file()) if chroma.is_dir() else 0,
        'env_file_exists': dotenv.is_file(), 'gitignore_exists': gitignore.is_file(),
        'gitignore_env_rule_detected': ignored_env,
        'checks_not_performed': ['Chroma collection counts/dimensions', 'CSV row-level validation',
                                 'GMS API calls', 'LangGraph execution', 'git tracked-file inspection'],
        'writes': ['reports/05_1_project_audit.json'],
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('[05-1] Inventory saved:', rel(REPORT))
    print('[05-1] Required files:', sum(files.values()), '/', len(files))
    print('[05-1] Missing:', ', '.join(report['missing_files']) or 'none')
    print('[05-1] Processed CSV files:', len(csv_files))
    print('[05-1] Chroma directory:', chroma.is_dir())
    print('[05-1] Streamlit:', versions['streamlit'] or 'not installed')
    print('[05-1] .env exists:', dotenv.is_file(), '| .gitignore .env rule:', ignored_env)
    print('[05-1] No source data, Chroma records or API keys modified/read')


if __name__ == '__main__':
    main()
