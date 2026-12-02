"""LCK Insight AI chat — session-only, grounded 05-6F interface (05-7)."""
from __future__ import annotations

import importlib.util
import json
import re
from datetime import date
from pathlib import Path

import streamlit as st


def history_key(item_id: str | None) -> str:
    return item_id if item_id and re.fullmatch(r'champion:[A-Za-z0-9]+', item_id) else '__general__'


def safe_source(source: dict) -> tuple[str, str | None, str]:
    title = str(source.get('title') or source.get('document_id') or source.get('provider') or '자료 출처')
    url = source.get('source_url')
    if not isinstance(url, str) or not url.startswith(('https://', 'http://')):
        url = None
    kind = source.get('source_kind') or source.get('source_type') or ''
    if kind == 'official_source_based_project_summary':
        label = '공식 발표를 바탕으로 작성한 프로젝트 요약 (규정집 원문 아님)'
    elif kind == 'csv_computed_statistics':
        label = 'Oracle\'s Elixir CSV 기반 Python 계산 통계 (공식 규정 근거 아님)'
    else:
        label = '검색된 문서 근거 (검증 범위 확인 필요)'
    return title, url, label


def run_query(root: Path, question: str, as_of: str | None, patch: str | None) -> dict:
    """Call existing graph in-process: avoids subprocess, report overwrites and raw exceptions."""
    filename = root / 'scripts' / '05_6F_live_grounded_graph.py'
    if not filename.is_file():
        raise RuntimeError('missing_runner')
    spec = importlib.util.spec_from_file_location('lck_ui_05_6f', filename)
    if spec is None or spec.loader is None:
        raise RuntimeError('invalid_runner')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    from types import SimpleNamespace
    args = SimpleNamespace(question=question, as_of=as_of, patch_version=patch)
    graph = module.create_graph(args, module.previous_modules())
    final = graph.invoke({'question': question, 'trace': []})
    if final.get('trace') != ['retrieve', 'generate']:
        raise RuntimeError('bad_trace')
    answer = final.get('answer') or {}
    return {'status': str(answer.get('status') or 'unknown'),
            'answer': str(answer.get('answer') or ''),
            'sources': list(answer.get('sources') or []),
            'limitations': list(answer.get('limitations') or []),
            'route': str(final.get('route') or '')}


def run_champion_query(root: Path, question: str, item_id: str) -> dict:
    """Reuse validated 05-8 RAG2 champion-detail retrieval and Prompt3 citation checks."""
    if not re.fullmatch(r'champion:[A-Za-z0-9]+', item_id):
        return {'status': 'invalid_selection', 'answer': '챔피언을 다시 선택해 주세요.', 'sources': [], 'limitations': []}
    if re.search(r'승률|픽률|픽 횟수|출전|KDA|선수|팀|피어리스|규정|적용|패치|20\d{2}년|과거', question, re.I):
        return {'status': 'unsupported_mixed_intent',
                'answer': '선택 챔피언 대화에서는 공식 상세 문서의 스킬·특징 질문만 지원합니다. 선수·팀 기록이나 규정·패치 질문은 일반 질문에서 확인해 주세요.',
                'sources': [], 'limitations': ['챔피언 상세 문서만으로 과거 경기 또는 규정 적용 여부를 판단하지 않습니다.']}
    from ui.fearless_insight import explain
    return explain(root, question, item_id.split(':', 1)[1], {})


def load_champion_catalog(root: Path) -> dict[str, str]:
    """Read the existing 04-4 catalog, without API calls or writes."""
    source = root / 'data/processed/04_4_official_manifest.jsonl'
    catalog = {}
    with source.open(encoding='utf-8-sig') as fp:
        for line in fp:
            if not line.strip():
                continue
            record = json.loads(line)
            if record.get('document_type') != 'champion_detail':
                continue
            cid = str(record.get('champion_id') or '').strip()
            if not re.fullmatch(r'[A-Za-z0-9]+', cid):
                continue
            title = str(record.get('title') or '').strip()
            name = title.split(' 챔피언')[0].strip() if ' 챔피언' in title else cid
            catalog[cid] = name or cid
    return catalog


def conflicting_champion(question: str, selected_id: str, catalog: dict[str, str]) -> str | None:
    """Avoid using a selected champion's evidence for a different named champion."""
    for cid, ko_name in catalog.items():
        if cid == selected_id:
            continue
        names = {cid, ko_name}
        for name in names:
            if not name or len(name) < 2:
                continue
            pattern = (rf'(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])' if name.isascii()
                       else rf'(?<![가-힣]){re.escape(name)}(?=$|[의은는이가을를와과에에서,\s?!])')
            if re.search(pattern, question, re.I):
                return f'{ko_name} ({cid})'
    return None


