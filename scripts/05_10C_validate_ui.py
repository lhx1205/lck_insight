"""05-10C read-only display regression checks. No app run or source data modifications."""
from pathlib import Path
import ast,json
root=Path(__file__).resolve().parent.parent
files={name:root/name for name in ('app.py','ui/player_analysis.py','ui/fearless_insight.py','ui/ai_chat.py')}
checks={}
for name,path in files.items():
    checks[f'{name}:exists']=path.is_file()
    try: ast.parse(path.read_text(encoding='utf-8')); checks[f'{name}:syntax']=True
    except (SyntaxError,OSError): checks[f'{name}:syntax']=False
text={k:p.read_text(encoding='utf-8') if p.is_file() else '' for k,p in files.items()}
checks['navigation_queue_preserved']='lck_pending_menu' in text['app.py']
checks['search_menu_preserved']='챔피언 조건 탐색' in text['app.py']
checks['player_id_hidden']='format_func=lambda pid:labels.get(pid,str(pid))' in text['ui/player_analysis.py']
checks['insight_number_format']='column_config' in text['ui/fearless_insight.py'] and "format='%.1f%%'" in text['ui/fearless_insight.py']
checks['chat_catalog_preserved']='load_champion_catalog' in text['ui/ai_chat.py']
checks['chat_history_preserved']='chat_histories' in text['ui/ai_chat.py']
checks['status_explanation']='공식 자료 인용 구조 확인' in text['ui/ai_chat.py']
checks['citation_ui_preserved']='실제 사용된 출처' in text['ui/ai_chat.py']
passed=sum(checks.values()); status='offline_pass_runtime_pending' if passed==len(checks) else 'offline_fail'
report={'stage':'05-10C','status':status,'passed':passed,'total':len(checks),'checks':checks,'not_checked':['Streamlit actual rendering','GMS result semantics','All filtering combinations','Git ignored/tracked security status'],'writes':['reports/05_10C_ui_validation.json']}
output=root/'reports/05_10C_ui_validation.json';output.parent.mkdir(exist_ok=True);output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(f'[05-10C] offline_checks: {passed}/{len(checks)}')
print('[05-10C] report: reports/05_10C_ui_validation.json')
raise SystemExit(0 if passed==len(checks) else 1)
