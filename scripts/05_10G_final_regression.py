"""LCK Insight 05-10G final read-only release preflight.

Run from repository root: python scripts/05_10G_final_regression.py
No GMS calls, no Chroma writes, no source/data changes. Report is written to reports/.
"""
from __future__ import annotations

import ast
import csv
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / 'reports' / '05_10G_final_regression.json'
checks: dict[str, dict] = {}


def record(name: str, status: str, detail: str) -> None:
    checks[name] = {'status': status, 'detail': detail}


def cmd(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(args), cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=15, check=False)


paths = [
    'app.py', '.streamlit/config.toml',
    'ui/player_analysis.py', 'ui/team_analysis.py',
    'ui/champion_fearless.py', 'ui/fearless_insight.py',
    'ui/champion_search.py', 'ui/ai_chat.py',
    'scripts/05_6F_live_grounded_graph.py',
    'scripts/05_6E_rule_evidence_gate.py',
    'scripts/04_10B_generate_grounded_answer.py',
    'data/processed/lck_players_clean.csv',
    'data/processed/lck_teams_clean.csv',
]
missing = [p for p in paths if not (ROOT / p).is_file()]
record('required_files', 'FAIL' if missing else 'PASS', f'missing={missing}')

python_files = [ROOT / p for p in paths if p.endswith('.py')]
syntax_errors = []
for p in python_files:
    if not p.exists():
        continue
    try:
        ast.parse(p.read_text(encoding='utf-8'), filename=str(p))
    except (SyntaxError, UnicodeError) as exc:
        syntax_errors.append(f'{p.relative_to(ROOT)}: {exc}')
record('python_syntax', 'FAIL' if syntax_errors else 'PASS', f'errors={syntax_errors}')

app = (ROOT / 'app.py').read_text(encoding='utf-8') if (ROOT / 'app.py').exists() else ''
menus = ['선수 분석', '팀 분석', '챔피언·피어리스', '챔피언 조건 탐색', 'Fearless Champion Insight', 'AI 질문·답변']
missing_menus = [x for x in menus if x not in app]
record('menu_inventory', 'FAIL' if missing_menus else 'PASS', f'missing_menus={missing_menus}')
record('navigation_queue', 'PASS' if 'lck_pending_menu' in app and 'lck_main_menu' in app else 'FAIL', 'navigation queue and widget key')
record('theme_css', 'PASS' if '#0B1424' in app and '#D9B66B' in app and 'stMetric' in app else 'FAIL', 'navy/gold theme and KPI card selectors')

ui_chat = ROOT / 'ui/ai_chat.py'
chat = ui_chat.read_text(encoding='utf-8') if ui_chat.is_file() else ''
record('chat_history_partition', 'PASS' if 'chat_histories' in chat and 'history_key' in chat else 'FAIL', 'per champion/general chat history')
record('champion_and_general_routes', 'PASS' if 'run_champion_query' in chat and 'run_query' in chat else 'FAIL', 'champion detail and general question entry points')
record('chat_evidence_display', 'PASS' if 'sources' in chat and 'safe_source' in chat else 'FAIL', 'source display code')

# Only read CSV row counts and required columns, using Python stdlib.
for short, rel, needed in [
    ('players', 'data/processed/lck_players_clean.csv', {'playerid', 'champion', 'fearless_status'}),
    ('teams', 'data/processed/lck_teams_clean.csv', {'teamid', 'fearless_status'}),
]:
    p = ROOT / rel
    if not p.exists():
        record(f'{short}_csv_header', 'FAIL', f'file not found: {rel}')
        continue
    try:
        with p.open('r', encoding='utf-8-sig', newline='') as stream:
            header = set(next(csv.reader(stream)))
        missing_columns = sorted(needed - header)
        record(f'{short}_csv_header', 'FAIL' if missing_columns else 'PASS', f'missing_columns={missing_columns}')
    except Exception as exc:
        record(f'{short}_csv_header', 'FAIL', f'could not read CSV header: {type(exc).__name__}')

