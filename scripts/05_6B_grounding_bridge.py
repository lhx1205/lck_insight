#!/usr/bin/env python3
"""05-6B: offline, read-only routing -> CSV statistics / official document candidates.

This module does NOT generate an AI answer or certify official applicability.
Run from project root: python scripts/05_6B_grounding_bridge.py --self-test
Or: python scripts/05_6B_grounding_bridge.py --question '2025년 페이커의 승률은?'
Only writes reports/05_6B_bridge_validation.json in --self-test mode.
"""
from __future__ import annotations
import argparse
import importlib.util
import json
import re
from datetime import datetime, timezone
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = Path(__file__).resolve().parent
YEARS = re.compile(r'(?<!\d)(2024|2025|2026)(?!\d)')
NUMERIC = ['result', 'kills', 'deaths', 'assists']


def load_router():
    path = SCRIPT / '05_6A_question_router.py'
    spec = importlib.util.spec_from_file_location('lck_05_6a_router', path)
    if spec is None or spec.loader is None:
        raise RuntimeError('05-6A router module could not be loaded')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_rows(path: Path, kind: str) -> pd.DataFrame:
    if kind == 'player':
        required = {'gameid','playerid','playername','year','split','playoffs','fearless_status','champion_id',*NUMERIC}
        unique = ['gameid','playerid']
    else:
        required = {'gameid','teamid','teamname','year','split','playoffs','fearless_status',*NUMERIC}
        unique = ['gameid','teamid']
    data = pd.read_csv(path, low_memory=False, dtype={'gameid':'string',unique[1]:'string'})
    missing = required - set(data.columns)
    if missing:
        raise ValueError(f'{kind} CSV columns missing: {sorted(missing)}')
    if data[unique].isna().any().any() or data.duplicated(unique).any():
        raise ValueError(f'{kind} CSV has duplicate/missing game/entity pairs')
    for col in NUMERIC:
        data[col] = pd.to_numeric(data[col],errors='coerce')
    if data[NUMERIC].isna().any().any() or not data['result'].isin((0,1)).all() or (data[['kills','deaths','assists']] < 0).any().any():
        raise ValueError(f'{kind} CSV contains invalid numeric values')
    data['year'] = pd.to_numeric(data['year'], errors='coerce')
    if data['year'].isna().any():
        raise ValueError('Invalid year')
    return data


def requested_filters(question: str) -> dict:
    years = sorted({int(m) for m in YEARS.findall(question)})
    # Do not infer a split from 'LCK' or arbitrary string substrings.
    split_words = [('Cup',r'(?i)\b(?:lck\s*)?cup\b|컵'),('Spring',r'(?i)\bspring\b|스프링'),('Summer',r'(?i)\bsummer\b|서머'),
                   ('Rounds 1-2',r'(?i)rounds?\s*1\s*[-~]\s*2|1\s*[-~]\s*2\s*라운드'),
                   ('Rounds 3-4',r'(?i)rounds?\s*3\s*[-~]\s*4|3\s*[-~]\s*4\s*라운드'),
                   ('Rounds 3-5',r'(?i)rounds?\s*3\s*[-~]\s*5|3\s*[-~]\s*5\s*라운드')]
    splits = [label for label,pat in split_words if re.search(pat, question)]
    if re.search(r'(?i)\bplayoffs?\b|플레이오프',question):
        stage = 'playoffs'
    elif re.search(r'정규\s*시즌',question):
        stage = 'regular'
    else:
        stage = None
    # No implicit fearless filter from words like 'after' or mere mention of 2025.
    fearless = None
    if re.search(r'피어리스\s*(미적용|비적용)|피어리스가\s*적용되지',question):
        fearless = 'not_applied'
    elif re.search(r'피어리스\s*(적용|도입)\s*(확인|경기|된)',question):
        fearless = 'applied'
    return {'years':years,'splits':splits,'stage':stage,'fearless_status':fearless}


def filtered_rows(data: pd.DataFrame, ident_col: str, ident: str, filters: dict) -> pd.DataFrame:
    view = data.loc[data[ident_col].astype('string') == ident].copy()
    if filters['years']:
        view = view.loc[view['year'].isin(filters['years'])]
    if filters['splits']:
        view = view.loc[view['split'].astype(str).isin(filters['splits'])]
    if filters['stage']:
        numeric = pd.to_numeric(view['playoffs'],errors='coerce')
        view = view.loc[numeric.eq(1 if filters['stage']=='playoffs' else 0)]
    if filters['fearless_status']:
        view = view.loc[view['fearless_status'] == filters['fearless_status']]
    return view