def render(root: Path) -> None:
    st.caption('선수·팀 통계는 CSV로 계산하며, 규정·패치 내용은 실제 승인된 근거가 있을 때만 답합니다.')
    st.info('일반 질문은 선수·팀 통계 및 규정·패치 근거를 사용하고, 선택 챔피언 대화는 공식 스킬·특징 문서를 검색합니다. 통계·규정과 스킬의 혼합 답변은 아직 제한됩니다.')

    try:
        catalog = load_champion_catalog(root)
    except (OSError, ValueError, json.JSONDecodeError):
        catalog = {}
        st.warning('챔피언 목록을 불러오지 못했습니다. 기존 색인 파일을 확인해 주세요.')

    scope = st.radio('대화 공간', ['일반 질문', '선택 챔피언'], horizontal=True,
                     key='lck_chat_scope')
    selected = st.session_state.get('selected_item_id')
    current_id = selected.split(':', 1)[1] if history_key(selected) != '__general__' else None
    if scope == '선택 챔피언':
        options = [None] + sorted(catalog, key=lambda cid: (catalog[cid].casefold(), cid))
        index = options.index(current_id) if current_id in options else 0
        picked = st.selectbox('질문할 챔피언 직접 선택', options, index=index,
                              format_func=lambda cid: f'{catalog[cid]} ({cid})' if cid else '챔피언을 선택해 주세요',
                              placeholder='챔피언 이름 검색')
        selected = f'champion:{picked}' if picked else None
        st.session_state['selected_item_id'] = selected
        key = history_key(selected)
        if picked:
            st.caption(f'선택된 챔피언: {catalog[picked]} ({picked}) · 챔피언마다 대화 기록이 분리됩니다.')
        else:
            st.info('먼저 챔피언을 선택하면 공식 스킬·특징에 대해 질문할 수 있습니다.')
    else:
        key = '__general__'
    histories = st.session_state.setdefault('chat_histories', {})
    if not isinstance(histories, dict):
        histories = {}
        st.session_state['chat_histories'] = histories
    messages = histories.setdefault(key, [])

    c1, c2, c3 = st.columns([1, 1, 2])
    with c1:
        date_enabled = st.checkbox('규정 기준일 지정', value=False, key='lck_chat_date_enabled')
    with c2:
        as_of = str(st.date_input('기준일', value=date(2025, 2, 1), disabled=not date_enabled, key='lck_chat_date')) if date_enabled else None
    with c3:
        patch = st.text_input('정확한 패치 버전 (선택)', placeholder='예: 26.14', key='lck_chat_patch').strip() or None
    if patch and not re.fullmatch(r'(?:1[4-6]|2[4-6])\.\d{1,2}', patch):
        st.warning('패치 버전은 26.14처럼 입력해 주세요. 연도만으로 특정 패치를 추정하지 않습니다.')
    if st.button('이 대화 기록 지우기', key=f'lck_clear_{key}'):
        histories[key] = []
        st.rerun()

    for msg_index, msg in enumerate(messages):
        with st.chat_message(msg['role']):
            st.markdown(msg['content'])
            if msg['role'] == 'assistant':
                if msg.get('status'):
                    status_names = {'computed_stats_only':'CSV 통계 계산 완료',
                                    'structurally_grounded_pending_semantic_review':'공식 자료 인용 구조 확인 · 내용 추가 검토 필요',
                                    'insufficient_evidence':'근거 부족', 'needs_clarification':'질문 대상 확인 필요',
                                    'unsupported_mixed_intent':'현재 지원하지 않는 복합 질문',
                                    'champion_selection_mismatch':'질문과 선택 챔피언 불일치',
                                    'failed':'질문 처리 실패'}
                    st.caption(f"처리 상태: {status_names.get(msg['status'], msg['status'])}")
                sources = msg.get('sources') or []
                with st.expander(f'실제 사용된 출처 ({len(sources)}건)', expanded=False):
                    if not sources:
                        st.write('인용된 근거 문서가 없습니다.')
                    for i, s in enumerate(sources, 1):
                        title, url, kind = safe_source(s)
                        st.write(f'{i}. {title} — {kind}')
                        if url:
                            st.link_button('원문 보기', url, key=f"src_{key}_{msg_index}_{i}")
                        elif s.get('file') or s.get('source_file'):
                            st.caption(f"파일: {s.get('file') or s.get('source_file')}")
                if msg.get('limitations'):
                    with st.expander('해석상 주의사항'):
                        for note in msg['limitations']:
                            st.write(f'- {note}')

    question = st.chat_input('예: 선택한 챔피언의 스킬을 설명해줘' if scope == '선택 챔피언' else '예: 2025년 Faker의 승률은? / 2025 LCK Cup 피어리스 드래프트 규칙은?', disabled=(scope == '선택 챔피언' and key == '__general__'))
    if not question:
        return
    question = question.strip()
    if not question:
        return
    snapshot = {'as_of': as_of, 'patch_version': patch, 'selected_item_id': selected,
                'player_id': st.session_state.get('selected_player_id'),
                'team_id': st.session_state.get('selected_team_id')}
    messages.append({'role': 'user', 'content': question, 'filters': snapshot})
    mismatch = conflicting_champion(question, key.split(':', 1)[1], catalog) if key != '__general__' else None
    if mismatch:
        result = {'status': 'champion_selection_mismatch', 'answer': f'현재 선택한 챔피언과 질문의 {mismatch}가 다릅니다. 위 선택창에서 질문할 챔피언을 변경해 주세요.', 'sources': [], 'limitations': []}
    elif patch and not re.fullmatch(r'(?:1[4-6]|2[4-6])\.\d{1,2}', patch):
        result = {'status': 'invalid_input', 'answer': '패치 버전 형식을 확인해 주세요.', 'sources': [], 'limitations': []}
    else:
        try:
            with st.spinner('질문 분류 → 근거 검색 → 답변 검증 중...'):
                result = run_champion_query(root, question, key) if key != '__general__' else run_query(root, question, as_of, patch)
        except Exception:
            # GMS errors may embed credentials, headers, endpoints or prompts.
            result = {'status': 'failed', 'answer': '질문 처리 또는 근거 검증 중 오류가 발생했습니다. 환경 설정과 서버 상태를 확인해 주세요.', 'sources': [], 'limitations': ['오류 세부 정보는 보안상 화면에 표시하지 않습니다.']}
    messages.append({'role': 'assistant', 'content': result['answer'] or '확인 가능한 답변이 없습니다.',
                     'status': result['status'], 'sources': result['sources'],
                     'limitations': result['limitations'], 'filters': snapshot})
    st.rerun()
