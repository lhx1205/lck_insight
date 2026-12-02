
import requests
import pandas as pd
import zipfile
import json
import re
import time
from pathlib import Path
from bs4 import BeautifulSoup

# 1. 경로 설정
BASE = Path(__file__).resolve().parent.parent
ZIP_PATH = BASE / 'data/LCK/LCK_2024_2026_filtered.zip'
SAVE_DIR = BASE / 'data/riot/patch_notes'

SAVE_DIR.mkdir(parents=True, exist_ok=True)

# 2. LCK CSV에서 패치 버전 수집
patches = set()

with zipfile.ZipFile(ZIP_PATH) as z:
    for filename in z.namelist():
        if not filename.lower().endswith('.csv'):
            continue

        df = pd.read_csv(
    z.open(filename),
    dtype={'patch': str},
    low_memory=False
)

        for value in df['patch'].dropna().unique():
            patch = str(value).strip()

            # 숫자 형태의 패치만 사용
            if re.fullmatch(r'\d+\.\d+', patch):
                patches.add(patch)

# 3. CSV 패치 표기를 공식 패치 표기로 변환
def convert_patch(patch):
    major, minor = map(int, patch.split('.'))

    if major == 14:
        return f'14.{minor}'
    elif major == 15:
        return f'25.{minor}'
    elif major == 16:
        return f'26.{minor}'

    return None

official_patches = sorted(
    {
        converted
        for patch in patches
        if (converted := convert_patch(patch)) is not None
    },
    key=lambda x: tuple(map(int, x.split('.')))
)

print('LCK 패치 버전 수:', len(official_patches))
print('패치 목록:', official_patches)

# 4. 공식 URL 후보 생성

# 4. 공식 URL 후보 생성
def get_urls(patch):
    base = 'https://www.leagueoflegends.com/ko-kr/news/game-updates/'

    special_urls = {
        '14.13': 'lol-patch-14-13-notes/',
        '25.1': 'patch-25-s1-1-notes/',
        '25.2': 'patch-25-s1-2-notes/',
        '25.3': 'patch-2025-s1-3-notes/',
        '25.6': 'patch-25-06-notes/',
        '25.7': 'patch-25-07-notes/',
        '25.8': 'patch-25-08-notes/',
        '25.9': 'patch-25-09-notes/'
    }

    if patch in special_urls:
        return [base + special_urls[patch]]

    major, minor = patch.split('.')

    return [
        f'{base}patch-{major}-{minor}-notes/',
        f'{base}league-of-legends-patch-{major}-{minor}-notes/'
    ]


headers = {
    'User-Agent': 'LCKInsightDataResearch/1.0 (educational project)'
}

success = []
failed = []
skipped = []

# 5. 패치 노트 수집
for patch in official_patches:
    file_path = SAVE_DIR / f'patch_{patch}.json'

    # 기존 파일 확인
    if file_path.exists():
        try:
            with open(file_path, encoding='utf-8') as f:
                saved = json.load(f)

            if saved.get('content') and saved.get('url'):
                print(f'이미 수집됨: {patch}')
                skipped.append(patch)
                continue
        except (OSError, ValueError):
            pass

    collected = False

    for url in get_urls(patch):
        try:
            response = requests.get(
                url,
                headers=headers,
                timeout=20
            )
            response.raise_for_status()

            soup = BeautifulSoup(response.text, 'html.parser')

            # 제목 확인
            heading = soup.select_one('h1')

            if heading is None:
                continue

            title = heading.get_text(' ', strip=True)

            # 다른 패치 문서가 섞이지 않도록 확인
            
            # 패치별 공식 명칭 차이 처리
            major, minor = patch.split('.')

            if major == '25' and int(minor) <= 3:
                valid_names = [
                    f'2025.S1.{int(minor)}',
                    f'25.S1.{int(minor)}'
                ]
            else:
                valid_names = [
                    patch,
                    f'{major}.{int(minor):02d}'
                ]

            # 제목이 해당 패치인지 확인
            if not any(name.lower() in title.lower() for name in valid_names):
                print(f'제목 불일치: {patch} / {title}')
                continue


            # 본문 영역 찾기
            article = soup.select_one('article')

            if article is None:
                article = soup.select_one('main')

            if article is None:
                continue

            for tag in article.select(
                'script, style, nav, footer'
            ):
                tag.decompose()

            content = article.get_text('\n', strip=True)

            if len(content) < 1000:
                continue

            # JSON 저장
            patch_data = {
                'patch': patch,
                'title': title,
                'source': 'Riot Games',
                'url': url,
                'language': 'ko-KR',
                'content': content
            }

            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(
                    patch_data,
                    f,
                    ensure_ascii=False,
                    indent=4
                )

            print(f'수집 성공: {patch} ({len(content)}자)')
            success.append(patch)
            collected = True
            break

        except (requests.RequestException, ValueError) as e:
            print(f'요청 확인 필요: {patch} / {e}')

        finally:
            time.sleep(1)

    if not collected:
        print(f'수집 실패: {patch}')
        failed.append(patch)

# 6. 결과 출력
print('\n===== 전체 패치 노트 수집 결과 =====')
print('수집 대상:', len(official_patches))
print('새로 수집:', len(success))
print('기존 파일:', len(skipped))
print('수집 실패:', len(failed))
print('실패 목록:', failed)
print('확보한 파일 수:', len(success) + len(skipped))
