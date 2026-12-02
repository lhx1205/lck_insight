"""05-8 Fearless Champion Insight: verified applied player-game statistics + cited RAG detail.

Read-only CSV and Chroma access. Run through app.py, never execute a model on page load.
"""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from ui.player_analysis import load_players, summarize


def calculate(frame: pd.DataFrame, player_id: str, years: list[int] | None = None, splits: list[str] | None = None):
    view = frame.loc[(frame['playerid'] == player_id) & (frame['fearless_status'] == 'applied')].copy()
    if years is not None:
        view = view.loc[view['year'].isin(years)]
    if splits is not None:
        view = view.loc[view['split'].isin(splits)]
    metrics, champions = summarize(view)
    return view, metrics, champions


def _import_validator(root: Path):
    path = root/'scripts/04_10B_generate_grounded_answer.py'
    spec = importlib.util.spec_from_file_location('lck_fearless_p3_validator',path)
    if not path.is_file() or spec is None or spec.loader is None:
        raise RuntimeError('validator_unavailable')
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_champion_evidence(root: Path, champion_id: str) -> list[dict]:
    """Retrieve actual indexed official champion detail only; no semantic fallback/guessing."""
    import chromadb
    client=chromadb.PersistentClient(path=str(root/'data/chroma'))
    collection=client.get_collection('lck_official_docs')
    hits=collection.get(where={'$and':[{'document_type':'champion_detail'}, {'champion_id':champion_id}]},include=['documents','metadatas'])
    evidence=[]
    for cid, body, md in zip(hits['ids'],hits['documents'],hits['metadatas']):
        md=md or {}
        if not body or md.get('champion_id')!=champion_id or md.get('document_type')!='champion_detail':
            continue
        if not (md.get('source_url') or md.get('source_file')):
            continue
        evidence.append({'evidence_id':cid,'document_id':md.get('document_id',''),
                         'text':body,'title':md.get('title') or champion_id,
                         'source_url':md.get('source_url'), 'source_file':md.get('source_file'),
                         'source_page':md.get('source_page'),
                         'document_type':'champion_detail','data_version':md.get('data_version')})
    return evidence[:8]


def explain(root: Path, question: str, champion_id: str, stats: dict) -> dict:
    # Fail closed when selection and actual indexed champion detail disagree.
    import re
    if not re.fullmatch(r'[A-Za-z0-9]+', champion_id):
        return {'status':'invalid_selection','answer':'챔피언을 다시 선택해 주세요.', 'sources':[], 'limitations':[]}
    evidence=load_champion_evidence(root,champion_id)
    expected_docid=f'champion_detail:{champion_id}'
    evidence=[e for e in evidence if e.get('document_id') == expected_docid]

    if not evidence:
        return {'status':'insufficient_evidence','answer':'해당 챔피언의 색인된 공식 상세 문서를 확인할 수 없습니다.', 'sources':[], 'limitations':['통계 결과만 표시합니다. 공식 해설은 제공하지 않습니다.']}
    from dotenv import load_dotenv
    from langchain_openai import ChatOpenAI
    load_dotenv(root/'.env')
    key=os.getenv('GMS_KEY','').strip()
    if not key:
        return {'status':'configuration_missing','answer':'GMS 인증 설정을 확인해 주세요.', 'sources':[], 'limitations':[]}
    p3=_import_validator(root)
    model=ChatOpenAI(model=os.getenv('GMS_PROMPT3_MODEL','').strip() or 'gpt-6.1-sol',api_key=key,
                    base_url=os.getenv('GMS_BASE_URL','https://gms.ssafy.io/gmsapi/api.openai.com/v1/'),
                    timeout=120,max_retries=1)
    instruction=('너는 LCK Insight의 챔피언 공식 설명 해설자다. 반드시 JSON 객체로만 답한다: '
                 '{"claims":[],"uncertainties":[]}. 각 claim은 {"statement":문장,"evidence_ids":[ID],"support_quote":원문 그대로 연속 8~170자}이다. '
                 '아래 approved_evidence의 챔피언 스킬·특징 등 직접 확인되는 내용만 한국어로 1~4문장 설명하라. '
                 '근거에 없는 사실은 uncertainties에 남겨라. '
                 'CSV 통계 수치를 추측하거나 변경하지 마라. 선수의 픽 횟수·승률과 스킬의 인과관계를 단정하지 마라. '
                 '현재 Data Dragon 설명을 해당 과거 경기의 패치 당시 스킬 효과라고 단정하지 마라. '
                 '근거 없는 피어리스 효과나 규정 적용 사실을 만들어내지 마라.')
    data={'question':question,'champion_id':champion_id,'computed_stats_context':stats,
          'approved_evidence':evidence}
    response=model.invoke([('system',instruction),('human',json.dumps(data,ensure_ascii=False))])
    valid=p3.validate_answer(p3.parse_json_text(response.content), evidence)
    ids=set(valid['used_evidence_ids'])
    # A model may produce zero claims and an unrelated uncertainty (e.g., Ezreal
    # for an Ahri question). Such content must never be shown as a grounded answer.
    if not valid.get('claims') or not ids:
        return {'status':'insufficient_evidence',
                'answer':'선택한 챔피언의 공식 근거로 확인 가능한 답변을 생성하지 못했습니다. 다시 시도하거나 공식 원문을 확인해 주세요.',
                'sources':[],
                'limitations':['AI 응답에 유효한 근거 인용이 없어 생성된 설명을 표시하지 않았습니다.']}
    if any(e.get('document_id') != expected_docid for e in evidence if e['evidence_id'] in ids):
        return {'status':'evidence_mismatch','answer':'선택한 챔피언과 근거 문서가 일치하지 않습니다.', 'sources':[], 'limitations':[]}

    sources=[{k:e.get(k) for k in ('evidence_id','document_id','title','source_url','source_file','source_page','data_version')}
             for e in evidence if e['evidence_id'] in ids]
    return {'status':'structurally_grounded_pending_semantic_review','answer':valid['answer'],
            'sources':sources,'limitations':['인용/원문 일치는 구조적 검증이며 주장 의미의 정확성은 별도 검토가 필요합니다.',
              'Data Dragon 챔피언 설명의 버전은 과거 세트 당시 버전과 다를 수 있습니다.']}


