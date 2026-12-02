
import json
import re
import hashlib
import zipfile
from pathlib import Path

import pandas as pd

# 1. 프로젝트 경로
BASE = Path(__file__).resolve().parent.parent

PATCH_DIR = BASE / 'data/riot/patch_notes'
ZIP_PATH = BASE / 'data/LCK/LCK_2024_2026_filtered.zip'
REPORT_PATH = BASE / 'data/riot/patch_validation.csv'

# 2. CSV 패치 번호를 공식 표기로 변환
def convert_patch(value):
    parts = str(value).strip().split('.')

    if len(parts) != 2:
        return None

    try:
        major, minor = map(int, parts)
    except ValueError:
        return None

    if major == 14:
        return f'14.{minor}'
    if major == 15:
        return f'25.{minor}'
    if major == 16:
        return f'26.{minor}'

    return None

# 3. LCK 경기 데이터에서 필요한 패치 추출
required_patches = set()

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
            patch = convert_patch(value)

            if patch:
                required_patches.add(patch)

# 4. JSON 검증
files = sorted(PATCH_DIR.glob('patch_*.json'))
results = []
hashes = {}

required_fields = [
    'patch', 'title', 'source',
    'url', 'language', 'content'
]

keywords = [
    '챔피언', '아이템', '스킬',
    '변경', '조정', '업데이트'
]

for file in files:
    errors = []
    warnings = []

    filename_patch = file.stem.replace('patch_', '', 1)

    try:
        with open(file, encoding='utf-8') as f:
            data = json.load(f)

        # 필수 필드 확인
        for field in required_fields:
            if not data.get(field):
                errors.append(f'{field} 누락')

        patch = str(data.get('patch', ''))
        title = str(data.get('title', ''))
        url = str(data.get('url', ''))
        content = str(data.get('content', ''))

        # 패치 번호 일치 여부
        if patch != filename_patch:
            errors.append('파일명과 패치 번호 불일치')

        # 공식 출처 확인
        if not url.startswith(
            'https://www.leagueoflegends.com/ko-kr/'
        ):
            errors.append('공식 URL 형식 확인 필요')

        if data.get('source') != 'Riot Games':
            errors.append('출처 확인 필요')

        if data.get('language') != 'ko-KR':
            errors.append('언어 설정 확인 필요')

        # 본문 길이 확인
        length = len(content)

        if length < 1000:
            warnings.append('본문이 1000자 미만')

        # 게임 변경 관련 키워드 확인
        found_keywords = [
            word for word in keywords if word in content
        ]

        if not found_keywords:
            warnings.append('게임 변경 관련 키워드 없음')

        # HTML이나 JSON 추출 흔적 확인
        if '<script' in content.lower():
            warnings.append('script 태그 흔적')

        if '__next_data__' in content.lower():
            warnings.append('웹페이지 내부 데이터 흔적')

        # 서로 다른 파일의 본문 중복 확인
        content_hash = hashlib.sha256(
            content.encode('utf-8')
        ).hexdigest()

        if content_hash in hashes:
            warnings.append(
                f'본문 중복: {hashes[content_hash]}'
            )
        else:
            hashes[content_hash] = file.name

        # 제목에 실제 패치 번호가 있는지 확인
        major, minor = patch.split('.') if '.' in patch else ('', '')

        if major == '25' and minor in ['1', '2', '3']:
            title_patterns = [
                f'2025.S1.{minor}',
                f'25.S1.{minor}'
            ]
        elif major and minor:
            title_patterns = [
                f'{major}.{int(minor)}',
                f'{major}.{int(minor):02d}'
            ]
        else:
            title_patterns = []

        if not any(
            re.search(
                rf'(?<![0-9.]){re.escape(p)}(?![0-9])',
                title,
                re.IGNORECASE
            )
            for p in title_patterns
        ):
            warnings.append('제목의 패치 번호 확인 필요')

    except Exception as e:
        patch = filename_patch
        title = ''
        length = 0
        found_keywords = []
        errors.append(str(e))

    # 검증 결과 저장
    if errors:
        status = 'FAIL'
    elif warnings:
        status = 'REVIEW'
    else:
        status = 'PASS'

    results.append({
        'file': file.name,
        'patch': patch,
        'title': title,
        'length': length,
        'keywords': ', '.join(found_keywords),
        'status': status,
        'errors': '; '.join(errors),
        'warnings': '; '.join(warnings)
    })

# 5. CSV와 패치 파일 대응 확인
saved_patches = {
    r['patch']
    for r in results
    if not r['errors']
}

missing = sorted(required_patches - saved_patches)
extra = sorted(saved_patches - required_patches)

# 6. 결과 보고서 저장
report = pd.DataFrame(results)
report.to_csv(
    REPORT_PATH,
    index=False,
    encoding='utf-8-sig'
)

# 7. 최종 결과 출력
print('\n===== 패치 노트 품질 검증 =====')

print('CSV에서 필요한 패치:', len(required_patches))
print('JSON 파일 수:', len(files))

for status in ['PASS', 'REVIEW', 'FAIL']:
    count = sum(r['status'] == status for r in results)
    print(f'{status}: {count}')

print('\n===== 검토 필요 문서 =====')

for r in results:
    if r['status'] != 'PASS':
        print(
            r['file'],
            '|', r['status'],
            '|', r['errors'] or r['warnings']
        )

print('\n===== CSV 대응 검증 =====')
print('누락된 패치:', missing)
print('추가 파일:', extra)

print('\n===== 본문 길이 =====')

if results:
    longest = max(results, key=lambda r: r['length'])
    shortest = min(results, key=lambda r: r['length'])

    print('가장 긴 문서:', longest['file'], longest['length'])
    print('가장 짧은 문서:', shortest['file'], shortest['length'])

print('\n검증 보고서 저장:', REPORT_PATH)
