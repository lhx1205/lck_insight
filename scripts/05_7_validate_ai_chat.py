"""Offline UI structure and safe output tests. No GMS, CSV or Chroma reads/writes."""
import ast
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
app_path = ROOT / 'app.py'
chat_path = ROOT / 'ui/ai_chat.py'
runner_path = ROOT / 'scripts/05_6F_live_grounded_graph.py'
checks = {}
checks['files_present'] = all(p.is_file() for p in (app_path, chat_path, runner_path))
for p in (app_path, chat_path):
    if p.exists():
        ast.parse(p.read_text(encoding='utf-8'), filename=str(p))
checks['python_syntax'] = True
app = app_path.read_text(encoding='utf-8')
chat = chat_path.read_text(encoding='utf-8')
checks['route_wired'] = 'from ui.ai_chat import render' in app and 'render(ROOT)' in app
checks['chat_widgets'] = all(x in chat for x in ('st.chat_input(', 'st.chat_message(', 'st.expander('))
checks['uses_existing_graph'] = '05_6F_live_grounded_graph.py' in chat and 'create_graph' in chat
checks['no_subprocess'] = 'import subprocess' not in chat and 'subprocess.run(' not in chat
checks['no_source_writes'] = all(x not in chat for x in ('to_csv(', '.upsert(', '.delete_collection(', 'write_text('))
checks['session_scoped_history'] = "'chat_histories'" in chat and "'__general__'" in chat
checks['safe_error_display'] = 'except Exception:' in chat and 'str(exc)' not in chat
checks['snapshot_filters'] = "'filters': snapshot" in chat
checks['no_unapproved_source_fallback'] = "answer.get('sources') or []" in chat
try:
    import streamlit
    spec = importlib.util.spec_from_file_location('lck_05_7_ui_test', chat_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    checks['history_key_partition'] = (mod.history_key(None)=='__general__' and mod.history_key('champion:Azir')=='champion:Azir')
    title,url,label = mod.safe_source({'source_kind':'official_source_based_project_summary','title':'test','source_url':'https://example.com'})
    checks['project_summary_labeled'] = '프로젝트 요약' in label and url=='https://example.com'
except ImportError:
    checks['history_key_partition'] = None
    checks['project_summary_labeled'] = None
passed = sum(v is True for v in checks.values())
total = sum(v is not None for v in checks.values())
report = {'stage':'05-7', 'status':'offline_checks_pass' if passed==total else 'offline_checks_failed',
          'checked_at_utc':datetime.now(timezone.utc).isoformat(), 'passed':passed, 'total':total,
          'checks':checks, 'pending':['Streamlit browser interaction','Real GMS chat call','Champion-specific RAG and mixed-intent integration'],
          'writes':['reports/05_7_ai_chat_validation.json']}
out = ROOT/'reports/05_7_ai_chat_validation.json'
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(f'[05-7] offline_ui_checks: {passed}/{total}')
print('[05-7] report: reports/05_7_ai_chat_validation.json')
if passed != total:
    raise SystemExit(1)
