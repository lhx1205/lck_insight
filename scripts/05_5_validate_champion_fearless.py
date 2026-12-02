"""05-5 offline champion/fearless validation. Does not alter source CSV or ChromaDB."""
from __future__ import annotations
import json
import sys
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ui.champion_fearless import classify_periods, comparison_stats, usage_stats
from ui.player_analysis import load_players


def main():
    source = ROOT/'data/processed/lck_players_clean.csv'
    if not source.is_file():
        raise FileNotFoundError(f'Missing {source}')
    data = load_players(str(source), source.stat().st_mtime_ns)
    if data.empty:
        raise ValueError('Empty player data')
    if data.duplicated(['gameid','champion_id']).any() or data['champion_id'].eq('').any():
        raise ValueError('Duplicate champion in same game or missing champion_id')
    per_game = data.groupby('gameid').size()
    if not per_game.eq(10).all():
        raise ValueError('Every game must have exactly ten player picks')
    allstats = usage_stats(data)
    assert int(allstats['picks'].sum()) == len(data)
    assert int(allstats['wins'].sum()) == int(data['result'].sum())
    assert abs(float(allstats['pick_share_pct'].sum())-100) < 1e-8
    # Dataset status proportions are not assumptions; measured from input.
    categorized = classify_periods(data)
    baseline = data['year'].eq(2024)&data['fearless_status'].eq('not_applied')
    applied = data['year'].isin([2025,2026])&data['fearless_status'].eq('applied')
    assert categorized['comparison_group'].notna().sum() == int(baseline.sum()+applied.sum())
    assert not categorized.loc[categorized['comparison_group'].notna(),'fearless_status'].eq('unknown').any()
    assert not categorized.loc[categorized['year'].eq(2024),'comparison_group'].eq('2025~2026 적용 확인').any()
    cid = str(allstats.iloc[0]['champion_id'])
    comparison = comparison_stats(data,cid)
    assert len(comparison)==2
    for _, r in comparison.iterrows():
        assert r['챔피언 픽']<=r['전체 세트']
        if r['전체 세트']:
            assert abs(r['픽 등장률(%)']-round(r['챔피언 픽']/r['전체 세트']*100,2)) < 1e-9
    # Independent synthetic check: one champion appearing once per game, correct denominator.
    synthetic = pd.DataFrame([
      {'gameid':'g1','playerid':'p1','year':2024,'fearless_status':'not_applied','champion_id':'A','champion':'A','result':1},
      {'gameid':'g1','playerid':'p2','year':2024,'fearless_status':'not_applied','champion_id':'B','champion':'B','result':0},
      {'gameid':'g2','playerid':'p1','year':2025,'fearless_status':'applied','champion_id':'A','champion':'A','result':0},
      {'gameid':'g2','playerid':'p2','year':2025,'fearless_status':'applied','champion_id':'B','champion':'B','result':1},
      {'gameid':'g3','playerid':'p1','year':2026,'fearless_status':'unknown','champion_id':'A','champion':'A','result':1},
    ])
    test = comparison_stats(synthetic,'A')
    assert test['전체 세트'].tolist()==[1,1]
    assert test['챔피언 픽'].tolist()==[1,1]
    assert test['픽 등장률(%)'].tolist()==[100.,100.]
    assert classify_periods(synthetic)['comparison_group'].notna().sum()==4
    report = {'stage':'05-5','status':'data_and_formula_checks_passed_ui_manual_check_pending',
              'checked_at_utc':datetime.now(timezone.utc).isoformat(),
              'source':'data/processed/lck_players_clean.csv','player_picks':len(data),
              'distinct_games':int(data['gameid'].nunique()),
              'champion_ids':int(data['champion_id'].nunique()),
              'comparison_picks':{'baseline_2024_not_applied':int(baseline.sum()),
                                  'applied_2025_2026':int(applied.sum()),
                                  'excluded':int((~(baseline|applied)).sum())},
              'checks':{'ten_picks_per_game':True,'no_duplicate_champion_per_game':True,
                        'all_picks_and_wins_reconcile':True,'pick_share_total_100':True,
                        'applied_2025_2026_only':True,'unknown_not_classified_as_applied':True,
                        'comparison_game_denominator':True,'synthetic_comparison':True},
              'not_checked':['UI interaction and chart rendering','Official evidence for match-level applicability',
                             'External game source row-by-row validation','RAG/AI integration'],
              'writes':['reports/05_5_champion_fearless_validation.json']}
    dst=ROOT/'reports/05_5_champion_fearless_validation.json'
    dst.parent.mkdir(parents=True,exist_ok=True)
    dst.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[05-5] DATA CHECK PASS: picks={len(data):,}, games={data.gameid.nunique():,}, champions={data.champion_id.nunique()}')
    print('[05-5] comparison picks:', report['comparison_picks'])
    print('[05-5] UI manual verification pending')
    print('[05-5] Report: reports/05_5_champion_fearless_validation.json')

if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print(f'[05-5] FAILED: {type(exc).__name__}: {exc}',file=sys.stderr)
        sys.exit(1)
