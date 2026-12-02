#!/usr/bin/env python3
"""05-6A: offline question routing, without RAG / API calls or source data writes.

From repository root:
  python scripts/05_6A_question_router.py --self-test
  python scripts/05_6A_question_router.py --question "2025년 페이커의 챔피언 사용 현황은?"

This is an intent/entity routing diagnostic, NOT a grounded answer generator.
"""
import argparse
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULE = re.compile(r"피어리스|fearless|드래프트|draft|규정|규칙|룰|적용 시점|시행", re.I)
PATCH = re.compile(r"패치|patch|너프|버프|상향|하향", re.I)
STATS = re.compile(r"승률|픽률|픽\s*횟수|출전|성적|통계|활용|사용\s*(?:현황|빈도|횟수)|kda|(?<![가-힣])킬(?:수| 수)?(?![가-힣])|데스|어시스트|비교|변화|기록|몇\s*번|몇\s*회", re.I)


def words_match(text, term):
    """Prevent substring matches in English identifiers and Korean words."""
    if not term or len(term.strip()) < 2:
        return False
    pattern = r'(?<![\w가-힣])' + re.escape(term.strip()) + r'(?![\w가-힣])'
    # Allow Korean particles after the name: '페이커의', 'T1의'.
    if re.search(pattern, text, flags=re.I):
        return True
    return bool(re.search(r'(?<![\w가-힣])' + re.escape(term.strip()) +
                          r'(?:의|은|는|이|가|을|를|에서|에게|와|과|도|만)(?![가-힣])', text, re.I))


def load_aliases(root):
    import pandas as pd
    manifest_path = root / 'data/processed/04_4_official_manifest.jsonl'
    player_path = root / 'data/processed/lck_players_clean.csv'
    team_path = root / 'data/processed/lck_teams_clean.csv'
    for p in (manifest_path, player_path, team_path):
        if not p.is_file():
            raise FileNotFoundError(f'필수 기존 파일 누락: {p.relative_to(root)}')
    champs = {}
    for line in manifest_path.read_text(encoding='utf-8-sig').splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get('document_type') != 'champion_detail':
            continue
        cid = rec.get('champion_id')
        if not cid:
            continue
        names = {cid}
        ko = str(rec.get('title') or '').split(' 챔피언')[0].strip()
        if ko and len(ko) <= 30:
            names.add(ko)
        champs[cid] = names
    players = pd.read_csv(player_path, usecols=['playerid', 'playername'], dtype='string').dropna().drop_duplicates()
    teams = pd.read_csv(team_path, usecols=['teamid', 'teamname'], dtype='string').dropna().drop_duplicates()
    def name_map(df, key, value):
        out = {}
        for id_, name in df[[key, value]].itertuples(index=False, name=None):
            name = str(name).strip()
            if len(name) >= 2:
                out.setdefault(str(id_), set()).add(name)
        return out
    return champs, name_map(players, 'playerid', 'playername'), name_map(teams, 'teamid', 'teamname')


def extract(question, aliases):
    result = []
    for ident, names in aliases.items():
        matched = [n for n in names if words_match(question, n)]
        if matched:
            result.append({'id': ident, 'matched_name': sorted(matched, key=lambda x: (-len(x), x))[0]})
    return sorted(result, key=lambda r: (r['matched_name'].casefold(), r['id']))


def route(question, catalogs):
    if not question or not question.strip():
        raise ValueError('질문을 입력해야 합니다.')
    champs, players, teams = catalogs
    found = {'champions': extract(question, champs), 'players': extract(question, players), 'teams': extract(question, teams)}
    rule, patch, stats = bool(RULE.search(question)), bool(PATCH.search(question)), bool(STATS.search(question))
    has_entities = any(found.values())
    if (len(found['champions']) > 1 or len(found['players']) > 1 or len(found['teams']) > 1):
        kind = 'multiple_entities_review'
    elif (found['players'] or found['teams']) and (rule or patch or found['champions']):
        kind = 'mixed'
    elif found['players']:
        kind = 'player_stats'
    elif found['teams']:
        kind = 'team_stats'
    elif found['champions'] and (rule or patch or stats):
        kind = 'champion_mixed' if stats or rule or patch else 'champion_knowledge'
    elif found['champions']:
        kind = 'champion_knowledge'
    elif rule and patch:
        kind = 'official_rule_patch'
    elif rule:
        kind = 'official_rule'
    elif patch:
        kind = 'official_patch'
    elif stats:
        kind = 'stats_target_missing'
    else:
        kind = 'unclassified'
    # No implicit default champion. Unknown entities are not resolved by guessing.
    return {'question': question, 'route': kind, 'entities': found,
            'signals': {'rule': rule, 'patch': patch, 'stats': stats},
            'requires_champion_id': kind.startswith('champion_'),
            'manual_review': kind in {'multiple_entities_review','stats_target_missing','unclassified'},
            'note': '분류·대상 식별만 수행했으며 CSV 집계, 문서 검색, 답변 생성은 수행하지 않았습니다.'}


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--self-test', action='store_true')
    mode.add_argument('--question', type=str)
    args = parser.parse_args()
    catalogs = load_aliases(ROOT)
    if args.self_test:
        cases = [
            ('아지르의 스킬을 알려줘', 'champion_knowledge'),
            ('2025 LCK Cup 피어리스 드래프트 규칙은?', 'official_rule'),
            ('2026년 패치 변경 사항은?', 'official_patch'),
            ('2025년 승률을 알려줘', 'stats_target_missing'),
            ('아지르의 패치 변경과 피어리스 규칙을 설명해줘', 'champion_mixed'),
        ]
        results = [route(q,catalogs) for q,_ in cases]
        failures = [{'question':q,'expected':expected,'actual':result['route']} for (q,expected),result in zip(cases,results) if result['route'] != expected]
        result = {'stage':'05-6A','status':'router_self_test_pass' if not failures else 'router_self_test_fail',
                  'checked_at_utc': datetime.now(timezone.utc).isoformat(),
                  'catalog_counts': {'champions':len(catalogs[0]),'players':len(catalogs[1]),'teams':len(catalogs[2])},
                  'tests': results, 'failures': failures,
                  'limitations':['이는 문장 패턴 기반 라우팅 검사로 의도 파악의 정확성을 보증하지 않음',
                                 '동명이인·팀명 변경·한국어 조사·복합 질문은 추가 검증 필요',
                                 'Prompt1/2/3 및 LangGraph, 근거 검색과 GMS 호출은 미실행']}
        path = ROOT / 'reports/05_6A_router_validation.json'
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n', encoding='utf-8')
        print(f"[05-6A] {result['status']}: {len(cases)-len(failures)}/{len(cases)}")
        print(f"[05-6A] catalog: {result['catalog_counts']}")
        print('[05-6A] report: reports/05_6A_router_validation.json')
        if failures:
            raise SystemExit(1)
    else:
        print(json.dumps(route(args.question,catalogs),ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
