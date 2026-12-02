
import requests
import json
import os

# 1. 저장할 폴더 생성
os.makedirs('data/riot', exist_ok=True)

# 2. Riot Data Dragon 버전 조회
version_url = 'https://ddragon.leagueoflegends.com/api/versions.json'
versions = requests.get(version_url, timeout=15)
versions.raise_for_status()

version = versions.json()[0]
print('현재 패치 버전:', version)

# 3. 한국어 챔피언 데이터 요청
url = f'https://ddragon.leagueoflegends.com/cdn/{version}/data/ko_KR/champion.json'

response = requests.get(url, timeout=30)
response.raise_for_status()
champions = response.json()

# 4. JSON 파일 저장
file_path = 'data/riot/champion.json'

with open(file_path, 'w', encoding='utf-8') as f:
    json.dump(champions, f, ensure_ascii=False, indent=4)

# 5. 정상 수집 확인
print('수집한 챔피언 수:', len(champions['data']))
print('파일 저장 완료:', file_path)

# 6. 전체 챔피언 정보 확인
for champion in champions['data'].values():
    print(champion['name'], champion['tags'])
