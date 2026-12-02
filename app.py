"""LCK Insight — Streamlit shell (stage 05-5).

Run from the project root:
    python -m streamlit run app.py

Stage 05-3 includes read-only player CSV analysis. It does not call GMS or modify ChromaDB/source files.
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
PAGES = {
    "선수 분석": ("👤", "선수 분석", "선수별 경기 기록과 챔피언 활용 통계를 살펴봅니다."),
    "팀 분석": ("👥", "팀 분석", "팀별 경기 결과와 챔피언 활용을 비교합니다."),
    "챔피언·피어리스": ("📊", "챔피언 및 피어리스 분석", "피어리스 적용이 확인된 경기와 도입 이전 기록을 구분합니다."),
    "챔피언 조건 탐색": ("🧭", "자연어 챔피언 탐색", "공식 메타데이터와 스킬 근거로 조건 일치 챔피언을 찾습니다."),
    "Fearless Champion Insight": ("🔎", "Fearless Champion Insight", "선수별 피어리스 적용 세트 통계와 공식 챔피언 근거 해설을 연결합니다."),
    "AI 질문·답변": ("💬", "공식 근거 기반 AI 질문·답변", "경기 통계 및 근거가 확인된 공식 자료를 바탕으로 답변합니다."),
}

st.set_page_config(
    page_title="LCK Insight | LCK 데이터 분석",
    page_icon="🎮",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
    /* LCK Insight visual layer — no behavior or data logic changed. */
    :root { --lck-gold: #D9B66B; --lck-muted: #A8B5C9; --lck-edge: #33435E; }
    .stApp { background: #0B1424; color: #EAF0F8; }
    [data-testid="stAppViewContainer"] { background: #0B1424; }
    [data-testid="stHeader"] { background: rgba(11,20,36,.90); }
    [data-testid="stSidebar"] { background: #101D31; border-right: 1px solid #33435E; }
    [data-testid="stSidebar"] h1 { color: #D9B66B !important; letter-spacing: .01em; }
    [data-testid="stSidebar"] [role="radiogroup"] label { border-radius: .65rem; padding: .34rem .55rem; transition: background .15s; }
    [data-testid="stSidebar"] [role="radiogroup"] label:hover { background: rgba(217,182,107,.09); }
    .block-container { padding-top: 3.2rem; padding-bottom: 3rem; max-width: 1330px; }
    h1, h2, h3 { letter-spacing: -.035em; }
    h1 { font-weight: 780 !important; }
    h2, h3 { color: #EAF0F8 !important; }
    [data-testid="stMetric"] { box-sizing: border-box; width: 100%; height: 124px; min-width: 0; background: linear-gradient(145deg,#172740,#111E32); border: 1px solid #354560; border-top: 2px solid #D9B66B; border-radius: .9rem; padding: .9rem .85rem; min-height: 124px; }
    [data-testid="stMetricLabel"] { color: #B9C5D7; }
    [data-testid="stMetricValue"] { color: #F4F1E7; font-weight: 760; font-size: clamp(1.18rem, 1.8vw, 1.85rem) !important; line-height: 1.2; white-space: normal !important; overflow-wrap: anywhere; }
    [data-testid="stMetricValue"] > div { white-space: normal !important; overflow: visible !important; text-overflow: clip !important; }
    [data-testid="stMetricLabel"] { min-height: 1.5rem; }
    .lck-kicker { padding-top: .35rem; }
    [data-testid="stDataFrame"], [data-testid="stTable"] { border-radius: .65rem; overflow: hidden; }
    div[data-testid="stAlert"] { border-radius: .7rem; }
    div[data-testid="stExpander"] { border: 1px solid #33435E; border-radius: .7rem; overflow: hidden; }
    div.stButton > button[kind="primary"], div.stFormSubmitButton > button[kind="primary"] { background: #D9B66B; border-color: #D9B66B; color: #101A2B; font-weight: 700; }
    div.stButton > button[kind="primary"]:hover, div.stFormSubmitButton > button[kind="primary"]:hover { background: #EACA89; border-color: #EACA89; }
    [data-testid="stChatMessage"] { border: 1px solid #2B3B55; border-radius: .85rem; background: rgba(23,39,64,.68); }
    [data-testid="stChatInput"] { border-radius: .85rem; }
    .lck-subtitle { color: #A8B5C9; font-size: 1.02rem; margin: .25rem 0 1.55rem; }
    .lck-note { border-left: 3px solid #D9B66B; padding: .8rem 1rem; background: #172740; border-radius: 0 .5rem .5rem 0; color: #D9E3F2; }
    .lck-kicker { color: #D9B66B; font-size: .78rem; letter-spacing: .14em; text-transform: uppercase; font-weight: 750; margin-bottom: .5rem; }
    .lck-divider { height: 1px; background: linear-gradient(90deg,#D9B66B,transparent); margin-bottom: 1.35rem; }
    @media (max-width: 700px) { .block-container { padding-top: 2.8rem; } [data-testid="stMetric"] { min-height: 112px; height: 112px; } }

    /* Stage 05-10F: presentation-only enhancements for chat and search. */
    [data-testid="stChatMessage"] {
      padding: 1rem 1.1rem; margin-bottom: .75rem;
      border: 1px solid #354560; border-radius: 1rem;
      background: #13223A;
    }
    [data-testid="stChatMessage"] p,
    [data-testid="stChatMessage"] li { line-height: 1.7; overflow-wrap: anywhere; }
    [data-testid="stChatInput"] { border: 1px solid #596B86; background: #172740; border-radius: .85rem; }
    [data-testid="stChatInput"]:focus-within { border-color: #D9B66B; }
    [data-testid="stExpander"] { background: rgba(23,39,64,.44); margin-bottom: .48rem; }
    [data-testid="stExpander"] summary { line-height: 1.5; }
    [data-testid="stExpander"] a { color: #EACA89 !important; text-underline-offset: .2em; }
    [data-testid="stForm"] { background: rgba(23,39,64,.48); border: 1px solid #33435E; border-radius: .9rem; padding: 1rem; }
    [data-testid="stSelectbox"] label, [data-testid="stTextInput"] label { color: #C6D3E6; }
    [data-testid="stVerticalBlock"] > div { min-width: 0; }
    [data-testid="stAlert"] { line-height: 1.6; }
    @media (max-width: 700px) {
      [data-testid="stChatMessage"] { padding: .7rem .8rem; }
      [data-testid="stExpander"] { margin-bottom: .35rem; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# Keep the UI selections and chat histories independent from one another.
DEFAULT_STATE = {
    "selected_player_id": None,
    "selected_team_id": None,
    "selected_item_id": None,
    "analysis_filters": {},
    "chat_histories": {},
}
for state_key, initial in DEFAULT_STATE.items():
    if state_key not in st.session_state:
        st.session_state[state_key] = initial

# Apply queued navigation before the sidebar radio widget is instantiated.
# A page button may queue navigation, but must not mutate lck_main_menu during rendering.
pending_menu = st.session_state.pop('lck_pending_menu', None)
if pending_menu in PAGES:
    st.session_state['lck_main_menu'] = pending_menu

with st.sidebar:
    st.title("🎮 LCK Insight")
    st.caption("2024–2026 LCK · DATA & RAG")
    st.divider()
    menu = st.radio(
        "분석 메뉴",
        options=list(PAGES),
        format_func=lambda label: f"{PAGES[label][0]}  {label}",
        key="lck_main_menu",
    )
    st.divider()
    st.caption("LCK INSIGHT · ANALYTICS")
    st.caption("선수·팀·챔피언 분석과 근거 기반 AI 질문을 제공합니다.")

icon, heading, description = PAGES[menu]
st.markdown('<div class="lck-kicker">LCK INSIGHT / ANALYTICS</div>', unsafe_allow_html=True)
st.title(f"{icon} {heading}")
st.markdown(f'<div class="lck-subtitle">{description}</div><div class="lck-divider"></div>', unsafe_allow_html=True)

if menu == "선수 분석":
    from ui.player_analysis import render
    render(ROOT)
elif menu == "팀 분석":
    from ui.team_analysis import render
    render(ROOT)
elif menu == "챔피언·피어리스":
    from ui.champion_fearless import render
    render(ROOT)
elif menu == "챔피언 조건 탐색":
    from ui.champion_search import render
    render(ROOT)
elif menu == "Fearless Champion Insight":
    from ui.fearless_insight import render
    render(ROOT)
else:
    from ui.ai_chat import render
    render(ROOT)

st.divider()
st.markdown(
    '<div class="lck-note">'
    '<strong>출처와 해석 기준</strong> — 통계는 Oracle\'s Elixir 기반 프로젝트 계산 결과이며, '
    '게임 규칙·패치 설명은 별도의 Riot 공식 문서 근거로 구분합니다. '
    '패치 버전과 규칙 시행 시점은 동일한 의미가 아닙니다.'
    '</div>',
    unsafe_allow_html=True,
)
st.caption(
    "LCK Insight는 Riot Games가 지지하거나 후원하는 공식 서비스가 아닌 비상업적 교육 프로젝트입니다. "
    "League of Legends 및 관련 지식재산은 Riot Games의 자산입니다."
)
