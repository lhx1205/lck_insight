"""LCK Insight 03-4: evidence-backed fearless labels; original ZIP read-only.
Place this file in LCK_Insight/scripts and run from project root.
"""
from pathlib import Path
from collections import Counter
from datetime import datetime
import csv, io, json, zipfile

ROOT = Path(__file__).resolve().parent.parent
ZIP = ROOT / 'data' / 'raw' / 'LCK_2024_2026_filtered.zip'
RULES = ROOT / 'data' / 'processed' / 'fearless_rules_03_4.csv'
OUT = ROOT / 'reports' / '03_4_fearless_validation_report.json'
VALID = {'applied','not_applied','unknown'}

def main():
    if not ZIP.exists() or not RULES.exists():
        raise FileNotFoundError(f'파일 위치 확인: {ZIP} / {RULES}')
    with RULES.open(encoding='utf-8-sig',newline='') as f:
        rules = list(csv.DictReader(f))
    required = {'year','split','playoffs','fearless_status','source_url','source_document_id','effective_from','effective_to'}
    if not rules or not required.issubset(rules[0]):
        raise ValueError('규칙표 헤더 또는 레코드 누락')
    rule_index, conflicts = {}, []
    for r in rules:
        key=(r['year'].strip(),r['split'].strip(),r['playoffs'].strip())
        if key in rule_index: conflicts.append({'key':key,'reason':'duplicate rule'})
        if r['fearless_status'] not in VALID: conflicts.append({'key':key,'reason':'invalid status'})
        if r['fearless_status'] != 'unknown' and not r['source_url']:
            conflicts.append({'key':key,'reason':'non-unknown missing source'})
        rule_index[key]=r
    counts=Counter(); unknown_examples=[]; dates_outside=[]; seen=set()
    with zipfile.ZipFile(ZIP) as z:
        for name in sorted(z.namelist()):
            if not name.lower().endswith('.csv'): continue
            with z.open(name) as raw:
                for row in csv.DictReader(io.TextIOWrapper(raw,encoding='utf-8-sig',newline='')):
                    if row['position']!='team': continue
                    gid=row['gameid']
                    if gid in seen: continue
                    seen.add(gid)
                    key=(row['year'].strip(),row['split'].strip(),row['playoffs'].strip())
                    rule=rule_index.get(key)
                    status=rule['fearless_status'] if rule else 'unknown'
                    counts[(key[0],key[1],key[2],status)]+=1
                    if not rule and len(unknown_examples)<20: unknown_examples.append({'gameid':gid,'key':key})
                    if rule and status!='unknown':
                        date=row['date'][:10]
                        lo,hi=rule['effective_from'],rule['effective_to']
                        if (lo and date<lo) or (hi and date>hi):
                            dates_outside.append({'gameid':gid,'date':date,'key':key,'valid':(lo,hi)})
    rows=[{'year':y,'split':s,'playoffs':p,'fearless_status':st,'sets':n} for (y,s,p,st),n in sorted(counts.items())]
    totals=Counter()
    for r in rows: totals[r['fearless_status']]+=r['sets']
    report={'stage':'03-4','status':'rules_checked_not_series_verified',
            'source_zip':str(ZIP.relative_to(ROOT)),'rules_file':str(RULES.relative_to(ROOT)),
            'total_sets':len(seen),'by_status':dict(totals),'by_group':rows,
            'rule_conflicts':conflicts,'unmatched_rule_examples':unknown_examples,
            'out_of_effective_range_count':len(dates_outside),
            'out_of_effective_range_examples':dates_outside[:20],
            'cautions':['CSV playoffs=1은 세부 대회 명칭을 단독 식별하지 않음',
                        '이 결과는 피어리스 규칙 적용 라벨이며 챔피언 중복 사용 검증 결과가 아님',
                        '03-3 누락 시리즈는 시리즈 순서 기반 분석에서 별도 보류',
                        '규칙표 근거는 링크 및 해당 시기 버전 검토가 전제']}
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print('=== LCK Insight 03-4 피어리스 적용표 점검 ===')
    print('세트:',len(seen),' 상태:',dict(totals))
    for r in rows: print(f"{r['year']} | {r['split']:<12} | playoffs={r['playoffs']} | {r['fearless_status']:<11} | {r['sets']} 세트")
    print('규칙 중복/오류:',len(conflicts),'미분류 예시:',len(unknown_examples),'기간 벗어남:',len(dates_outside))
    print('리포트:',OUT)

if __name__=='__main__': main()
