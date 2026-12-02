"""LCK Insight 03-5: verified source data -> four clean CSVs (originals untouched).
Run at LCK_Insight root: python scripts/lck_03_5_build_clean.py
Requires 03-2/03-3 reports and 03-4 rule CSV; fails closed on discrepancies.
"""
from __future__ import annotations
import csv, io, json, os, tempfile, zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ZIP = ROOT/'data/raw/LCK_2024_2026_filtered.zip'
RULES = ROOT/'data/processed/fearless_rules_03_4.csv'
MAPPING_REPORT = ROOT/'reports/03_2_validation_report.json'
SERIES_REPORT = ROOT/'reports/03_3_series_report.json'
OUT_DIR = ROOT/'data/processed'
REPORT = ROOT/'reports/03_5_preprocessing_report.json'
SOURCE_FILES = ('2024_LCK_only.csv','2025_LCK_only.csv','2026_LCK_only.csv')
PLAYER_POS = {'top','jng','mid','bot','sup'}
VALID_STATUS = {'applied','not_applied','unknown'}


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def load_inputs():
    for p in (ZIP,RULES,MAPPING_REPORT,SERIES_REPORT):
        if not p.is_file(): raise FileNotFoundError(f'필수 입력 누락: {p}')
    m = read_json(MAPPING_REPORT)
    s = read_json(SERIES_REPORT)
    if m.get('errors') or m.get('champion_mapping',{}).get('unmatched') or m.get('champion_mapping',{}).get('ambiguous'):
        raise ValueError('03-2 매핑 오류 존재: 해결 후 실행')
    if s.get('structural_problem_count') or s.get('duplicate_participant_count'):
        raise ValueError('03-3 구조 오류 존재: 해결 후 실행')
    mapped = m['champion_mapping']['all']
    with RULES.open(encoding='utf-8-sig',newline='') as f: rules=list(csv.DictReader(f))
    rule_idx={}
    for r in rules:
        key=(r['year'],r['split'],r['playoffs'])
        if key in rule_idx or r['fearless_status'] not in VALID_STATUS:
            raise ValueError(f'03-4 규칙 중복/상태 오류: {key}')
        rule_idx[key]=r
    game_to_series={}
    series_info={}
    exception_ids={x['provisional_series_id'] for x in s.get('anomalies',[])}
    for group in s['groups']:
        sid=group['provisional_series_id']
        if sid in series_info: raise ValueError(f'중복 임시 시리즈 ID: {sid}')
        valid='incomplete' if sid in exception_ids else 'provisional_complete'
        series_info[sid]=(group,valid)
        for game in group['games']:
            gid=game['gameid']
            if gid in game_to_series: raise ValueError(f'중복 세트 시리즈 소속: {gid}')
            game_to_series[gid]=(sid,valid)
    return mapped,rule_idx,game_to_series,series_info,m,s


