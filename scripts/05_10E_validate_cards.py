from pathlib import Path
import ast
import json

root = Path(__file__).resolve().parents[1]
app = (root / 'app.py').read_text(encoding='utf-8')
checks = {
    'python_syntax': True,
    'all_six_menus': all(item in app for item in ('선수 분석','팀 분석','챔피언·피어리스','챔피언 조건 탐색','Fearless Champion Insight','AI 질문·답변')),
    'navigation_preserved': "lck_pending_menu" in app,
    'card_equal_height': 'height: 124px' in app,
    'card_full_width': 'width: 100%; height: 124px' in app,
    'metric_wrapping': 'white-space: normal !important' in app,
    'metric_font_scaling': 'font-size: clamp(' in app,
    'top_padding': 'padding-top: 3.2rem' in app,
    'dark_theme': '#0B1424' in app,
    'gold_theme': '#D9B66B' in app,
}
try:
    ast.parse(app)
except SyntaxError:
    checks['python_syntax'] = False
report={'stage':'05-10E','checks':checks,'passed':sum(checks.values()),'total':len(checks),'status':'offline_pass_runtime_pending' if all(checks.values()) else 'offline_fail','not_checked':['실제 카드 표시','여러 화면 폭의 줄바꿈','다른 화면과의 상호작용']}
out=root/'reports/05_10E_card_validation.json'
out.parent.mkdir(exist_ok=True)
out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(f"[05-10E] offline_checks: {report['passed']}/{report['total']}")
print(f'[05-10E] report: {out.relative_to(root)}')
