"""05-10A read-only selected champion evidence check. Run from repository root."""
import argparse
import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--champion', default='Ahri')
    args = ap.parse_args()
    f = ROOT / 'ui/fearless_insight.py'
    ast.parse(f.read_text(encoding='utf-8'))
    from chromadb import PersistentClient
    col = PersistentClient(path=str(ROOT / 'data/chroma')).get_collection('lck_official_docs')
    before = col.count()
    hit = col.get(where={'$and': [{'document_type': 'champion_detail'}, {'champion_id': args.champion}]}, include=['metadatas','documents'])
    expected = f'champion_detail:{args.champion}'
    rows = [{'chunk_id': cid, 'document_id': md.get('document_id'), 'champion_id': md.get('champion_id'), 'has_text': bool(body)} for cid,md,body in zip(hit['ids'],hit['metadatas'],hit['documents'])]
    ok = bool(rows) and all(r['document_id'] == expected and r['champion_id'] == args.champion and r['has_text'] for r in rows) and before == col.count()
    report = {'stage':'05-10A-evidence-check','champion_id':args.champion,'expected_document_id':expected,'matching':ok,'results':rows,'chroma_count_before_after':[before,col.count()], 'notes':'Read-only check; no GMS and no semantic review.'}
    path = ROOT / 'reports/05_10A_evidence_check.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f"[05-10A] {args.champion} evidence {'PASS' if ok else 'FAIL'}: {len(rows)} chunk(s)")
    print('[05-10A] report: reports/05_10A_evidence_check.json')
    raise SystemExit(0 if ok else 1)

if __name__ == '__main__':
    main()
