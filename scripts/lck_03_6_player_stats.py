"""LCK Insight 03-6: deterministic, CSV-only player/champion statistics.
From LCK_Insight root: python scripts/lck_03_6_player_stats.py
Optional filters: --year 2025 --split 'Rounds 1-2' --fearless applied --player-id <id>
No OpenAI/API key or extra package required. Raw/clean CSVs are never changed.
"""
from __future__ import annotations
import argparse
import csv
import json
import os
import tempfile
from collections import defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INPUT = ROOT / 'data/processed/lck_players_clean.csv'
OUT = ROOT / 'data/processed'
REPORT_DIR = ROOT / 'reports'
POSITIONS = {'top', 'jng', 'mid', 'bot', 'sup'}
STATUSES = {'applied', 'not_applied', 'unknown'}


def dec(value: str, field: str, gameid: str) -> Decimal:
    if value is None or not value.strip():
        raise ValueError(f'{gameid}: {field} 결측 — 임의로 0 처리하지 않습니다')
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f'{gameid}: {field} 숫자 변환 실패: {value}') from exc
    if not result.is_finite() or result < 0 or result != result.to_integral_value():
        raise ValueError(f'{gameid}: {field} 잘못된 값: {value}')
    return result


def pct(num: int, denom: int) -> str:
    return str((Decimal(num) * 100 / Decimal(denom)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)) if denom else ''


def kda(kills: Decimal, deaths: Decimal, assists: Decimal) -> str:
    # KDA when deaths == 0 is undefined; preserve empty value, show zero_deaths marker.
    return str(((kills + assists) / deaths).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)) if deaths else ''


