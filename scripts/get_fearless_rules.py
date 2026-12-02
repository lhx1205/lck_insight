
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
SAVE_DIR = BASE / 'data/riot/fearless'
SAVE_DIR.mkdir(parents=True, exist_ok=True)

documents = [
    {
        "id": "fearless_lck_2025_intro",
        "title": "2025 LCK 대회 방식 개편",
        "source": "LCK / LoL Esports",
        "published_date": "2024-10-29",
        "url": "https://lolesports.com/ko-KR/news/2025-lck-new-format/",
        "year": 2025,
        "event": "LCK Cup",
        "content": (
            "2025년 LCK 컵에서 피어리스 드래프트를 도입한다. "
            "같은 시리즈에서 이전 세트에 양 팀이 선택한 챔피언은 "
            "이후 세트에서 양 팀 모두 사용할 수 없다."
        )
    },
    {
        "id": "fearless_2025_expansion",
        "title": "Fearless Draft Takes Over 2025",
        "source": "LoL Esports",
        "published_date": "2025-03-16",
        "url": "https://lolesports.com/en-PH/news/fearless-draft-takes-over-2025",
        "year": 2025,
        "event": "Regional Leagues / International Events",
        "content": (
            "LoL Esports는 2025년 첫 번째 시즌과 "
            "First Stand에서 사용한 피어리스 드래프트를 "
            "이후 지역 리그와 국제대회로 확대한다고 발표했다. "
            "이전 세트에서 선택한 챔피언은 같은 시리즈의 "
            "이후 세트에서 양 팀 모두 사용할 수 없다."
        )
    }
]

output = {
    "document_type": "official_rule_summaries",
    "documents": documents
}

path = SAVE_DIR / 'fearless_rules.json'

with open(path, 'w', encoding='utf-8') as f:
    json.dump(output, f, ensure_ascii=False, indent=4)

print('===== 피어리스 규칙 자료 저장 =====')
print('저장된 공식 자료:', len(documents))
print('저장 위치:', path)

for doc in documents:
    print('문서:', doc['title'])
    print('출처:', doc['url'])
