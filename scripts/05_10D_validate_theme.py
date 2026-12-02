"""05-10D theme-only regression checks. Does not run app or touch source data."""
from pathlib import Path
import ast
import json
import tomllib

root = Path(__file__).resolve().parent.parent
base = root / 'app.py'
config = root / '.streamlit' / 'config.toml'
checks = {}
checks['app_exists'] = base.is_file()
checks['config_exists'] = config.is_file()
source = base.read_text(encoding='utf-8') if base.is_file() else ''
try:
    ast.parse(source)
    checks['app_syntax'] = True
except SyntaxError:
    checks['app_syntax'] = False
try:
    theme = tomllib.loads(config.read_text(encoding='utf-8'))['theme']
    checks['theme_toml_valid'] = True
except (OSError, KeyError, ValueError):
    theme = {}
    checks['theme_toml_valid'] = False
checks['dark_base'] = theme.get('base') == 'dark'
checks['gold_primary'] = theme.get('primaryColor') == '#D9B66B'
checks['sidebar_navigation'] = 'key="lck_main_menu"' in source and 'options=list(PAGES)' in source
checks['queue_navigation'] = "st.session_state.pop('lck_pending_menu', None)" in source
checks['all_six_menus'] = all(name in source for name in ('선수 분석','팀 분석','챔피언·피어리스','챔피언 조건 탐색','Fearless Champion Insight','AI 질문·답변'))
checks['all_six_modules'] = all(name in source for name in ('ui.player_analysis','ui.team_analysis','ui.champion_fearless','ui.champion_search','ui.fearless_insight','ui.ai_chat'))
checks['session_state'] = all(name in source for name in ('chat_histories','selected_item_id','selected_player_id','selected_team_id'))
checks['source_disclaimer'] = 'Oracle' in source and 'Riot Games' in source
checks['metric_css'] = '[data-testid="stMetric"]' in source
checks['mobile_css'] = '@media (max-width: 700px)' in source
checks['no_data_or_api_calls'] = 'chromadb' not in source and 'ChatOpenAI' not in source
passed = sum(checks.values())
report = {'stage':'05-10D', 'status':'offline_pass_runtime_pending' if passed == len(checks) else 'offline_fail', 'passed':passed,'total':len(checks),'checks':checks,'not_checked':['Streamlit browser rendering','Responsive layout at actual window widths','Regression of interactive filters and chat','Other custom CSS conflicts'], 'writes':['reports/05_10D_theme_validation.json']}
output = root / 'reports' / '05_10D_theme_validation.json'
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
print(f'[05-10D] offline_checks: {passed}/{len(checks)}')
print('[05-10D] report: reports/05_10D_theme_validation.json')
raise SystemExit(0 if passed==len(checks) else 1)
