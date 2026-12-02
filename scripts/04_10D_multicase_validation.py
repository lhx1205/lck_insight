#!/usr/bin/env python3
"""04-10D: multi-case verification of existing live 04-10C LangGraph runner.

Run from LCK_Insight root:
  python scripts/04_10D_multicase_validation.py --dry-run
  python scripts/04_10D_multicase_validation.py

Runs 4 live cases sequentially, restoring original 04-10C output files after
all cases. Do NOT run 04-10C simultaneously. Does not alter Chroma/03 CSV.
Uses GMS; reports per-case errors honestly instead of inventing pass results.
"""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / 'scripts/04_10C_langgraph_pipeline.py'
C_REPORT = ROOT / 'reports/04_10C_langgraph_report.json'
C_ANSWER = ROOT / 'data/processed/04_10C_langgraph_answer.json'
REPORT = ROOT / 'reports/04_10D_multicase_validation_report.json'
DETAIL = ROOT / 'data/processed/04_10D_multicase_results.json'

CASES = [
    dict(id='champion_only', question='아지르의 Q W E R 스킬을 공식 자료를 근거로 설명해 줘.', champion='Azir', kind='champion'),
    dict(id='cup_fearless', question='2025 LCK Cup에서 이전 세트에 선택된 챔피언은 다음 세트에 다시 선택할 수 있나요?', champion='Azir', kind='cup'),
    dict(id='exact_patch', question='26.14 패치에서 아지르 W 스킬에 어떤 변화가 있었나요? 26.14 공식 패치 근거만 사용해 줘.', champion='Azir', patch='26.14', kind='patch'),
    dict(id='early_2026_rule', question='2026년 3월 15일 LCK의 피어리스 적용을 2026년 7월과 9월 규정집으로 입증할 수 있나요?', champion='Azir', as_of='2026-03-15', kind='early'),
]


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.is_file() else None


def require(cond, message):
    if not cond:
        raise RuntimeError(message)


