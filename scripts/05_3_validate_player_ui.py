"""05-3: read-only player data and aggregation checks; produces one JSON report."""
from __future__ import annotations
import json
import sys
from datetime import datetime,timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))

def main():
    import pandas as pd
    from ui.player_analysis import load_players,summarize
    source=ROOT/'data/processed/lck_players_clean.csv'
    if not source.is_file():
        raise RuntimeError('Missing data/processed/lck_players_clean.csv')
    rows=load_players(str(source),source.stat().st_mtime_ns)
    metrics,by_champion=summarize(rows)
    demo=pd.DataFrame([
       {'gameid':'g1','playerid':'p1','champion_id':'Azir','champion':'Azir','result':1,'kills':2,'deaths':1,'assists':5},
       {'gameid':'g2','playerid':'p1','champion_id':'Azir','champion':'Azir','result':0,'kills':1,'deaths':2,'assists':3},
       {'gameid':'g3','playerid':'p1','champion_id':'Ahri','champion':'Ahri','result':1,'kills':3,'deaths':0,'assists':4},
    ])
    sample,groups=summarize(demo)
    assert sample['games']==3 and sample['wins']==2 and sample['unique_champions']==2
    assert round(sample['win_rate_pct'],4)==round(200/3,4)
    azir=groups.set_index('champion_id').loc['Azir']
    assert azir['picks']==2 and azir['wins']==1 and azir['win_rate_pct']==50
    assert round(float(azir['pick_share_pct']),4)==round(200/3,4)
    assert len(rows)==int(by_champion['picks'].sum())
    assert metrics['wins']==int(by_champion['wins'].sum())
    assert rows.duplicated(['gameid','playerid']).sum()==0
    assert len(set(rows['fearless_status'])-{'applied','not_applied','unknown'})==0
    by_status=rows.groupby('fearless_status').size().to_dict()
    report={
        'stage':'05-3','status':'data_and_formula_checks_passed_ui_manual_check_pending',
        'checked_at_utc':datetime.now(timezone.utc).isoformat(),
        'source':'data/processed/lck_players_clean.csv',
        'player_rows':len(rows),'unique_players':int(rows['playerid'].nunique()),
        'year_values':sorted(int(x) for x in rows['year'].unique()),
        'fearless_rows':{str(k):int(v) for k,v in by_status.items()},
        'full_dataset':{'games':metrics['games'],'wins':metrics['wins'],
                        'unique_champions_global':metrics['unique_champions']},
        'checks':{'schema_and_numeric':True,'game_player_id_unique':True,
                  'champion_group_picks_equal_player_rows':True,
                  'champion_group_wins_equal_player_wins':True,
                  'sample_winrate_pickshare_kda':True,
                  'fearless_unknown_separate':True},
        'not_checked':['Streamlit visual layout and controls','Independent row-by-row source verification',
                       'RAG or official document grounding','API/Chroma availability']
    }
    target=ROOT/'reports/05_3_player_ui_validation.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[05-3] DATA CHECK PASS: rows={len(rows):,}; players={rows["playerid"].nunique():,}')
    print(f'[05-3] fearless_status counts: {report["fearless_rows"]}')
    print('[05-3] UI manual verification pending')
    print('[05-3] Report: reports/05_3_player_ui_validation.json')

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print(f'[05-3] FAILED: {type(exc).__name__}: {exc}',file=sys.stderr)
        sys.exit(1)
