
import pandas as pd
import json
import zipfile
import glob
import re

# 1. LCK CSV가 들어 있는 ZIP 파일 찾기
zip_files = glob.glob('data/LCK/LCK_2024_2026_filtered*.zip')
zip_path = zip_files[0]

# 2. CSV 세 개 불러오기
with zipfile.ZipFile(zip_path) as z:
    csv_files = sorted(
        name for name in z.namelist()
        if name.endswith('.csv')
    )

    df = pd.concat(
        [pd.read_csv(z.open(name), low_memory=False)
         for name in csv_files],
        ignore_index=True
    )

# 3. 선수 데이터에서 사용된 챔피언 추출
players = df[df['position'] != 'team']
lck_champions = set(players['champion'].dropna())

# 4. Data Dragon JSON 불러오기
with open('data/riot/champion.json', 'r', encoding='utf-8') as f:
    riot_data = json.load(f)['data']

# 5. 챔피언 이름 비교를 위한 정규화
def normalize(name):
    return re.sub(r'[^a-z0-9]', '', name.lower())

# 6. Riot 챔피언 ID 기준 매칭 테이블
riot_ids = {
    normalize(champion_id): champion_id
    for champion_id in riot_data
}

# Riot에서 다른 ID를 사용하는 챔피언
aliases = {
    'wukong': 'MonkeyKing',
    'renataglasc': 'Renata'
}

# 7. 매칭 결과 확인
matched = {}
unmatched = []

for name in sorted(lck_champions):
    key = normalize(name)

    if key in riot_ids:
        matched[name] = riot_ids[key]
    elif key in aliases and aliases[key] in riot_data:
        matched[name] = aliases[key]
    else:
        unmatched.append(name)

# 8. 결과 출력
print('===== 챔피언 이름 매칭 결과 =====')
print('LCK 챔피언 수:', len(lck_champions))
print('매칭 성공:', len(matched))
print('매칭 실패:', len(unmatched))

print('\n===== 매칭 실패 목록 =====')
for name in unmatched:
    print(name)

print('\n===== 매칭 예시 =====')
for name in list(matched)[:15]:
    champion_id = matched[name]
    korean_name = riot_data[champion_id]['name']
    print(f'{name} → {champion_id} → {korean_name}')