def evaluate(case, rep, ans):
    checks = {}
    checks['graph_live_nodes'] = rep.get('node_trace') == ['retrieve','generate']
    checks['question_matches'] = rep.get('question') == case['question'] and ans.get('question') == case['question']
    checks['unchanged_collections'] = rep.get('chroma_count_before') == rep.get('chroma_count_after') == [173,244]
    checks['citations_approved'] = bool(rep.get('checks',{}).get('unapproved_semantic_hits_not_used_as_evidence'))
    checks['structural_answer'] = ans.get('status') == 'structurally_grounded_pending_manual_semantic_review'
    checks['sources_match_used_ids'] = set(ans.get('used_evidence_ids',[])) == {s['evidence_id'] for s in ans.get('sources',[])}
    checks['quotes_and_ids_present'] = all(c.get('support_quote') and c.get('evidence_ids') for c in ans.get('claims',[]))
    claims = ans.get('claims',[])
    used = set(ans.get('used_evidence_ids',[]))
    selected_ids = set(rep.get('selected_document_ids',[]))
    # Explicit output-risk checks, not mere prompt compliance. Semantic review remains necessary.
    if case['kind'] == 'patch':
        exact = [s for s in ans.get('sources',[]) if s.get('document_id') == 'patch:26.14']
        checks['exact_patch_available'] = rep.get('exact_patch_chunk_count',0) > 0
        checks['patch_source_specificity'] = all(s.get('document_id') != 'patch:26.6' and s.get('document_id') != 'patch:25.14' for s in ans.get('sources',[]))
        # A successful answer may decline making claims, so don't demand the patch source be cited.
        checks['no_other_patch_claim_citations'] = not any(s.get('document_id','').startswith('patch:') and s['document_id'] != 'patch:26.14' for s in ans.get('sources',[]))
    if case['kind'] == 'early':
        checks['no_future_2026_regulations_used'] = not any(s.get('document_id','').startswith('lck_rulebook:2026-') for s in ans.get('sources',[]))
        # Presence of unrelated champion facts is not proof of 2026 competition rules.
        checks['early_rule_limit_noted'] = bool(ans.get('uncertainties'))
    if case['kind'] == 'cup':
        checks['no_future_rulebook_used'] = not any(s.get('document_id','').startswith('lck_rulebook:2026-') for s in ans.get('sources',[]))
        checks['cup_evidence_selected'] = 'fearless_lck_2025_intro' in selected_ids
    status = 'structural_pass_pending_manual_semantic_review' if all(checks.values()) else 'needs_review'
    return {'checks':checks,'status':status,'claim_count':len(claims),'uncertainty_count':len(ans.get('uncertainties',[])),
            'selected_document_ids':sorted(selected_ids),'sources':ans.get('sources',[]),'answer':ans.get('answer','')}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--case', choices=[c['id'] for c in CASES],help='Run one case, useful for debugging')
    args = ap.parse_args()
    require(SCRIPT.is_file(), f'Missing 04-10C script: {SCRIPT}')
    chosen = [c for c in CASES if not args.case or c['id']==args.case]
    require(chosen,'No test cases')
    if args.dry_run:
        print(f'[04-10D] DRY RUN: prepared={len(chosen)}; no GMS calls, no output changes')
        for case in chosen:
            print(f'[04-10D] case={case["id"]} champion={case["champion"]} kind={case["kind"]}')
        print('[04-10D] NOTE: current 04-10C requires a champion ID; rule-only case tests limitations with Azir context')
        return

    require(C_REPORT.is_file() and C_ANSWER.is_file(), 'Execute 04-10C once first; original output required for safe restoration')
    before_hashes = {'04_10C_report':digest(C_REPORT),'04_10C_answer':digest(C_ANSWER)}
    rag1 = ROOT/'data/chroma'; require(rag1.is_dir(),'Missing Chroma path')
    cls = ROOT/'data/processed/fearless_rules_03_4.csv'
    csv_before = digest(cls)
    results = []
    # C script has fixed output paths. Preserve them with snapshots and restore even if test fails.
    with tempfile.TemporaryDirectory(prefix='lck_0410d_') as tmp:
        backup_report = Path(tmp)/'report.json'
        backup_answer = Path(tmp)/'answer.json'
        shutil.copy2(C_REPORT,backup_report)
        shutil.copy2(C_ANSWER,backup_answer)
        try:
            for case in chosen:
                cmd = [sys.executable,str(SCRIPT),'--question',case['question'],'--champion',case['champion']]
                if case.get('as_of'): cmd += ['--as-of',case['as_of']]
                if case.get('patch'): cmd += ['--patch-version',case['patch']]
                print(f'[04-10D] RUN {case["id"]}',flush=True)
                proc = subprocess.run(cmd,cwd=str(ROOT),text=True,encoding='utf-8',errors='replace',capture_output=True)
                item = {'case_id':case['id'],'question':case['question'],'champion_id':case['champion'],
                        'as_of':case.get('as_of'),'patch_version':case.get('patch'),'exit_code':proc.returncode,
                        'stdout_tail':proc.stdout[-2200:], 'stderr_tail':proc.stderr[-1800:]}
                if proc.returncode == 0:
                    try:
                        rep = json.loads(C_REPORT.read_text(encoding='utf-8'))
                        ans = json.loads(C_ANSWER.read_text(encoding='utf-8'))
                        item.update(evaluate(case,rep,ans))
                    except Exception as exc:
                        item.update({'status':'result_validation_error','error':str(exc)})
                else:
                    item.update({'status':'execution_failed','error':proc.stderr[-500:]})
                results.append(item)
                print(f'[04-10D] {case["id"]}: {item["status"]}',flush=True)
        finally:
            shutil.copy2(backup_report,C_REPORT)
            shutil.copy2(backup_answer,C_ANSWER)

    after_hashes = {'04_10C_report':digest(C_REPORT),'04_10C_answer':digest(C_ANSWER)}
    require(before_hashes==after_hashes,'04-10C output restore verification failed')
    require(csv_before==digest(cls),'03_4 classification CSV changed')
    report = {'stage':'04-10D','checked_at_utc':datetime.now(timezone.utc).isoformat(),
              'status':'all_structural_pass_pending_manual_semantic_review' if all(r['status']=='structural_pass_pending_manual_semantic_review' for r in results) else 'needs_followup',
              'case_count':len(results),
              'passed':sum(r['status']=='structural_pass_pending_manual_semantic_review' for r in results),
              'failed_or_needs_review':sum(r['status']!='structural_pass_pending_manual_semantic_review' for r in results),
              'cases':[{'case_id':r['case_id'],'status':r['status'],'checks':r.get('checks',{}),'claim_count':r.get('claim_count'),
                        'uncertainty_count':r.get('uncertainty_count')} for r in results],
              'checks':{'04_10C_outputs_restored':True,'03_4_csv_unchanged':True,'no_chroma_write_operations_requested':True},
              'limitations':['The underlying 04-10C runner requires champion ID even for rule-only queries.',
                             'A claim with a valid quotation is not automatically semantically supported.',
                             '2025 amended notice not indexed; early 2026 competition rules not independently verified.',
                             'This is a test harness, not proof that the application handles every user intent.',
                             'Runner 04-10C uses fixed output paths; do not run it simultaneously with this audit.']}
    REPORT.parent.mkdir(parents=True,exist_ok=True)
    DETAIL.parent.mkdir(parents=True,exist_ok=True)
    DETAIL.write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[04-10D] summary: {report["passed"]}/{report["case_count"]} structural pass; status={report["status"]}')
    print('[04-10D] 04-10C output files restored; 03_4 CSV unchanged')
    print('[04-10D] report: reports/04_10D_multicase_validation_report.json')
    print('[04-10D] details: data/processed/04_10D_multicase_results.json')

if __name__=='__main__':
    try:
        main()
    except Exception as e:
        print(f'[04-10D] FAILED: {type(e).__name__}: {e}',file=sys.stderr)
        sys.exit(1)
