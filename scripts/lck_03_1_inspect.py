from pathlib import Path
import csv
import json
import sys
import zipfile
from collections import Counter, defaultdict

ROOT = Path(__file__).resolve().parent
ZIP_PATH = ROOT.parent / 'data' / 'raw' / 'LCK_2024_2026_filtered.zip'
EXPECTED = {'2024_LCK_only.csv','2025_LCK_only.csv','2026_LCK_only.csv'}
REQUIRED = {'gameid','year','split','playoffs','date','game','participantid','position','playerid','teamid','champion','result','datacompleteness'}

def main():
    if not ZIP_PATH.is_file():
        sys.exit(f'ZIP not found: {ZIP_PATH}')
    report = {'source': str(ZIP_PATH), 'files': {}, 'issues': []}
    with zipfile.ZipFile(ZIP_PATH) as z:
        names = set(z.namelist())
        if names != EXPECTED:
            report['issues'].append(f'Unexpected ZIP members: {sorted(names ^ EXPECTED)}')
        schemas = []
        for name in sorted(names & EXPECTED):
            with z.open(name) as stream:
                import io
                reader = csv.DictReader(io.TextIOWrapper(stream, encoding='utf-8-sig', newline=''))
                columns = reader.fieldnames or []
                schemas.append(columns)
                missing = sorted(REQUIRED - set(columns))
                if missing:
                    report['issues'].append(f'{name} missing required columns: {missing}')
                    continue
                count=0; game_counts=Counter(); role_counts=Counter(); game_participants=set(); duplicate_count=0
                required_missing=Counter(); split_counts=Counter(); game_order=Counter()
                complete=Counter(); years=Counter()
                for row in reader:
                    count+=1
                    gid=row['gameid']; game_counts[gid]+=1
                    role_counts[row['position']]+=1
                    key=(gid,row['participantid'])
                    if key in game_participants: duplicate_count+=1
                    game_participants.add(key)
                    complete[row['datacompleteness']]+=1
                    years[row['year']]+=1
                    split_counts[f"{row['split']}|playoffs={row['playoffs']}"]+=1
                    if row['position'] != 'team':
                        for field in ('gameid','playerid','teamid','champion','result','game'):
                            if not row[field].strip():required_missing[field]+=1
                    if row['position']=='team' and row['participantid']=='100':
                        game_order[row['game']]+=1
                report['files'][name] = {'rows':count,'columns':len(columns),'unique_games':len(game_counts), 'game_row_counts':dict(sorted(Counter(game_counts.values()).items())), 'position_rows':dict(role_counts), 'duplicate_game_participant': duplicate_count,'missing_required_player_fields':dict(required_missing),'data_completeness':dict(complete),'years':dict(years),'game_order_counts':dict(sorted(game_order.items()))}
                if any(v!=12 for v in game_counts.values()):report['issues'].append(f'{name}: one or more games have !=12 rows')
                if duplicate_count: report['issues'].append(f'{name}: participant duplicate count {duplicate_count}')
        report['same_ordered_columns'] = all(x==schemas[0] for x in schemas) if schemas else False
    out=ROOT/'reports'/'03_1_structure_report.json'
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(report,indent=2,ensure_ascii=False))
    print(f'\nReport saved: {out}')

if __name__=='__main__':main()
