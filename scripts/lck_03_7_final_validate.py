"""LCK Insight 03-7 final independent checks. Read-only, stdlib.
Run from project root: python scripts/lck_03_7_final_validate.py
Does not regenerate/change CSVs. Reports pass/fail and outstanding evidence limits.
"""
from __future__ import annotations
import csv, io, json, zipfile, hashlib
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
RAW=ROOT/'data/raw/LCK_2024_2026_filtered.zip'
DATA=ROOT/'data/processed'
REPORTS=ROOT/'reports'
FILES=('2024_LCK_only.csv','2025_LCK_only.csv','2026_LCK_only.csv')
ERRORS=[]; CHECKS={}; SAMPLES=[]

def read_csv(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f); return list(r),list(r.fieldnames or [])

def require(label,condition,details=''):
    CHECKS[label]=bool(condition)
    if not condition: ERRORS.append(f'{label}: {details}')

def d(v): return Decimal(str(v))
def fmt_pct(a,b): return str((d(a)*100/d(b)).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)) if b else ''
def fmt_kda(k,de,a): return str(((k+a)/de).quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)) if de else ''
def index(rows,keys,name):
    out={}; duplicates=0
    for r in rows:
        k=tuple(r.get(x,'') for x in keys)
        if k in out: duplicates+=1
        out[k]=r
    require(f'{name}_unique_keys', duplicates==0, f'{duplicates} duplicates')
    return out