def write_csv(path,rows,fieldnames):
    path.parent.mkdir(parents=True,exist_ok=True)
    # atomic replacement: never leave partially written CSV on failure
    fd,tmp=tempfile.mkstemp(prefix='.tmp_lck_',suffix='.csv',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fieldnames,extrasaction='ignore')
            w.writeheader();w.writerows(rows)
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def main():
    mapping,rules,game_to_series,series_info,prior_map,prior_series=load_inputs()
    all_rows=[]
    source_cols=None
    with zipfile.ZipFile(ZIP) as zf:
        if set(zf.namelist()) != set(SOURCE_FILES): raise ValueError('ZIP CSV 목록이 03-1과 다름')
        for filename in SOURCE_FILES:
            with zf.open(filename) as fp:
                reader=csv.DictReader(io.TextIOWrapper(fp,encoding='utf-8-sig',newline=''))
                columns=list(reader.fieldnames or [])
                if source_cols is None: source_cols=columns
                elif source_cols!=columns: raise ValueError('연도별 CSV 컬럼 순서 불일치')
                for row in reader:
                    row['_source_file']=filename
                    all_rows.append(row)
    if len(all_rows)!=18468: raise ValueError(f'원본 행 수 변경: {len(all_rows)}')
    game_rows={}
    player_rows=[];team_rows=[]
    status_counter=Counter(); excluded_games=set(); missing_match=[]
    required={'gameid','game','date','year','split','playoffs','teamid','position','champion','playerid','result'}
    if not required.issubset(source_cols): raise ValueError(f'필수 컬럼 없음: {sorted(required-set(source_cols))}')
    per_game=Counter()
    for row in all_rows:
        gid=row['gameid']; per_game[gid]+=1
        if gid not in game_to_series: raise ValueError(f'03-3 시리즈 보고서에 없는 gameid: {gid}')
        sid,series_status=game_to_series[gid]
        rule=rules.get((row['year'],row['split'],row['playoffs']))
        if rule is None:
            status='unknown';doc_id='';source_url=''
            missing_match.append(gid)
        else:
            date=row['date'][:10]
            if (rule['effective_from'] and date<rule['effective_from']) or (rule['effective_to'] and date>rule['effective_to']):
                raise ValueError(f'피어리스 적용 기간 벗어남: {gid}')
            status=rule['fearless_status'];doc_id=rule['source_document_id'];source_url=rule['source_url']
        extra={'source_file':row['_source_file'], 'series_id':sid,'game_order':row['game'],
               'series_validation_status':series_status,'fearless_status':status,
               'source_document_id':doc_id,'source_url':source_url,
               'eligible_for_series_analysis': '1' if series_status=='provisional_complete' and status=='applied' else '0'}
        output={k:v for k,v in row.items() if k!='_source_file'}
        output.update(extra)
        if row['position'] in PLAYER_POS:
            name=row['champion']
            item=mapping.get(name)
            if not item: raise ValueError(f'03-2 매핑에 없는 챔피언: {name}')
            output.update(champion_id=item['champion_id'],champion_key=item['champion_key'],item_id=item['item_id'])
            player_rows.append(output)
        elif row['position']=='team':
            team_rows.append(output)
            if gid not in game_rows:
                keys=['gameid','league','year','split','playoffs','date','game','patch','gamelength']
                game_rows[gid]={k:row[k] for k in keys}
                game_rows[gid].update(extra)
        else: raise ValueError(f'예상 외 position: {row["position"]}')
    if any(count!=12 for count in per_game.values()): raise ValueError('세트별 원본 행 수 비정상')
    if (len(player_rows),len(team_rows),len(game_rows))!=(15390,3078,1539):
        raise ValueError('정제 행 수가 03-2/03-3 기대값과 불일치')
    if set(game_rows)!=set(game_to_series): raise ValueError('03-3 gameid 범위 불일치')
    series_rows=[]
    for sid,(group,valid) in sorted(series_info.items(),key=lambda x:(x[1][0]['year'],x[1][0]['date'],x[0])):
        first_gid=group['games'][0]['gameid']
        status=game_rows[first_gid]['fearless_status']
        if any(game_rows[g['gameid']]['fearless_status']!=status for g in group['games']):
            raise ValueError(f'시리즈 내 규칙 상태 불일치: {sid}')
        row={'series_id':sid,'year':group['year'],'date':group['date'],'split':group['split'],
             'playoffs':group['playoffs'],'team1_id':group['teams'][0]['teamid'],
             'team1_name':group['teams'][0]['name'],'team2_id':group['teams'][1]['teamid'],
             'team2_name':group['teams'][1]['name'],'recorded_games':len(group['games']),
             'game_numbers':'|'.join(str(n) for n in group['game_numbers']),
             'gameids':'|'.join(g['gameid'] for g in group['games']),
             'series_validation_status':valid,'fearless_status':status,
             'eligible_for_series_analysis':'1' if valid=='provisional_complete' and status=='applied' else '0',
             'source_document_id':game_rows[first_gid]['source_document_id'],
             'source_url':game_rows[first_gid]['source_url']}
        series_rows.append(row)
    for g in game_rows.values(): status_counter[g['fearless_status']]+=1
    if (status_counter['applied'],status_counter['not_applied'],status_counter['unknown']) != (1057,482,0):
        raise ValueError(f'03-4 검증 수치와 다름: {dict(status_counter)}')
    suffix=['source_file','series_id','game_order','series_validation_status','fearless_status','source_document_id','source_url','eligible_for_series_analysis']
    plan=[('lck_players_clean.csv',player_rows,source_cols+suffix+['champion_id','champion_key','item_id']),
          ('lck_teams_clean.csv',team_rows,source_cols+suffix),
          ('lck_games_clean.csv',list(game_rows.values()),list(next(iter(game_rows.values())).keys())),
          ('lck_series_clean.csv',series_rows,list(series_rows[0].keys()))]
    for filename,rows,cols in plan:write_csv(OUT_DIR/filename,rows,cols)
    report={'stage':'03-5','status':'generated_pending_user_verification',
            'source_zip':str(ZIP.relative_to(ROOT)),
            'mapping_report':str(MAPPING_REPORT.relative_to(ROOT)),
            'series_report':str(SERIES_REPORT.relative_to(ROOT)),
            'rules_file':str(RULES.relative_to(ROOT)),
            'output_counts':{name:len(rows) for name,rows,_ in plan},
            'fearless_status_by_set':dict(status_counter),
            'series_validation_status_counts':dict(Counter(x['series_validation_status'] for x in series_rows)),
            'series_incomplete':[{k:v for k,v in s.items() if k in ('series_id','date','team1_name','team2_name','game_numbers','gameids')} for s in series_rows if s['series_validation_status']=='incomplete'],
            'unknown_rule_game_count':len(set(missing_match)),
            'riot_version':prior_map.get('riot_version'),
            'warnings':['series_id는 CSV 기반 임시 ID이며 공식 매치 ID가 아님',
                        'eligible_for_series_analysis=1은 구조상 잠정 사용 가능 의미이며 공식 경기별 피어리스 위반 검증을 뜻하지 않음',
                        '원본 숫자/결측을 임의 보정하지 않음',
                        '2026 Cup 등 공식 규정 문서 버전은 별도 최종 검토 대상']}
    REPORT.parent.mkdir(parents=True,exist_ok=True)
    REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('=== LCK Insight 03-5 정제 CSV 생성 ===')
    for name,rows,_ in plan:print(f'{name}: {len(rows):,}행')
    print('피어리스 상태(세트):',dict(status_counter))
    print('불완전 시리즈:',len(report['series_incomplete']))
    print('원본 ZIP 변경 없음 / 기존 결측 보존')
    print('리포트:',REPORT)

if __name__=='__main__':main()
