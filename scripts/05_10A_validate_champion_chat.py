"""05-10A read-only champion RAG chat integration smoke validation."""
import ast
import json
from pathlib import Path
from datetime import datetime, timezone
ROOT=Path(__file__).resolve().parents[1]

def main():
    p=ROOT/'ui/ai_chat.py'
    src=p.read_text(encoding='utf-8')
    ast.parse(src)
    required=[ROOT/'app.py', ROOT/'ui/fearless_insight.py', ROOT/'scripts/04_10B_generate_grounded_answer.py']
    checks={
       'existing_files':all(x.is_file() for x in required),
       'selected_champion_handler':'def run_champion_query(' in src,
       'selected_route_wired':"run_champion_query(root, question, key) if key != '__general__'" in src,
       'general_route_preserved':'else run_query(root, question, as_of, patch)' in src,
       'existing_insight_reused':'from ui.fearless_insight import explain' in src,
       'mixed_intent_refusal':'unsupported_mixed_intent' in src,
       'per_champion_history':"key = item_key if scope == '선택 챔피언' else '__general__'" in src,
       'safe_error_handling':'except Exception:' in src,
       'no_subprocess':not any(isinstance(n,ast.Import) and any(x.name=='subprocess' for x in n.names) for n in ast.walk(ast.parse(src))),
    }
    passed=sum(checks.values()); total=len(checks)
    report={'stage':'05-10A','status':'offline_pass_live_pending' if passed==total else 'offline_fail',
            'checked_at_utc':datetime.now(timezone.utc).isoformat(), 'passed':passed,'total':total,'checks':checks,
            'pending':['실제 ChromaDB 챔피언 근거 확인','GMS Prompt3 실호출','아리→아지르→아리 기록 복원','문장 의미 검증']}
    dest=ROOT/'reports/05_10A_champion_chat_validation.json';dest.parent.mkdir(exist_ok=True,parents=True)
    dest.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[05-10A] offline_checks: {passed}/{total}')
    print('[05-10A] report: reports/05_10A_champion_chat_validation.json')
    raise SystemExit(0 if passed==total else 1)
if __name__=='__main__': main()