def main():
    needed=[RAW, DATA/'lck_players_clean.csv',DATA/'lck_teams_clean.csv',DATA/'lck_games_clean.csv',DATA/'lck_series_clean.csv',DATA/'lck_player_summary.csv',DATA/'lck_player_champion_stats.csv',DATA/'fearless_rules_03_4.csv',REPORTS/'03_2_validation_report.json', REPORTS/'03_3_series_report.json',REPORTS/'03_4_fearless_validation_report.json',REPORTS/'03_5_preprocessing_report.json',REPORTS/'03_6_stats_report.json']
    missing=[str(x.relative_to(ROOT)) for x in needed if not x.is_file()]
    if missing: raise FileNotFoundError('필수 파일 누락: '+', '.join(missing))
    source_hash=hashlib.sha256(RAW.read_bytes()).hexdigest()
    original=[]; orig_cols=None
    with zipfile.ZipFile(RAW) as z:
        require('raw_zip_members',set(z.namelist())==set(FILES),str(z.namelist()))
        for fname in FILES:
            with z.open(fname) as f:
                dr=csv.DictReader(io.TextIOWrapper(f,encoding='utf-8-sig',newline=''))
                if orig_cols is None: orig_cols=list(dr.fieldnames or [])
                require('raw_schema_'+fname,list(dr.fieldnames or [])==orig_cols)
                original.extend(list(dr))
    players,pc=read_csv(DATA/'lck_players_clean.csv')
    teams,tc=read_csv(DATA/'lck_teams_clean.csv')
    games,gc=read_csv(DATA/'lck_games_clean.csv')
    series,sc=read_csv(DATA/'lck_series_clean.csv')
    overview,oc=read_csv(DATA/'lck_player_summary.csv')
    champ,cc=read_csv(DATA/'lck_player_champion_stats.csv')
    rules,_=read_csv(DATA/'fearless_rules_03_4.csv')
    rep={n:json.loads((REPORTS/(f'03_{n}_'+({'2':'validation_report','3':'series_report','4':'fearless_validation_report','5':'preprocessing_report','6':'stats_report'}[n])+'.json')).read_text(encoding='utf-8-sig')) for n in ('2','3','4','5','6')}
    require('row_counts',(len(original),len(players),len(teams),len(games),len(series))==(18468,15390,3078,1539,593),str((len(original),len(players),len(teams),len(games),len(series))))
    require('original_columns_preserved',set(orig_cols).issubset(pc) and set(orig_cols).issubset(tc))
    ori_idx=index(original,('gameid','participantid'),'raw')
    joined_idx=index(players+teams,('gameid','participantid'),'clean')
    require('original_vs_clean_keys',ori_idx.keys()==joined_idx.keys())
    altered=[]
    for key,orig in ori_idx.items():
        clean=joined_idx.get(key)
        if clean is None: continue
        different=[col for col in orig_cols if orig[col]!=clean.get(col)]
        if different and len(altered)<10: altered.append({'gameid':key[0],'participantid':key[1],'columns':different})
    require('original_values_unchanged',not altered, str(altered[:3]))
    require('player_team_split',all(r['position'] in ('top','jng','mid','bot','sup') for r in players) and all(r['position']=='team' for r in teams))
    game_idx=index(games,('gameid',),'games')
    series_idx=index(series,('series_id',),'series')
    mapping=rep['2']['champion_mapping']['all']
    bad_map=[r['gameid'] for r in players if not (r['champion'] in mapping and r['champion_id']==mapping[r['champion']]['champion_id'] and r['champion_key']==mapping[r['champion']]['champion_key'] and r['item_id']=='champion:'+r['champion_id'])]
    require('champion_id_item_mapping',not bad_map,str(bad_map[:5]))
    rule_idx={(r['year'],r['split'],r['playoffs']):r for r in rules}
    require('rule_unique_keys',len(rule_idx)==len(rules))
    bad_rules=[]; bad_series=[]; applied=Counter(); statuses=Counter()
    for g in games:
        rule=rule_idx.get((g['year'],g['split'],g['playoffs']))
        if not rule or g['fearless_status']!=rule['fearless_status'] or g['source_document_id']!=rule['source_document_id'] or g['source_url']!=rule['source_url'] or (rule['effective_from'] and g['date'][:10]<rule['effective_from']) or (rule['effective_to'] and g['date'][:10]>rule['effective_to']):bad_rules.append(g['gameid'])
        sid=g['series_id']; sr=series_idx.get((sid,))
        if not sr or sr['fearless_status']!=g['fearless_status'] or sr['series_validation_status']!=g['series_validation_status'] or sr['eligible_for_series_analysis']!=g['eligible_for_series_analysis'] or g['game_order'] not in sr['game_numbers'].split('|') or g['gameid'] not in sr['gameids'].split('|'):bad_series.append(g['gameid'])
        applied[g['fearless_status']]+=1
    require('rules_match_all_games',not bad_rules,str(bad_rules[:5]))
    require('series_match_all_games',not bad_series,str(bad_series[:5]))
    require('fearless_set_totals',dict(applied)=={'applied':1057,'not_applied':482},str(dict(applied)))
    incomplete=[s for s in series if s['series_validation_status']=='incomplete']
    require('incomplete_series_preserved',len(incomplete)==1 and incomplete[0]['gameids']=='LOLTMNT02_444730' and incomplete[0]['eligible_for_series_analysis']=='0')
    require('series_eligibility_rule',all(s['eligible_for_series_analysis']==('1' if s['fearless_status']=='applied' and s['series_validation_status']=='provisional_complete' else '0') for s in series))
    bad_meta=[]
    for r in players+teams:
        g=game_idx.get((r['gameid'],))
        if not g or any(r[k]!=g[k] for k in ('series_id','game_order','fearless_status','series_validation_status','eligible_for_series_analysis','source_document_id','source_url')):
            if len(bad_meta)<5:bad_meta.append(r['gameid'])
    require('clean_player_team_game_metadata',not bad_meta,str(bad_meta))
    # Independently recompute ALL player aggregates directly from ORIGINAL ZIP, not from cleaned CSV or 03-6 implementation.
    byplayer=defaultdict(list); bychamp=defaultdict(list)
    for r in original:
        if r['position']=='team':continue
        pid=r['playerid']; cid=mapping[r['champion']]['champion_id']
        byplayer[pid].append(r); bychamp[(pid,cid)].append(r)
    oi=index(overview,('playerid',),'summary')
    ci=index(champ,('playerid','champion_id'),'champion_stats')
    require('summary_player_coverage',set(oi)=={(x,) for x in byplayer})
    require('champion_stats_coverage',set(ci)==set(bychamp))
    mismatches=[]
    def compare(row,expected,kind,key):
        if row is None:
            if len(mismatches)<15:mismatches.append({'kind':kind,'key':str(key),'issue':'missing row'})
            return
        different={k:{'expected':str(v),'actual':str(row.get(k))} for k,v in expected.items() if str(row.get(k))!=str(v)}
        if different and len(mismatches)<15:mismatches.append({'kind':kind,'key':str(key),'different':different})
    def total(rs,k):return sum((d(r[k]) for r in rs),Decimal(0))
    for pid,rr in byplayer.items():
        n=len(rr); w=sum(int(r['result']) for r in rr); k=total(rr,'kills'); de=total(rr,'deaths'); a=total(rr,'assists')
        compare(oi.get((pid,)),{'games':n,'wins':w,'losses':n-w,'win_rate_pct':fmt_pct(w,n),'unique_champion_count':len({mapping[r['champion']]['champion_id'] for r in rr}),'kills':str(k),'deaths':str(de),'assists':str(a),'kda':fmt_kda(k,de,a),'kda_note':'zero_deaths' if de==0 else ''},'player',pid)
    for (pid,cid),rr in bychamp.items():
        n=len(rr); w=sum(int(r['result']) for r in rr); k=total(rr,'kills'); de=total(rr,'deaths'); a=total(rr,'assists')
        compare(ci.get((pid,cid)),{'picks':n,'wins':w,'losses':n-w,'win_rate_pct':fmt_pct(w,n),'pick_share_pct':fmt_pct(n,len(byplayer[pid])),'player_total_games':len(byplayer[pid]),'kills':str(k),'deaths':str(de),'assists':str(a),'kda':fmt_kda(k,de,a),'kda_note':'zero_deaths' if de==0 else ''},'champion',(pid,cid))
    require('independent_stats_recalculation',not mismatches,str(mismatches[:3]))
    # Deterministic concrete sample: Faker if present, otherwise highest-game player.
    named=[pid for pid,rr in byplayer.items() if any(r['playername'].casefold()=='faker' for r in rr)]
    pid=named[0] if named else max(byplayer,key=lambda p:len(byplayer[p]))
    sample_champs=sorted(((cid,len(rr)) for (p,cid),rr in bychamp.items() if p==pid),key=lambda x:(-x[1],x[0]))[:3]
    for cid,n in sample_champs:
        rr=bychamp[(pid,cid)]; SAMPLES.append({'player_name':byplayer[pid][0]['playername'],'playerid':pid,'champion_id':cid,'raw_picks':n,'raw_wins':sum(int(x['result']) for x in rr),'output_picks':ci[(pid,cid)]['picks'],'output_wins':ci[(pid,cid)]['wins']})
    require('prior_report_totals',rep['5']['output_counts']=={'lck_players_clean.csv':len(players),'lck_teams_clean.csv':len(teams),'lck_games_clean.csv':len(games),'lck_series_clean.csv':len(series)} and rep['6']['totals']['total_picks']==len(players) and rep['6']['totals']['total_wins']==sum(int(r['result']) for r in players))
    pending=['593개 그룹은 날짜·팀 기반 임시 시리즈이며 전부 공식 매치 ID로 대조하지 않았음','2026-08-01 Gen.G vs Dplus Kia 시리즈는 원본 1세트가 없어 시리즈 순서 분석에서 제외','2026 Cup 등 피어리스 규칙 원문/시점별 버전 최종 증빙 보완 필요','2024~2026 CSV는 확보 범위이며 리그 전체 경기 완전 수록 증명은 아님','03-7은 데이터 검증이고 RAG 색인·LangGraph·UI의 F2001~F2012 통과 증거가 아님']
    output={'stage':'03-7','status':'local_checks_passed_with_pending_evidence' if all(CHECKS.values()) else 'failed','checks':CHECKS,'failed_checks':ERRORS,'sample_comparisons':SAMPLES,'row_counts':{'raw':len(original),'players':len(players),'teams':len(teams),'games':len(games),'provisional_series':len(series),'player_summary':len(overview),'player_champion_stats':len(champ)},'raw_zip_sha256':source_hash,'pending':pending,'notes':'No CSV modified. The report records reproducible integrity and independent statistical checks, not official match/rule verification.'}
    REPORTS.mkdir(parents=True,exist_ok=True)
    dest=REPORTS/'03_7_final_validation_report.json'
    dest.write_text(json.dumps(output,indent=2,ensure_ascii=False),encoding='utf-8')
    print('=== LCK Insight 03-7 최종 데이터 검증 ===')
    print('검증:',sum(CHECKS.values()),'/',len(CHECKS),'통과 | 실패:',len(ERRORS))
    print('원본 행:',len(original),'| 선수:',len(players),'| 팀:',len(teams),'| 세트:',len(games),'| 임시 시리즈:',len(series))
    for s in SAMPLES:print('표본:',s['player_name'],s['champion_id'],f"픽 {s['raw_picks']}={s['output_picks']}",f"승 {s['raw_wins']}={s['output_wins']}")
    if ERRORS:
        for err in ERRORS[:10]: print('실패:',err)
    print('남은 공식 검증 과제:',len(pending),'항목')
    print('보고서:',dest)
    if ERRORS:raise SystemExit(1)

if __name__=='__main__':main()
