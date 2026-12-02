"""LCK Insight 03-3: 세트·임시 시리즈 식별 검증 (원본 읽기 전용).
프로젝트 루트에서: python scripts/lck_03_3_validate_series.py
공식 시리즈 ID가 없는 CSV이므로 임시 그룹은 검증용으로만 사용합니다.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
ZIP_PATH = PROJECT / 'data' / 'raw' / 'LCK_2024_2026_filtered.zip'
REPORT_PATH = PROJECT / 'reports' / '03_3_series_report.json'
FILES = ('2024_LCK_only.csv', '2025_LCK_only.csv', '2026_LCK_only.csv')


def main():
    if not ZIP_PATH.exists():
        raise FileNotFoundError(f'원본 ZIP을 찾을 수 없습니다: {ZIP_PATH}')

    games = {}
    duplicate_keys = []
    with zipfile.ZipFile(ZIP_PATH) as zf:
        if set(zf.namelist()) != set(FILES):
            raise ValueError(f'ZIP의 CSV 목록이 예상과 다릅니다: {zf.namelist()}')
        for filename in FILES:
            with zf.open(filename) as binary:
                reader = csv.DictReader(io.TextIOWrapper(binary, encoding='utf-8-sig', newline=''))
                required = {'gameid', 'game', 'date', 'year', 'split', 'playoffs', 'teamid', 'teamname', 'position', 'side', 'result', 'participantid'}
                missing = required - set(reader.fieldnames or [])
                if missing:
                    raise ValueError(f'{filename} 필수 컬럼 누락: {sorted(missing)}')
                for row in reader:
                    gid = row['gameid'].strip()
                    if not gid:
                        raise ValueError(f'{filename}: gameid 공란')
                    key = (filename, gid)
                    if key not in games:
                        games[key] = {'gameid':gid, 'source_file':filename, 'year':row['year'],
                                      'date':row['date'], 'split':row['split'], 'playoffs':row['playoffs'],
                                      'game':row['game'], 'teams':{}, 'rows':0,
                                      'participants':set(), 'metadata_conflicts':set()}
                    g = games[key]
                    g['rows'] += 1
                    for col in ('year', 'date', 'split', 'playoffs', 'game'):
                        if row[col] != g[col]:
                            g['metadata_conflicts'].add(col)
                    pid = row['participantid']
                    if pid in g['participants']:
                        duplicate_keys.append({'gameid':gid,'participantid':pid})
                    g['participants'].add(pid)
                    tid = row['teamid'].strip()
                    t = g['teams'].setdefault(tid, {'name':row['teamname'], 'positions':[], 'sides':set(), 'results':set()})
                    t['positions'].append(row['position'])
                    t['sides'].add(row['side'])
                    t['results'].add(row['result'])

    problems = []
    groups = defaultdict(list)
    for g in games.values():
        if g['metadata_conflicts']:
            problems.append({'type':'inconsistent_game_metadata','gameid':g['gameid'], 'columns':sorted(g['metadata_conflicts'])})
        if g['rows'] != 12 or len(g['teams']) != 2:
            problems.append({'type':'unexpected_game_structure', 'gameid':g['gameid'], 'rows':g['rows'], 'team_count':len(g['teams'])})
        for tid, t in g['teams'].items():
            if Counter(t['positions']) != Counter({'top':1,'jng':1,'mid':1,'bot':1,'sup':1,'team':1}):
                problems.append({'type':'unexpected_team_positions','gameid':g['gameid'],'teamid':tid,'positions':t['positions']})
            if len(t['sides']) != 1 or len(t['results']) != 1:
                problems.append({'type':'inconsistent_team_values','gameid':g['gameid'],'teamid':tid})
        team_sides = [next(iter(t['sides'])) for t in g['teams'].values() if len(t['sides']) == 1]
        team_results = [next(iter(t['results'])) for t in g['teams'].values() if len(t['results']) == 1]
        if len(team_sides) == 2 and set(team_sides) != {'Blue','Red'} and set(map(str.lower,team_sides)) != {'blue','red'}:
            problems.append({'type':'unexpected_sides','gameid':g['gameid'],'sides':team_sides})
        if len(team_results) == 2 and set(team_results) != {'0','1'}:
            problems.append({'type':'unexpected_results','gameid':g['gameid'],'results':team_results})
        if len(g['teams']) != 2:
            continue
        group_key = (g['year'], g['date'][:10], g['split'], g['playoffs'], *sorted(g['teams']))
        groups[group_key].append(g)

    anomalies = []
    group_counts = Counter()
    game_counts = Counter()
    group_size_counts = Counter()
    group_records = []
    for group_key, members in sorted(groups.items()):
        year, date, split, playoffs, tid1, tid2 = group_key
        group_counts[year] += 1
        group_size_counts[str(len(members))] += 1
        number_values = []
        for g in members:
            try:
                num = int(g['game'])
                number_values.append(num)
                game_counts[(year, num)] += 1
            except ValueError:
                problems.append({'type':'non_integer_game_number','gameid':g['gameid'],'game':g['game']})
        nums = sorted(number_values)
        expected = list(range(1, len(members)+1))
        stable_key = '|'.join(map(str,group_key))
        group_id = 'provisional:' + hashlib.sha256(stable_key.encode('utf-8')).hexdigest()[:16]
        sorted_members = sorted(members, key=lambda x:(x['date'], x['gameid']))
        record = {'provisional_series_id':group_id,'year':year,'date':date,'split':split,
                  'playoffs':playoffs,'teams':[{'teamid':tid,'name':next((m['teams'][tid]['name'] for m in members if tid in m['teams']), '')} for tid in (tid1,tid2)],
                  'game_numbers':nums,'games':[{'gameid':m['gameid'],'game':m['game'],'date':m['date']} for m in sorted_members]}
        group_records.append(record)
        if nums != expected:
            anomalies.append({**record,'expected_numbers_if_complete':expected,'reason':'missing_or_repeated_or_offset_game_number','official_series_verified':False})

    report = {
        'stage':'03-3','status':'inspection_only','grouping_status':'provisional_not_official',
        'grouping_rule':'year + calendar date from CSV date + split + playoffs + unordered teamid pair',
        'source_zip':str(ZIP_PATH.relative_to(PROJECT)),
        'total_games':len(games),'total_provisional_series':len(groups),
        'series_by_year':dict(sorted(group_counts.items())),
        'group_size_distribution':dict(sorted(group_size_counts.items(),key=lambda x:int(x[0]))),
        'game_numbers_by_year':{y:{str(n):game_counts[(y,n)] for n in range(1,6)} for y in sorted(group_counts)},
        'anomaly_count':len(anomalies),'anomalies':anomalies,
        'structural_problem_count':len(problems),'structural_problems':problems[:100],
        'duplicate_participant_count':len(duplicate_keys),'duplicate_participants':duplicate_keys[:100],
        'cautions':['같은 날짜·팀 조합을 공식 시리즈로 확정하지 않음',
                    '시리즈가 날짜를 넘기거나 동일 날짜 재대결하면 그룹 오판 가능',
                    '예외 시리즈는 공식 자료 검증 전 시리즈 순서 통계에서 제외',
                    '피어리스 적용 여부는 이 스크립트에서 판정하지 않음'],
        'groups':group_records,
    }
    REPORT_PATH.parent.mkdir(parents=True,exist_ok=True)
    REPORT_PATH.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('=== LCK Insight 03-3 시리즈 구조 검사 ===')
    print(f"세트: {report['total_games']} / 임시 시리즈: {report['total_provisional_series']}")
    print('연도별 임시 시리즈:',report['series_by_year'])
    print('연도별 game 번호:',report['game_numbers_by_year'])
    print('구조 문제:',len(problems),' / participantid 중복:',len(duplicate_keys))
    print('세트 번호 예외:',len(anomalies))
    for a in anomalies:
        print('  날짜:',a['date'],' / split:',a['split'],' / game:',a['game_numbers'])
        print('  팀:', ' vs '.join(t['name'] for t in a['teams']))
        print('  gameid:', ', '.join(g['gameid'] for g in a['games']))
    print('보고서:',REPORT_PATH)

if __name__=='__main__':
    main()
