
import requests
import json
import os
import time

# 1. 기존 챔피언 목록 불러오기
with open('data/riot/champion.json', 'r', encoding='utf-8') as f:
    champions = json.load(f)

# 기존 데이터의 패치 버전 사용
version = champions['version']
champion_list = champions['data']

# 2. 상세 정보를 저장할 딕셔너리
champion_details = {}
failed = []

# 3. 챔피언별 상세 JSON 수집
for champion_id in champion_list:
    url = (
        f'https://ddragon.leagueoflegends.com/cdn/'
        f'{version}/data/ko_KR/champion/{champion_id}.json'
    )

    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status()

        data = response.json()['data'][champion_id]

        # 패시브 스킬 정보
        passive = {
            'name': data['passive']['name'],
            'description': data['passive']['description']
        }

        # Q, W, E, R 스킬 정보
        skills = {}

        for key, spell in zip(['Q', 'W', 'E', 'R'], data['spells']):
            skills[key] = {
                'name': spell['name'],
                'description': spell['description'],
                'cooldown': spell['cooldown'],
                'cost': spell['cost'],
                'costBurn': spell.get('costBurn', '')
            }

        # 챔피언별 데이터 저장
        champion_details[champion_id] = {
            'id': champion_id,
            'name': data['name'],
            'title': data['title'],
            'lore': data['lore'],
            'passive': passive,
            'skills': skills
        }

        print(f"수집 완료: {data['name']}")

    except (requests.RequestException, KeyError, ValueError) as e:
        print(f"수집 실패: {champion_id} / {e}")
        failed.append(champion_id)

    # 서버 요청 간격
    time.sleep(0.2)

# 4. JSON 파일 저장
os.makedirs('data/riot', exist_ok=True)

file_path = 'data/riot/champion_details.json'

with open(file_path, 'w', encoding='utf-8') as f:
    json.dump(
        {
            'version': version,
            'data': champion_details
        },
        f,
        ensure_ascii=False,
        indent=4
    )

# 5. 수집 결과 확인
print('\n===== 수집 결과 =====')
print('패치 버전:', version)
print('전체 챔피언 수:', len(champion_list))
print('상세 정보 수집 성공:', len(champion_details))
print('수집 실패:', len(failed))
print('실패한 챔피언:', failed)
print('저장 위치:', file_path)

# 6. 전체 챔피언 수집 여부 검증
if len(champion_details) == len(champion_list):
    print('모든 챔피언 상세 정보 수집 성공!')
else:
    print('일부 챔피언의 상세 정보를 확인해야 합니다.')