def calculate_stats(data: pd.DataFrame, kind: str, entity: dict, question: str) -> dict:
    col = 'playerid' if kind == 'player' else 'teamid'
    filters = requested_filters(question)
    view = filtered_rows(data,col,entity['id'],filters)
    games, wins = len(view), int(view['result'].sum())
    deaths = float(view['deaths'].sum())
    kda = (float(view['kills'].sum()+view['assists'].sum())/deaths) if deaths else None
    out = {'source_type':'csv_computed_statistics','source_provider':"Oracle's Elixir",'source_file':f'data/processed/lck_{"players" if kind=="player" else "teams"}_clean.csv',
           'entity_type':kind,'entity_id':entity['id'],'matched_name':entity['matched_name'],
           'filters':filters,'row_unit':'player_game' if kind=='player' else 'team_game',
           'games':games,'wins':wins,'losses':games-wins,'win_rate_pct':round(100*wins/games,4) if games else None,
           'kda':round(kda,4) if kda is not None else None,
           'fearless_unknown_games':int(view['fearless_status'].fillna('unknown').eq('unknown').sum()),
           'status':'computed' if games else 'no_matching_rows',
           'formulae':{'win_rate_pct':'wins / games * 100','kda':'(sum(kills) + sum(assists)) / sum(deaths); null if zero'}}
    if kind == 'player':
        champ = view['champion_id'].dropna().astype(str)
        out['unique_champions'] = int(champ[champ.str.len()>0].nunique())
        grouped = view.groupby('champion_id', dropna=True).agg(picks=('gameid','size'),wins=('result','sum')).reset_index()
        grouped = grouped.sort_values(['picks','wins','champion_id'],ascending=[False,False,True]).head(10)
        out['top_champions'] = [{'champion_id':str(x.champion_id),'picks':int(x.picks),'wins':int(x.wins)} for x in grouped.itertuples(index=False)]
    return out


def official_candidates(manifest: list[dict], route: str, question: str) -> dict:
    """Deterministic local candidates only; never treated as Prompt2 approval."""
    filters = requested_filters(question)
    year_filter = set(filters['years'])
    records = []
    if route in ('official_rule','official_rule_patch'):
        for item in manifest:
            if item.get('document_type') == 'fearless_summary':
                records.append(item)
    if route in ('official_patch','official_rule_patch'):
        # A general year request doesn't identify the relevant game patch: do not
        # silently select one among 37 snapshots.
        patch_nums = re.findall(r'(?<!\d)(?:1[4-6]|2[4-6])\.\d{1,2}(?!\d)', question)
        if patch_nums:
            records.extend(x for x in manifest if x.get('document_type')=='patch_note'
                           and str(x.get('patch_version','')) in patch_nums)
    unique = {x['document_id']:x for x in records}
    candidates = [{'document_id':x['document_id'],'title':x.get('title'),
                   'document_type':x.get('document_type'),'source_url':x.get('source_url'),
                   'source_kind':x.get('source_kind'),'year':x.get('year'),
                   'patch_version':x.get('patch_version')} for x in unique.values()]
    return {'source_type':'official_document_candidate_metadata','status':'candidates_only_unapproved',
            'candidate_documents':candidates, 'requested_years':sorted(year_filter),
            'limitations':['후보 문서는 답변 근거로 승인되지 않았습니다.',
                           '공식 발표 요약은 공식 규정 전문이나 경기별 적용 근거가 아닙니다.',
                           '명시된 정확한 패치 버전이 없으면 연도만으로 패치 문서를 임의 선정하지 않습니다.',
                           'Prompt2 승인·Chroma 근거 검색·시행일 검증은 05-6C에서 처리할 예정입니다.']}


def dispatch(question: str, catalogs, players=None, teams=None, manifest=None) -> dict:
    router = load_router()
    routed = router.route(question,catalogs)
    route = routed['route']
    result = {'stage':'05-6B','route':route,'routing':routed,'status':'pending', 'stats_result':None,'document_candidates':None}
    if route in ('player_stats','team_stats'):
        kind = 'player' if route=='player_stats' else 'team'
        match = routed['entities']['players' if kind=='player' else 'teams']
        if len(match)!=1:
            result['status']='needs_clarification'
        else:
            data = players if kind=='player' else teams
            if data is None:
                path = ROOT/'data/processed'/f'lck_{"players" if kind=="player" else "teams"}_clean.csv'
                data = read_rows(path,kind)
            result['stats_result'] = calculate_stats(data,kind,match[0],question)
            result['status'] = result['stats_result']['status']
    elif route in ('official_rule','official_patch','official_rule_patch'):
        if manifest is None:
            path = ROOT/'data/processed/04_4_official_manifest.jsonl'
            manifest = [json.loads(s) for s in path.read_text(encoding='utf-8-sig').splitlines() if s.strip()]
        result['document_candidates'] = official_candidates(manifest,route,question)
        result['status']='needs_approved_retrieval'
    elif route in ('champion_knowledge','champion_mixed'):
        result['status']='defer_existing_champion_rag'
    else:
        result['status']='needs_clarification_or_mixed_handler'
    return result


