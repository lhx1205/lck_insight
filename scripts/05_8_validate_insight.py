#!/usr/bin/env python3
"""05-8 structure + synthetic statistics contract check. No API or Chroma writes."""
from __future__ import annotations
import ast
import importlib.util
import json
import sys
import types
from datetime import datetime,timezone
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent

def main():
    app=(ROOT/'app.py').read_text(encoding='utf-8')
    ui=(ROOT/'ui/fearless_insight.py').read_text(encoding='utf-8')
    checks={}
    checks['files_present']=all((ROOT/p).is_file() for p in ['app.py','ui/fearless_insight.py','ui/player_analysis.py','scripts/04_10B_generate_grounded_answer.py'])
    checks['python_syntax']=True
    for text in (app,ui):
        try: ast.parse(text)
        except SyntaxError: checks['python_syntax']=False
    checks['menu_connected']='"Fearless Champion Insight"' in app and 'from ui.fearless_insight import render' in app
    checks['selected_player_state']='selected_player_id' in ui
    checks['selected_champion_state']='selected_item_id' in ui
    checks['applied_only_filter']="frame['fearless_status'] == 'applied'" in ui
    checks['indexed_champion_detail']='lck_official_docs' in ui and "'champion_detail'" in ui
    checks['gms_prompt3_only']='GMS_PROMPT3_MODEL' in ui and 'gpt-6.1-sol' in ui
    checks['citation_validation']='validate_answer' in ui
    checks['no_chroma_writes']=all(token not in ui for token in ['.upsert(','.delete(','.add('])
    checks['no_shell_runner']='subprocess' not in ui
    checks['official_and_csv_separate']='Oracle' in ui and 'sources' in ui
    # Stub streamlit to load the aggregation functions without UI runtime.
    fake=types.ModuleType('streamlit')
    fake.cache_data=lambda **kwargs: lambda fn: fn
    sys.modules['streamlit']=fake
    import pandas as pd
    player_path=ROOT/'ui/player_analysis.py'
    spec=importlib.util.spec_from_file_location('ui.player_analysis',player_path)
    player=importlib.util.module_from_spec(spec)
    sys.modules['ui']=types.ModuleType('ui')
    sys.modules['ui'].__path__=[str(ROOT/'ui')]
    sys.modules['ui.player_analysis']=player
    spec.loader.exec_module(player)
    ipath=ROOT/'ui/fearless_insight.py'
    spec2=importlib.util.spec_from_file_location('ui.fearless_insight',ipath)
    insight=importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(insight)
    df=pd.DataFrame([
        dict(gameid='1',playerid='p1',playername='A',champion_id='Azir',champion='Azir',fearless_status='applied',year=2025,split='Cup',result=1,kills=3,deaths=1,assists=5),
        dict(gameid='2',playerid='p1',playername='A',champion_id='Azir',champion='Azir',fearless_status='applied',year=2025,split='Cup',result=0,kills=1,deaths=1,assists=2),
        dict(gameid='3',playerid='p1',playername='A',champion_id='Ahri',champion='Ahri',fearless_status='not_applied',year=2024,split='Spring',result=1,kills=5,deaths=2,assists=2),
        dict(gameid='4',playerid='p2',playername='B',champion_id='Azir',champion='Azir',fearless_status='applied',year=2025,split='Cup',result=1,kills=2,deaths=1,assists=1)
    ])
    view, summary, champions=insight.calculate(df,'p1',[2025],['Cup'])
    checks['synthetic_applied_only']=len(view)==2 and summary['games']==2
    checks['synthetic_winrate']=summary['wins']==1 and summary['win_rate_pct']==50
    checks['synthetic_champion_share']=len(champions)==1 and int(champions.iloc[0]['picks'])==2 and float(champions.iloc[0]['pick_share_pct'])==100
    view2,summary2,_=insight.calculate(df,'p1',[2024],['Spring'])
    checks['synthetic_empty']=view2.empty and summary2['games']==0
    passed=sum(checks.values())
    result={'stage':'05-8','status':'offline_checks_pass' if passed==len(checks) else 'offline_checks_failed',
            'checked_at_utc':datetime.now(timezone.utc).isoformat(),'passed':passed,'total':len(checks),'checks':checks,
            'not_checked':['Real CSV UI interaction','Chroma champion detail availability','GMS generated response','Semantic entailment of cited claims'],
            'writes':['reports/05_8_insight_validation.json']}
    path=ROOT/'reports/05_8_insight_validation.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[05-8] offline_checks: {passed}/{len(checks)}')
    print('[05-8] report: reports/05_8_insight_validation.json')
    return 0 if passed==len(checks) else 1

if __name__=='__main__':
    raise SystemExit(main())
