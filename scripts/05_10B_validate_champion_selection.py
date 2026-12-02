from pathlib import Path
import ast, importlib.util, json
ROOT = Path(__file__).resolve().parent.parent
ui = ROOT / 'ui/ai_chat.py'
checks = {}
checks['file_exists'] = ui.is_file()
code = ui.read_text(encoding='utf-8') if ui.is_file() else ''
try:
    ast.parse(code)
    checks['syntax'] = True
except SyntaxError:
    checks['syntax'] = False
for key, token in {
    'catalog_from_existing_manifest': '04_4_official_manifest.jsonl',
    'direct_selectbox': "st.selectbox('질문할 챔피언 직접 선택'",
    'selected_id_sync': "st.session_state['selected_item_id'] = selected",
    'history_separated': "histories.setdefault(key, [])",
    'selection_mismatch_guard': 'champion_selection_mismatch',
    'existing_champion_rag': 'run_champion_query(root, question, key)',
    'existing_general_rag': 'run_query(root, question, as_of, patch)',
    'source_display': 'safe_source(s)',
    'no_subprocess': not any(isinstance(n, (ast.Import, ast.ImportFrom)) and ('subprocess' in ast.unparse(n)) for n in ast.walk(ast.parse(code))),
}.items():
    checks[key] = token in code if key != 'no_subprocess' else token
report={'stage':'05-10B','passed':sum(checks.values()),'total':len(checks),'checks':checks,'limitations':['오프라인 코드 검사만 수행','실제 Streamlit 전환, RAG 응답 및 173개 메타데이터는 로컬 실행 확인 필요']}
p=ROOT/'reports/05_10B_champion_selection_validation.json'
p.parent.mkdir(exist_ok=True)
p.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(f"[05-10B] offline_checks: {report['passed']}/{report['total']}")
print('[05-10B] report: reports/05_10B_champion_selection_validation.json')
raise SystemExit(0 if report['passed']==report['total'] else 1)
