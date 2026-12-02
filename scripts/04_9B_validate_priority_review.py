from pathlib import Path
import csv
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / 'data/processed/04_4_official_documents.jsonl'
REVIEW = ROOT / 'data/processed/04_9B_priority_patch_reviewed.csv'
OUT = ROOT / 'reports/04_9B_review_validation_report.json'


def read_docs(path):
    with path.open(encoding='utf-8') as f:
        return {d['document_id']: d for line in f if (d := json.loads(line))}


def main():
    docs = read_docs(DOCS)
    with REVIEW.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    failures = []
    checked = set()
    approved = 0
    held = 0
    for row in rows:
        cid = row['candidate_id']
        if cid in checked:
            failures.append(f'duplicate candidate: {cid}')
        checked.add(cid)
        doc = docs.get(row['document_id'])
        if doc is None:
            failures.append(f'missing document: {cid}')
            continue
        if doc.get('content_hash') != row['document_content_hash']:
            failures.append(f'hash mismatch: {cid}')
            continue
        try:
            start = int(row['heading_line'])
            end = int(row['reviewer_confirmed_end_line'])
        except (ValueError, TypeError):
            failures.append(f'invalid line numbers: {cid}')
            continue
        lines = doc['content'].splitlines()
        if not (1 <= start <= end <= len(lines)):
            failures.append(f'out of range: {cid}')
            continue
        if lines[start-1].strip() != row['champion_name_ko'].strip():
            failures.append(f'heading mismatch: {cid}')
        if end < len(lines) and lines[end].strip() == row['champion_name_ko'].strip():
            failures.append(f'suspicious next heading: {cid}')
        status = row['reviewer_decision']
        mode = row['verified_game_mode']
        if status == 'approved':
            approved += 1
            if mode != 'summoners_rift':
                failures.append(f'approved non-SR: {cid}')
        else:
            held += 1
    report = {
        'stage': '04-9B',
        'status': 'local_review_validated_not_indexed' if not failures else 'failed',
        'total': len(rows), 'approved_local': approved, 'held': held,
        'failures': failures,
        'limitations': [
            'Manual local text review and fixed game-mode classifications are not independently verified by this script.',
            'Source URL reachability and LCK match patch applicability remain unverified.',
            'No ChromaDB modification is performed.'
        ]
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f"[04-9B] status: {report['status']}")
    print(f"[04-9B] total: {len(rows)}, approved_local: {approved}, held: {held}, errors: {len(failures)}")
    print(f'[04-9B] report: {OUT.relative_to(ROOT)}')
    return 1 if failures else 0


if __name__ == '__main__':
    sys.exit(main())