def self_test():
    router = load_router()
    catalog = ({'Azir':{'아지르','Azir'}},{'player:test':{'페이커'}},{'team:test':{'테스트팀'}})
    pcols = [{'gameid':'g1','playerid':'player:test','playername':'페이커','year':2025,'split':'Cup','playoffs':0,
              'fearless_status':'applied','champion_id':'Azir','result':1,'kills':3,'deaths':1,'assists':7},
             {'gameid':'g2','playerid':'player:test','playername':'페이커','year':2024,'split':'Summer','playoffs':0,
              'fearless_status':'not_applied','champion_id':'Ahri','result':0,'kills':1,'deaths':2,'assists':3}]
    tcols = [{k:v for k,v in row.items() if k not in ('playerid','playername','champion_id')}|{'teamid':'team:test','teamname':'테스트팀'} for row in pcols]
    tests=[]
    def record(name,cond):
        tests.append({'name':name,'passed':bool(cond)})
    p = dispatch('2025년 페이커의 승률을 알려줘', catalog,players=pd.DataFrame(pcols))
    record('player_year_filter', p['status']=='computed' and p['stats_result']['games']==1 and p['stats_result']['wins']==1)
    t = dispatch('2024년 테스트팀의 승률은?',catalog,teams=pd.DataFrame(tcols))
    record('team_year_filter',t['status']=='computed' and t['stats_result']['games']==1 and t['stats_result']['wins']==0)
    r = dispatch('2025 LCK Cup 피어리스 드래프트 규칙은?',catalog,manifest=[{'document_id':'fearless_lck_2025_intro','document_type':'fearless_summary','title':'요약','source_url':'https://example.invalid','source_kind':'official_source_based_summary'}])
    record('rule_no_champion',r['route']=='official_rule' and r['status']=='needs_approved_retrieval' and len(r['document_candidates']['candidate_documents'])==1)
    s = dispatch('2025년 승률은?',catalog)
    record('missing_target_no_guess',s['status']=='needs_clarification_or_mixed_handler' and not s['stats_result'])
    c = dispatch('아지르의 스킬을 알려줘',catalog)
    record('champion_existing_path_preserved',c['status']=='defer_existing_champion_rag')
    patch = dispatch('2026년 패치 변경 사항은?',catalog,manifest=[{'document_id':'patch:26.14','document_type':'patch_note','patch_version':'26.14'}])
    record('year_only_patch_not_invented',patch['status']=='needs_approved_retrieval' and len(patch['document_candidates']['candidate_documents'])==0)
    record('stats_exact_formula', p['stats_result']['kda']==10 and p['stats_result']['win_rate_pct']==100)
    out={'stage':'05-6B','checked_at_utc':datetime.now(timezone.utc).isoformat(),
         'status':'synthetic_checks_pass' if all(x['passed'] for x in tests) else 'synthetic_checks_fail',
         'passed':sum(x['passed'] for x in tests),'total':len(tests),'tests':tests,
         'limitations':['합성 예시 데이터로 함수 검증; 실제 CSV는 --question으로 별도 실행 필요',
                        'Prompt 1/2/3 및 LangGraph API 호출 없음','문서 후보는 승인된 인용 근거가 아님',
                        '피어리스 대회별 적용과 패치 시점은 이 단계에서 검증하지 않음'],
         'writes':['reports/05_6B_bridge_validation.json']}
    path=ROOT/'reports/05_6B_bridge_validation.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[05-6B] {out["status"]}: {out["passed"]}/{out["total"]}')
    print('[05-6B] report: reports/05_6B_bridge_validation.json')
    return all(x['passed'] for x in tests)


def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--self-test',action='store_true')
    group.add_argument('--question')
    args=parser.parse_args()
    if args.self_test:
        if not self_test():
            raise SystemExit(1)
        return
    router=load_router()
    catalogs=router.load_aliases(ROOT)
    result=dispatch(args.question,catalogs)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':
    main()
