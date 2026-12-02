"""LCK Insight 03-2: CSV 결측/중복/챔피언 Riot ID 매핑 읽기 전용 검증.
실행: 프로젝트 루트에서 python scripts/lck_03_2_validate.py
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import unicodedata
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
ZIP_FILE = PROJECT / 'data' / 'raw' / 'LCK_2024_2026_filtered.zip'
RIOT_FILE = PROJECT / 'data' / 'riot' / 'champion.json'
OUTPUT = PROJECT / 'reports' / '03_2_validation_report.json'
YEAR_FILES = {f'{year}_LCK_only.csv': year for year in (2024, 2025, 2026)}
PLAYER_POSITIONS = {'top', 'jng', 'mid', 'bot', 'sup'}
REQUIRED_PLAYER = ('gameid', 'participantid', 'year', 'date', 'game', 'playerid', 'teamid', 'champion', 'result', 'position')
REQUIRED_TEAM = ('gameid', 'participantid', 'year', 'date', 'game', 'teamid', 'result', 'position')

# CSV 통용 표기와 Data Dragon 표기가 다를 때만 명시적으로 연결한다.
# 자동 매핑으로 매칭되지 않은 값은 보고서에 남겨 확인한다.
ALIASES = {
    'wukong': 'MonkeyKing',
    'nunuandwillump': 'Nunu',
    'renataglasc': 'Renata',
}


def norm(text):
    text = unicodedata.normalize('NFKC', str(text)).casefold()
    return re.sub(r'[^a-z0-9]', '', text)


def load_riot(path):
    if not path.is_file():
        raise FileNotFoundError(f'Riot champion.json 파일이 없습니다: {path}')
    source = json.loads(path.read_text(encoding='utf-8-sig'))
    data = source.get('data', source) if isinstance(source, dict) else None
    if not isinstance(data, dict):
        raise ValueError('Riot JSON 형식을 인식할 수 없습니다. data 객체를 확인하세요.')
    entries = {}
    for key, value in data.items():
        if not isinstance(value, dict):
            continue
        cid = value.get('id') or key
        if not value.get('key'):
            continue
        entries[cid] = {'key': str(value['key']), 'name': value.get('name', ''), 'title': value.get('title', '')}
    if not entries:
        raise ValueError('Riot 챔피언 항목을 찾지 못했습니다.')
    lookup = defaultdict(set)
    for cid, info in entries.items():
        lookup[norm(cid)].add(cid)
        # 챔피언의 영어 이름을 포함하는 JSON인 경우 자동 매칭에 사용
        lookup[norm(info['name'])].add(cid)
    return entries, lookup, source.get('version') if isinstance(source, dict) else None


def resolve(name, entries, lookup):
    n = norm(name)
    possible = lookup.get(n, set())
    if len(possible) == 1:
        return next(iter(possible)), 'direct'
    alias = ALIASES.get(n)
    if alias and alias in entries:
        return alias, 'alias'
    return None, 'ambiguous' if len(possible) > 1 else 'unmatched'


def run():
    entries, lookup, version = load_riot(RIOT_FILE)
    if not ZIP_FILE.is_file():
        raise FileNotFoundError(f'원본 ZIP 파일이 없습니다: {ZIP_FILE}')
    report = {
        'stage': '03-2', 'status': 'inspection_only',
        'source_zip': str(ZIP_FILE.relative_to(PROJECT)),
        'riot_json': str(RIOT_FILE.relative_to(PROJECT)),
        'riot_version': version, 'riot_champion_count': len(entries),
        'file_reports': {}, 'overall': {}, 'champion_mapping': {},
        'warnings': [], 'errors': []
    }
    combined_champions = Counter()
    combined_missing = Counter()
    combined_dupes = Counter()
    combined_positions = Counter()
    combined_playerids = set()
    combined_teamids = set()
    player_names = defaultdict(set)
    teams_names = defaultdict(set)
    all_game_ids = set()
    all_rows = 0
    player_rows = 0
    team_rows = 0
    with zipfile.ZipFile(ZIP_FILE) as zf:
        actual = {name for name in zf.namelist() if not name.endswith('/')}
        if actual != set(YEAR_FILES):
            report['errors'].append(f'ZIP 파일 목록 불일치: {sorted(actual ^ set(YEAR_FILES))}')
        for filename, expected_year in YEAR_FILES.items():
            if filename not in actual:
                continue
            miss_all = Counter()
            miss_player = Counter()
            miss_team = Counter()
            empty_by_column = Counter()
            duplicate = Counter()
            positions = Counter()
            champions = Counter()
            years = Counter()
            game_count = Counter()
            seen_participant = set()
            seen_player = set()
            seen_team = set()
            full_rows = set()
            samples = defaultdict(list)
            count = 0
            with zf.open(filename) as binary:
                reader = csv.DictReader(io.TextIOWrapper(binary, encoding='utf-8-sig', newline=''))
                columns = reader.fieldnames or []
                required = set(REQUIRED_PLAYER) | set(REQUIRED_TEAM)
                if not required.issubset(columns):
                    report['errors'].append(f'{filename}: 필수 컬럼 누락 {sorted(required-set(columns))}')
                    continue
                for row in reader:
                    count += 1
                    all_rows += 1
                    pos = (row['position'] or '').strip()
                    gameid = (row['gameid'] or '').strip()
                    participantid = (row['participantid'] or '').strip()
                    is_player = pos in PLAYER_POSITIONS
                    is_team = pos == 'team'
                    positions[pos] += 1
                    combined_positions[pos] += 1
                    years[row['year']] += 1
                    game_count[gameid] += 1
                    if is_player:
                        player_rows += 1
                        combined_playerids.add(row['playerid'])
                        player_names[row['playerid']].add(row.get('playername', ''))
                        teams_names[row['teamid']].add(row.get('teamname', ''))
                    elif is_team:
                        team_rows += 1
                    else:
                        if len(samples['unknown_position']) < 5:
                            samples['unknown_position'].append({'gameid': gameid, 'position': pos})
                    combined_teamids.add(row['teamid'])
                    all_game_ids.add(gameid)
                    for col, value in row.items():
                        if value is None or not str(value).strip():
                            empty_by_column[col] += 1
                    for col in (REQUIRED_PLAYER if is_player else REQUIRED_TEAM):
                        if not str(row.get(col) or '').strip():
                            (miss_player if is_player else miss_team)[col] += 1
                    if row['year'] != str(expected_year) and len(samples['year_mismatch']) < 5:
                        samples['year_mismatch'].append({'gameid': gameid, 'year': row['year']})
                    full_key = tuple(row.get(col) for col in columns)
                    if full_key in full_rows:
                        duplicate['full_row'] += 1
                    full_rows.add(full_key)
                    k = (gameid, participantid)
                    if k in seen_participant:
                        duplicate['gameid_participantid'] += 1
                    seen_participant.add(k)
                    if is_player:
                        pkey = (gameid, row['playerid'])
                        if pkey in seen_player:
                            duplicate['gameid_playerid'] += 1
                        seen_player.add(pkey)
                        champions[row['champion']] += 1
                        combined_champions[row['champion']] += 1
                        if row['result'] not in ('0', '1') and len(samples['bad_result']) < 5:
                            samples['bad_result'].append({'gameid': gameid, 'result': row['result']})
                    elif is_team:
                        tkey = (gameid, row['teamid'])
                        if tkey in seen_team:
                            duplicate['gameid_teamid'] += 1
                        seen_team.add(tkey)
            combined_dupes.update(duplicate)
            combined_missing.update(miss_player + miss_team)
            report['file_reports'][filename] = {
                'rows': count, 'column_count': len(columns), 'unique_games': len(game_count),
                'positions': dict(positions), 'years': dict(years),
                'required_missing_player': dict(miss_player), 'required_missing_team': dict(miss_team),
                'empty_columns_count': len(empty_by_column),
                'empty_by_column': dict(sorted(empty_by_column.items(), key=lambda x: (-x[1], x[0]))),
                'duplicates': dict(duplicate), 'sample_anomalies': dict(samples),
                'distinct_champions': len(champions)
            }
            if miss_player or miss_team or duplicate or samples:
                report['errors'].append(f'{filename}: 주요 필드/중복/값 이상 검사 필요')
    mappings = {}
    unmatched = []
    ambiguous = []
    alias_used = []
    for name, count in sorted(combined_champions.items()):
        cid, how = resolve(name, entries, lookup)
        mappings[name] = {'champion_id': cid, 'item_id': f'champion:{cid}' if cid else None,
                          'champion_key': entries[cid]['key'] if cid else None,
                          'method': how, 'picks': count}
        if how == 'unmatched':
            unmatched.append({'csv_name': name, 'picks': count})
        elif how == 'ambiguous':
            ambiguous.append({'csv_name': name, 'picks': count})
        elif how == 'alias':
            alias_used.append({'csv_name': name, 'champion_id': cid, 'picks': count})
    resolved = [x['champion_id'] for x in mappings.values() if x['champion_id']]
    collisions = {cid: [n for n, m in mappings.items() if m['champion_id'] == cid]
                  for cid in set(resolved) if resolved.count(cid) > 1}
    report['champion_mapping'] = {
        'csv_distinct_champions': len(mappings), 'matched_distinct_names': len(resolved),
        'unmatched': unmatched, 'ambiguous': ambiguous,
        'alias_used': alias_used, 'id_collisions': collisions, 'all': mappings
    }
    report['overall'] = {
        'rows': all_rows, 'player_rows': player_rows, 'team_rows': team_rows,
        'unique_games': len(all_game_ids), 'unique_player_ids': len(combined_playerids),
        'unique_team_ids': len(combined_teamids),
        'positions': dict(combined_positions), 'required_missing_total': dict(combined_missing),
        'duplicates_total': dict(combined_dupes),
        'player_id_multiple_names_count': sum(len(v-{''}) > 1 for v in player_names.values()),
        'team_id_multiple_names_count': sum(len(v-{''}) > 1 for v in teams_names.values()),
    }
    if len(entries) != 173:
        report['warnings'].append(f'Riot 챔피언 수 {len(entries)}: 설계상 173개와 다름')
    if unmatched or ambiguous or collisions:
        report['errors'].append('챔피언 ID 매핑 미확인 또는 충돌 항목 존재')
    if alias_used:
        report['warnings'].append('별칭 매핑 사용: all 항목과 alias_used를 확인하세요')
    report['warnings'].append('전체 컬럼 결측은 공란 분포 조사이며, 정상/비정상 판정은 컬럼 의미별 후속 검토가 필요합니다.')
    report['warnings'].append('2024~2026 매핑은 Data Dragon 현재 스냅샷 기준이며 과거 패치 상태를 뜻하지 않습니다.')
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('=== LCK Insight 03-2 ===')
    print('행:', all_rows, '/ 선수:', player_rows, '/ 팀:', team_rows, '/ 세트:', len(all_game_ids))
    print('Riot 챔피언:', len(entries), '/ CSV 챔피언:', len(mappings), '/ 매핑:', len(resolved))
    print('미매핑:', unmatched)
    print('모호:', ambiguous)
    print('별칭:', alias_used)
    print('매핑 ID 충돌:', collisions)
    print('필수값 누락:', dict(combined_missing), '/ 중복:', dict(combined_dupes))
    print('오류:', report['errors'])
    print('주의:', report['warnings'])
    print('보고서:', OUTPUT)


if __name__ == '__main__':
    try:
        run()
    except (FileNotFoundError, ValueError, OSError, zipfile.BadZipFile) as exc:
        sys.exit(f'[03-2 실행 중단] {exc}')