chroma = ROOT / 'data/chroma'
record('chroma_folder', 'PASS' if chroma.is_dir() else 'WARN', f'exists={chroma.is_dir()} (collection count not checked)')

if (ROOT / '.git').exists():
    result = cmd('git', 'branch', '--show-current')
    branch = result.stdout.strip()
    record('git_branch', 'PASS' if result.returncode == 0 and branch == 'master' else 'WARN', f'branch={branch or "unknown"}')
    # git ls-files includes tracked items even if .gitignore now matches them.
    tracked = cmd('git', 'ls-files', '--cached', '--', '.env', 'data/chroma', '.venv')
    tracked_lines = [x for x in tracked.stdout.splitlines() if x.strip()]
    record('tracked_secrets_and_db', 'FAIL' if tracked.returncode != 0 or tracked_lines else 'PASS', f'tracked_sensitive_paths={tracked_lines[:15]}')
    ignored = cmd('git', 'check-ignore', '.env', 'data/chroma')
    ignored_set = set(ignored.stdout.splitlines())
    missing_ignore = sorted({'.env', 'data/chroma'} - ignored_set)
    record('gitignore_rules', 'WARN' if missing_ignore else 'PASS', f'not_ignored={missing_ignore}')
    staged = cmd('git', 'diff', '--cached', '--name-only')
    staged_paths = staged.stdout.splitlines()
    record('staging_review', 'WARN' if staged_paths else 'PASS', f'staged_file_count={len(staged_paths)}; review manually before committing')
else:
    for name in ('git_branch', 'tracked_secrets_and_db', 'gitignore_rules', 'staging_review'):
        record(name, 'WARN', 'not a git working tree: manual review required')

pending_manual = [
    '브라우저에서 6개 메뉴 모두 열기 및 사이드바 이동',
    '선수 Aiming: 전체 조건에서 322세트·171승·151패·53.1% 재확인',
    '팀 BNK FEARX: 전체 조건에서 304세트·132승·172패·43.4% 재확인',
    '피어리스·챔피언 전후 비교표와 차트 확인',
    'AI 일반 질문: Faker 2025 115세트·72승·43패·62.61%와 CSV 출처 확인',
    'AI 규정 질문: 2025 LCK Cup, 기준일 2025-02-01, 공식 발표 기반 요약 구분 확인',
    '챔피언 아리/이즈리얼 RAG 답변: 각각 일치하는 문서 ID·링크 확인',
    '아리 → 이즈리얼 → 아리 전환 시 대화 기록 유지 확인',
    '챔피언 조건 탐색 → 챔피언 선택 → AI 채팅 이동 확인',
    '브라우저 폭을 좁혀 필터·카드·채팅 입력이 잘리지 않는지 확인',
    '답변 의미적 정확성·패치별 적용 여부는 전체 검증되지 않았음을 README에 명시',
]
passed = sum(c['status'] == 'PASS' for c in checks.values())
failed = sum(c['status'] == 'FAIL' for c in checks.values())
warned = sum(c['status'] == 'WARN' for c in checks.values())
status = 'automatic_checks_failed' if failed else 'automatic_pass_manual_pending'
report = {
    'stage': '05-10G', 'status': status,
    'checked_at_utc': datetime.now(timezone.utc).isoformat(),
    'passed': passed, 'failed': failed, 'warnings': warned,
    'total': len(checks), 'checks': checks,
    'manual_browser_checks_pending': pending_manual,
    'not_verified': ['GMS semantic correctness', 'full 173-champion search recall', 'all filter combinations', 'historical regulation match applicability'],
    'writes': ['reports/05_10G_final_regression.json'],
}
REPORT.parent.mkdir(parents=True, exist_ok=True)
REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
print(f'[05-10G] automatic: PASS={passed}, FAIL={failed}, WARN={warned} / {len(checks)}')
for k, v in checks.items():
    if v['status'] != 'PASS':
        print(f"[05-10G] {v['status']}: {k}: {v['detail']}")
print(f'[05-10G] manual browser checks pending: {len(pending_manual)}')
print('[05-10G] report: reports/05_10G_final_regression.json')
sys.exit(1 if failed else 0)
