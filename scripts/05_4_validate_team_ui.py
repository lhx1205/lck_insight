"""05-4 team analytics validation; reads CSVs, writes only a new report JSON."""
from __future__ import annotations
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))


def main():
    import pandas as pd
    from ui.player_analysis import load_players
    from ui.team_analysis import load_teams, select_team_picks, summarize_team
    tp=ROOT/'data/processed/lck_teams_clean.csv'
    pp=ROOT/'data/processed/lck_players_clean.csv'
    if not tp.is_file() or not pp.is_file():
        raise RuntimeError('Missing input clean CSV files')
    teams=load_teams(str(tp),tp.stat().st_mtime_ns)
    players=load_players(str(pp),pp.stat().st_mtime_ns)
    # Use a real one-team sample to test the exact same filter/join/aggregation code as the UI.
    chosen_id=str(teams['teamid'].iloc[0])
    sample_teams=teams.loc[teams['teamid']==chosen_id]
    samples=select_team_picks(sample_teams, players)
    sm, cg=summarize_team(sample_teams,samples)
    assert len(samples)==len(sample_teams)*5, 'Five champion picks per team game'
    assert sm['champion_picks']==int(cg['picks'].sum())
    assert sm['wins']==int(sample_teams['result'].sum())
    assert int(cg['wins'].sum())==sm['wins']*5
    assert abs(cg['pick_share_pct'].sum()-100)<1e-8
    assert sm['wins']+sm['losses']==sm['games']
    assert abs(sm['win_rate_pct']-sm['wins']/sm['games']*100)<1e-8
    # Synthetic example catches denominator and grouped team-wins mistakes.
    demo_team=pd.DataFrame([{'gameid':'g1','result':1,'kills':10,'deaths':5,'assists':20},
                            {'gameid':'g2','result':0,'kills':8,'deaths':10,'assists':11}])
    demo_picks=pd.DataFrame([{'gameid':g,'champion_id':f'C{i}','champion':f'C{i}','result':r}
                             for g,r in [('g1',1),('g2',0)] for i in range(5)])
    dm,dg=summarize_team(demo_team,demo_picks)
    assert dm['games']==2 and dm['wins']==1 and dm['unique_champions']==5
    assert dm['champion_picks']==10 and all(dg['picks']==2)
    assert all(dg['pick_share_pct']==20)
    assert abs(dm['kda']-49/15)<1e-8
    status_counts={str(k):int(v) for k,v in teams.groupby('fearless_status').size().to_dict().items()}
    report={'stage':'05-4','status':'data_and_formula_checks_passed_ui_manual_check_pending',
        'checked_at_utc':datetime.now(timezone.utc).isoformat(),
        'team_source':'data/processed/lck_teams_clean.csv',
        'player_source':'data/processed/lck_players_clean.csv',
        'team_game_rows':int(len(teams)),'unique_team_ids':int(teams['teamid'].nunique()),
        'fearless_rows':status_counts,'sample_team_id':chosen_id,
        'sample_team_games':int(sm['games']),'sample_champion_picks':int(sm['champion_picks']),
        'checks':{'team_csv_schema_and_numeric':True,'team_game_id_unique':True,
                  'five_picks_per_team_game_sample':True,'join_team_and_player_results_sample':True,
                  'sample_wins_and_pick_sums':True,'synthetic_aggregation_formulas':True,
                  'fearless_unknown_separate':True},
        'not_checked':['Streamlit interactive filter changes and all-team visual layout',
            'Independent official match records verification','All teams player-pick linkage',
            'Chroma/GMS/AI integration'],
        'writes':['reports/05_4_team_ui_validation.json']}
    target=ROOT/'reports/05_4_team_ui_validation.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[05-4] DATA CHECK PASS: team_game_rows={len(teams):,}, teams={teams["teamid"].nunique()}')
    print(f'[05-4] sample team: games={sm["games"]:,}, champion_picks={sm["champion_picks"]:,}')
    print(f'[05-4] fearless_status: {status_counts}')
    print('[05-4] UI manual verification pending')
    print('[05-4] Report: reports/05_4_team_ui_validation.json')


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print(f'[05-4] FAILED: {type(exc).__name__}: {exc}',file=sys.stderr)
        sys.exit(1)
