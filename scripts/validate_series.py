
import pandas as pd
import zipfile
from pathlib import Path
from collections import Counter

BASE = Path(__file__).resolve().parent.parent
ZIP_PATH = BASE / 'data/LCK/LCK_2024_2026_filtered.zip'

# 1. CSV 불러오기
with zipfile.ZipFile(ZIP_PATH) as z:
    df = pd.concat(
        [
            pd.read_csv(z.open(name), low_memory=False)
            for name in z.namelist()
            if name.endswith('.csv')
        ],
        ignore_index=True
    )

# 2. 팀 행으로 경기별 정보 추출
teams = df[df['position'] == 'team']

games = []

for gameid, group in teams.groupby('gameid'):
    games.append({
        'gameid': gameid,
        'year': group['year'].iloc[0],
        'split': group['split'].iloc[0],
        'date': str(group['date'].iloc[0])[:10],
        'game': int(group['game'].iloc[0]),
        'team_ids': tuple(sorted(group['teamid'].tolist()))
    })

games_df = pd.DataFrame(games)

# 3. 시리즈 후보 식별
series_columns = [
    'year', 'split', 'date', 'team_ids'
]

series_groups = games_df.groupby(series_columns)

series_count = 0
series_sizes = Counter()
incomplete = []

for key, group in series_groups:
    series_count += 1

    numbers = sorted(group['game'].tolist())
    series_sizes[len(group)] += 1

    expected = list(range(1, len(group) + 1))

    if numbers != expected:
        incomplete.append((key, numbers))

# 4. 선수별 챔피언 기록
players = df[df['position'] != 'team']

champions_by_game = (
    players.groupby('gameid')['champion']
    .apply(set)
    .to_dict()
)

# 5. 시리즈 내 챔피언 재사용 검사
repeats = Counter()

for key, group in series_groups:
    group = group.sort_values('game')

    used = set()

    for _, row in group.iterrows():
        current = champions_by_game[row['gameid']]

        duplicated = current & used

        if duplicated:
            repeats[(row['year'], row['split'])] += 1

        used.update(current)

# 6. 검증 결과
print('===== LCK 시리즈 검증 =====')
print('전체 세트:', len(games_df))
print('시리즈 후보:', series_count)
print('시리즈 크기 분포:', dict(sorted(series_sizes.items())))

print('\n===== 세트 번호 예외 =====')
print('예외 건수:', len(incomplete))

for key, numbers in incomplete:
    print(key, '/ 확인된 세트:', numbers)

print('\n===== 챔피언 재사용 =====')

for (year, split), count in sorted(repeats.items()):
    print(year, split, '/ 재사용 발생 세트:', count)

print('\n검증 완료')