def atomic_csv(path: Path, fields: list[str], rows: list[dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix='.tmp_lck_', suffix='.csv', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8-sig', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def compute(rows: list[dict]) -> tuple[list[dict], list[dict], dict]:
    """A row is exactly one player-game; all selectors must be applied BEFORE calling."""
    seen = set()
    per_player = defaultdict(list)
    for r in rows:
        gid, pid, tid, cid = (r[k].strip() for k in ('gameid', 'playerid', 'teamid', 'champion_id'))
        if not all((gid, pid, tid, cid, r['item_id'].strip())):
            raise ValueError(f'핵심 ID 결측: gameid={gid}, playerid={pid}')
        if r['item_id'] != f'champion:{cid}':
            raise ValueError(f'{gid}: 챔피언 item_id 불일치')
        if r['position'] not in POSITIONS:
            raise ValueError(f'{gid}: 선수 행 아닌 position={r["position"]}')
        if r['fearless_status'] not in STATUSES:
            raise ValueError(f'{gid}: fearless_status 오류')
        if r['result'] not in ('0', '1'):
            raise ValueError(f'{gid}: result 오류: {r["result"]}')
        if (gid, pid) in seen:
            raise ValueError(f'{gid}: 선수 동일 세트 중복: {pid}')
        seen.add((gid, pid))
        for field in ('kills', 'deaths', 'assists'):
            dec(r[field], field, gid)
        per_player[pid].append(r)

    overview, champions = [], []
    for pid, games in sorted(per_player.items()):
        names = sorted({r['playername'] for r in games})
        teams = sorted({r['teamname'] for r in games})
        all_n = len(games)
        wins = sum(int(r['result']) for r in games)
        unique = len({r['champion_id'] for r in games})
        kills = sum((dec(r['kills'], 'kills', r['gameid']) for r in games), Decimal(0))
        deaths = sum((dec(r['deaths'], 'deaths', r['gameid']) for r in games), Decimal(0))
        assists = sum((dec(r['assists'], 'assists', r['gameid']) for r in games), Decimal(0))
        base = {'playerid': pid, 'playername': names[-1], 'playername_variants': '|'.join(names), 'teamnames': '|'.join(teams),
                'games': all_n, 'wins': wins, 'losses': all_n - wins, 'win_rate_pct': pct(wins, all_n),
                'unique_champion_count': unique, 'kills': str(kills), 'deaths': str(deaths), 'assists': str(assists),
                'kda': kda(kills, deaths, assists), 'kda_note': 'zero_deaths' if not deaths else ''}
        overview.append(base)
        by_champion = defaultdict(list)
        for g in games:
            by_champion[g['champion_id']].append(g)
        for cid, picked in sorted(by_champion.items()):
            n = len(picked)
            w = sum(int(r['result']) for r in picked)
            k = sum((dec(r['kills'], 'kills', r['gameid']) for r in picked), Decimal(0))
            d = sum((dec(r['deaths'], 'deaths', r['gameid']) for r in picked), Decimal(0))
            a = sum((dec(r['assists'], 'assists', r['gameid']) for r in picked), Decimal(0))
            champions.append({'playerid': pid, 'playername': base['playername'], 'champion_id': cid,
                              'item_id': f'champion:{cid}', 'champion_name_csv': picked[0]['champion'],
                              'picks': n, 'wins': w, 'losses': n - w, 'win_rate_pct': pct(w, n),
                              'pick_share_pct': pct(n, all_n), 'player_total_games': all_n,
                              'kills': str(k), 'deaths': str(d), 'assists': str(a),
                              'kda': kda(k, d, a), 'kda_note': 'zero_deaths' if not d else ''})
        if sum(r['picks'] for r in champions if r['playerid'] == pid) != all_n:
            raise AssertionError(f'{pid}: 챔피언별 픽 합계와 출전 세트 수 불일치')
    return overview, champions, {'filtered_player_rows': len(rows), 'distinct_games': len({r['gameid'] for r in rows}),
                                  'players': len(overview), 'player_champion_combinations': len(champions),
                                  'total_picks': sum(r['picks'] for r in champions),
                                  'total_wins': sum(r['wins'] for r in champions),
                                  'zero_death_champion_groups': sum(r['kda_note'] == 'zero_deaths' for r in champions)}


def main():
    parser = argparse.ArgumentParser(description='LCK Insight 03-6 선수/챔피언 통계')
    parser.add_argument('--year', choices=['2024', '2025', '2026'])
    parser.add_argument('--split', help='CSV split 원문 그대로 입력')
    parser.add_argument('--fearless', choices=sorted(STATUSES), help='검증된 fearless_status 필터')
    parser.add_argument('--player-id', help='동명이인 구분을 위해 playerid 사용')
    args = parser.parse_args()
    if not INPUT.is_file():
        raise FileNotFoundError(f'03-5 정제 선수 CSV가 없습니다: {INPUT}')
    with INPUT.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        required = {'gameid','playerid','playername','teamid','teamname','position','champion','champion_id','item_id',
                    'year','split','fearless_status','result','kills','deaths','assists'}
        if not required.issubset(set(reader.fieldnames or [])):
            raise ValueError(f'필수 컬럼 누락: {sorted(required - set(reader.fieldnames or []))}')
        rows = [r for r in reader if (not args.year or r['year'] == args.year)
                and (not args.split or r['split'] == args.split)
                and (not args.fearless or r['fearless_status'] == args.fearless)
                and (not args.player_id or r['playerid'] == args.player_id)]
    # Empty filter is a valid no-data result, not a data corruption error.
    overview, champion_rows, totals = compute(rows)
    parts = [f'{k}-{v}' for k, v in [('year', args.year), ('split', args.split), ('fearless', args.fearless), ('player', args.player_id)] if v]
    import re
    suffix = ('_' + '_'.join(re.sub(r'[^a-zA-Z0-9_-]', '-', p)[:50] for p in parts)) if parts else ''
    filenames = {'players': f'lck_player_summary{suffix}.csv', 'champions': f'lck_player_champion_stats{suffix}.csv'}
    player_cols = ['playerid','playername','playername_variants','teamnames','games','wins','losses','win_rate_pct',
                   'unique_champion_count','kills','deaths','assists','kda','kda_note']
    champ_cols = ['playerid','playername','champion_id','item_id','champion_name_csv','picks','wins','losses',
                  'win_rate_pct','pick_share_pct','player_total_games','kills','deaths','assists','kda','kda_note']
    atomic_csv(OUT / filenames['players'], player_cols, overview)
    atomic_csv(OUT / filenames['champions'], champ_cols, champion_rows)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report = {'stage': '03-6', 'status': 'computed_pending_external_row_checks',
              'filters': {'year': args.year, 'split': args.split, 'fearless': args.fearless, 'player_id': args.player_id},
              'source': 'data/processed/lck_players_clean.csv', 'outputs': filenames, 'totals': totals,
              'validation': {'picks_equal_filtered_rows': totals['total_picks'] == len(rows),
                             'wins_not_greater_than_picks': totals['total_wins'] <= totals['total_picks'],
                             'player_games_sum_equal_rows': sum(r['games'] for r in overview) == len(rows)},
              'rules': {'win_rate': 'wins/picks*100', 'pick_share': 'champion picks/player games*100',
                        'kda': '(sum kills+sum assists)/sum deaths; blank when sum deaths=0'},
              'cautions': ['챔피언 고유 수는 출전 세트 규모의 영향을 받음',
                           '피어리스 적용 분류는 03-4 기준표에 근거하며 개별 시리즈 규칙 준수 증명이 아님',
                           '2024/2025/2026 간 차이를 피어리스의 인과효과로 단정하지 않음',
                           'CSV 통계와 Riot 공식 게임 지식/RAG 문서 근거를 구분']}
    path = REPORT_DIR/f'03_6_stats_report{suffix}.json'
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('=== LCK Insight 03-6 선수·챔피언 통계 ===')
    print('적용 필터:', report['filters'])
    print('선수 행:', f'{len(rows):,}', '| 선수:', len(overview), '| 선수×챔피언:', len(champion_rows))
    print('챔피언별 픽 합계:', f"{totals['total_picks']:,}", '| 승리 합계:', f"{totals['total_wins']:,}")
    print('검증:', report['validation'])
    for key, filename in filenames.items():
        print('저장:', OUT / filename)
    print('보고서:', path)


if __name__ == '__main__':
    main()