def render(root: Path) -> None:
    st.subheader('Fearless Champion Insight')
    st.caption('피어리스 적용이 확인된 선수별 세트에서 챔피언 사용을 계산하고, 실제 검색된 Riot 공식 설명 문서를 함께 보여줍니다.')
    source=root/'data/processed/lck_players_clean.csv'
    if not source.is_file():
        st.error('lck_players_clean.csv 파일이 없습니다.')
        return
    try:
        frame=load_players(str(source),source.stat().st_mtime_ns)
    except Exception:
        st.error('선수 데이터 로드에 실패했습니다. 기존 CSV와 컬럼을 확인해 주세요.')
        return
    frame=frame.loc[frame['fearless_status']=='applied']
    if frame.empty:
        st.warning('피어리스 적용 확인 기록이 없습니다.')
        return
    catalog=(frame[['playerid','playername']].drop_duplicates().sort_values(['playername','playerid']))
    labels=catalog.groupby('playerid')['playername'].first().to_dict()
    ids=list(labels)
    prev=st.session_state.get('selected_player_id')
    pid=st.selectbox('선수',ids,index=ids.index(prev) if prev in ids else 0,
                     format_func=lambda x:labels.get(x,x),key='insight_player')
    st.session_state['selected_player_id']=pid
    player=frame.loc[frame['playerid']==pid]
    years_all=sorted(int(v) for v in player['year'].dropna().unique())
    c1,c2=st.columns(2)
    with c1:
        years=st.multiselect('연도',years_all,default=years_all,key=f'insight_years_{pid}')
    with c2:
        options=sorted(player.loc[player['year'].isin(years),'split'].dropna().unique().tolist())
        splits=st.multiselect('대회 / 스플릿',options,default=options,key=f'insight_splits_{pid}_{tuple(years)}')
    filtered, summary, champions=calculate(frame,pid,years,splits)
    unknown=int(((load_players(str(source),source.stat().st_mtime_ns)['playerid']==pid) &
                 (load_players(str(source),source.stat().st_mtime_ns)['fearless_status']=='unknown')).sum())
    st.caption(f'적용 확인 선수 세트 {summary["games"]:,}건 · 적용 미확인 선수 세트(전체 기간) {unknown:,}건. 미확인은 적용 집계에서 제외됩니다.')
    if filtered.empty or champions.empty:
        st.info('선택 조건에 해당하는 기록이 없습니다.')
        return
    m1,m2,m3=st.columns(3)
    m1.metric('출전 세트',f'{summary["games"]:,}')
    m2.metric('사용 챔피언',f'{summary["unique_champions"]}종')
    m3.metric('세트 승률',f'{summary["win_rate_pct"]:.1f}%')
    st.dataframe(champions[['champion','picks','wins','win_rate_pct','pick_share_pct','kda']].rename(columns={
      'champion':'챔피언','picks':'픽 횟수','wins':'승리','win_rate_pct':'승률(%)',
      'pick_share_pct':'픽 비중(%)','kda':'합산 KDA'}),hide_index=True,use_container_width=True,
        column_config={'승률(%)':st.column_config.NumberColumn(format='%.1f%%'),
                       '픽 비중(%)':st.column_config.NumberColumn(format='%.1f%%'),
                       '합산 KDA':st.column_config.NumberColumn(format='%.2f')})
    champion_ids=champions['champion_id'].dropna().tolist()
    names=champions.set_index('champion_id')['champion'].to_dict()
    existing=st.session_state.get('selected_item_id','')
    existing_id=existing.removeprefix('champion:') if isinstance(existing,str) else ''
    selected=st.selectbox('공식 설명을 확인할 챔피언',champion_ids,
                          index=champion_ids.index(existing_id) if existing_id in champion_ids else 0,
                          format_func=lambda cid:f'{names.get(cid,cid)} ({cid})',key='insight_champion')
    st.session_state['selected_item_id']=f'champion:{selected}'
    record=champions.loc[champions['champion_id']==selected].iloc[0]
    st.write(f'**{labels[pid]} · {names.get(selected,selected)}:** {int(record["picks"])}회 픽, '
             f'{float(record["win_rate_pct"]):.1f}% 승률, {float(record["pick_share_pct"]):.1f}% 픽 비중')
    st.caption('출처: Oracle\'s Elixir 기반 data/processed/lck_players_clean.csv · 선수별 세트 행 계산. '
               '적용 판정은 전처리 fearless_status 기준이며 공식 대회별 적용 검증과는 별개입니다.')
    st.warning('사용률·승률 변화가 피어리스 규칙 때문이라고 단정할 수 없습니다. 패치·대회·선수 구성 차이가 있을 수 있습니다.')
    request={'pid':pid,'champion':selected,'years':years,'splits':splits,'picks':int(record['picks']),
             'win_rate_pct':round(float(record['win_rate_pct']),4),'games':summary['games']}
    cache_key='insight_explanation'
    if st.button('RAG 공식 챔피언 설명 생성',key='insight_run'):
        try:
            with st.spinner('색인된 공식 문서 검색 및 근거 검증 중...'):
                output=explain(root,f'{names.get(selected,selected)}의 공식 스킬과 특징을 현재 설명 자료로 알려줘',selected,request)
        except Exception:
            output={'status':'failed','answer':'공식 문서 검색 또는 AI 답변 검증에 실패했습니다. 환경과 색인을 점검해 주세요.',
                    'sources':[],'limitations':['보안상 상세 오류 정보는 표시하지 않습니다.']}
        st.session_state[cache_key]={'request':request,'output':output}
    saved=st.session_state.get(cache_key)
    if saved and saved.get('request')==request:
        result=saved['output']
        st.markdown('#### 검색된 공식 설명')
        st.write(result.get('answer',''))
        st.caption(f'상태: {result.get("status", "unknown")}')
        sources=result.get('sources',[])
        with st.expander(f'실제 인용된 문서 ({len(sources)}건)',expanded=True):
            if not sources:
                st.write('인용된 공식 문서가 없습니다.')
            for i,s in enumerate(sources,1):
                st.write(f'{i}. {s.get("title") or s.get("document_id")} · 문서ID: {s.get("document_id")}')
                if s.get('source_url','').startswith(('https://','http://')):
                    st.markdown(f'[공식 원문 링크]({s["source_url"]})')
                elif s.get('source_file'):
                    st.caption(f'원본 파일: {s["source_file"]}')
        for line in result.get('limitations',[]):
            st.caption(line)
