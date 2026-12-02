"""05-5 champion usage and cautious pre/post fearless comparison; read-only CSV."""
from __future__ import annotations

from pathlib import Path
import pandas as pd
import streamlit as st
from ui.player_analysis import load_players

PERIODS = ('2024 기준선(미적용)', '2025~2026 적용 확인')


def classify_periods(df: pd.DataFrame) -> pd.DataFrame:
    """Keep only explicitly non-applied 2024 and applied 2025/2026 rows."""
    x = df.copy()
    x['comparison_group'] = pd.NA
    baseline = x['year'].eq(2024) & x['fearless_status'].eq('not_applied')
    applied = x['year'].isin([2025, 2026]) & x['fearless_status'].eq('applied')
    x.loc[baseline, 'comparison_group'] = PERIODS[0]
    x.loc[applied, 'comparison_group'] = PERIODS[1]
    return x


def usage_stats(df: pd.DataFrame) -> pd.DataFrame:
    """One row per player pick; game count based on distinct gameid."""
    columns = ['champion_id','champion','picks','wins','win_rate_pct','pick_share_pct', 'games', 'game_presence_pct']
    if df.empty:
        return pd.DataFrame(columns=columns)
    total_picks = len(df)
    games = int(df['gameid'].nunique())
    grouped = df.groupby(['champion_id','champion'],dropna=False).agg(
        picks=('gameid','size'), wins=('result','sum')).reset_index()
    grouped['wins'] = grouped['wins'].astype(int)
    grouped['win_rate_pct'] = grouped['wins'] / grouped['picks'] * 100
    grouped['pick_share_pct'] = grouped['picks'] / total_picks * 100
    grouped['games'] = games
    # A champion cannot be picked on both teams in a single game; assert separately in validator.
    grouped['game_presence_pct'] = grouped['picks'] / games * 100
    return grouped.sort_values(['picks','champion'], ascending=[False,True]).reset_index(drop=True)[columns]


def comparison_stats(frame: pd.DataFrame, champion_id: str) -> pd.DataFrame:
    """Per-period champion presence denominator = all LCK games in that period."""
    valid = classify_periods(frame)
    rows = []
    for period in PERIODS:
        subset = valid[valid['comparison_group'].eq(period)]
        picks = subset[subset['champion_id'].eq(champion_id)]
        games = int(subset['gameid'].nunique())
        n = len(picks)
        wins = int(picks['result'].sum()) if n else 0
        rows.append({'구분':period,'전체 세트':games,'챔피언 픽':n,
                     '픽 등장률(%)':round(n / games * 100, 2) if games else None,
                     '승률(%)':round(wins / n * 100, 2) if n else None,
                     '고유 선수':int(picks['playerid'].nunique())})
    return pd.DataFrame(rows)


def render(root: Path) -> None:
    path = root / 'data/processed/lck_players_clean.csv'
    if not path.is_file():
        st.error('전처리 데이터 파일이 없습니다: data/processed/lck_players_clean.csv')
        return
    try:
        df = load_players(str(path), path.stat().st_mtime_ns)
    except (OSError,ValueError,pd.errors.ParserError):
        st.error('챔피언 분석용 CSV를 불러오지 못했습니다. 파일 및 컬럼을 확인해 주세요.')
        return
    if df.empty:
        st.warning('분석 가능한 선수 경기 행이 없습니다.')
        return
    # Fail closed if unique picks per game cannot be trusted.
    if df.duplicated(['gameid','champion_id']).any() or df['champion_id'].eq('').any():
        st.error('동일 세트 내 챔피언 중복 또는 챔피언 ID 누락으로 분석을 중단했습니다.')
        return

    st.subheader('챔피언 활용 현황')
    c1,c2,c3 = st.columns(3)
    with c1:
        years = st.multiselect('시즌(연도)',sorted(df['year'].unique().astype(int).tolist()),
                               default=sorted(df['year'].unique().astype(int).tolist()),key='cf_years')
    df_years = df[df['year'].isin(years)]
    with c2:
        splits_available = sorted(df_years['split'].unique().tolist())
        splits = st.multiselect('대회 / 스플릿',splits_available,default=splits_available,
                                key=f'cf_splits_{tuple(years)}')
    with c3:
        stage = st.selectbox('정규·플레이오프',['전체','정규시즌','플레이오프'],key='cf_stage')
    current = df_years[df_years['split'].isin(splits)].copy()
    if stage != '전체':
        current = current[pd.to_numeric(current['playoffs'], errors='coerce').eq(
            1 if stage=='플레이오프' else 0)]
    status = st.selectbox('피어리스 적용 상태',['전체','applied','not_applied'],
                          format_func=lambda x:{'전체':'전체','applied':'적용','not_applied':'미적용'}[x],key='cf_status')
    filtered = current if status == '전체' else current[current['fearless_status'].eq(status)]
    st.session_state['analysis_filters']['champion'] = {
        'years':list(years), 'splits':list(splits), 'stage':stage,'fearless_status':status}
    st.caption(f'필터 결과: 선수별 픽 {len(filtered):,}건 / 세트 {filtered["gameid"].nunique():,}개 · '
               f'미확인 픽 {(filtered["fearless_status"] == "unknown").sum():,}건')
    if filtered.empty:
        st.info('선택한 조건에 해당하는 챔피언 기록이 없습니다.')
    else:
        summary = usage_stats(filtered)
        a,b,c = st.columns(3)
        a.metric('전체 챔피언 픽',f'{len(filtered):,}')
        b.metric('사용된 챔피언',f'{summary["champion_id"].nunique():,}종')
        c.metric('분석 세트',f'{filtered["gameid"].nunique():,}')
        st.dataframe(summary[['champion','picks','wins','win_rate_pct','pick_share_pct','game_presence_pct']]
                     .rename(columns={'champion':'챔피언','picks':'픽 횟수','wins':'승리',
                                      'win_rate_pct':'승률(%)','pick_share_pct':'전체 픽 비중(%)',
                                      'game_presence_pct':'세트 등장률(%)'}),
                     hide_index=True,use_container_width=True,
                     column_config={k:st.column_config.NumberColumn(format='%.1f%%')
                                    for k in ['승률(%)','전체 픽 비중(%)','세트 등장률(%)']})
        st.subheader('챔피언 픽 횟수 TOP 10')
        st.bar_chart(summary.head(10).set_index('champion')['picks'])
        st.caption('픽 비중은 전체 선수 픽 수(세트당 10개)를, 세트 등장률은 전체 고유 gameid 수를 분모로 사용합니다.')

    st.divider()
    st.subheader('피어리스 도입 전후 비교')
    st.info('2024년 미적용 확인 경기와 2025~2026년 적용 확인 경기만 비교합니다. '
            '도입 전후 차이는 경기 수·선수 구성·대회 방식·패치 차이의 영향을 받을 수 있어 피어리스의 인과적 효과를 뜻하지 않습니다.')
    eligible = classify_periods(current)
    unknown = int(current['fearless_status'].eq('unknown').sum())
    excluded = int(eligible['comparison_group'].isna().sum())
    st.caption(f'비교 대상에서 제외된 선수 픽: {excluded:,}건 (미확인 {unknown:,}건 포함). '
               '필터에서 선택한 시즌·대회·정규/플레이오프 조건은 비교에도 적용되며, 위 피어리스 상태 선택은 비교 기준을 바꾸지 않습니다.')
    options = (df[['champion_id','champion']].drop_duplicates()
               .sort_values(['champion','champion_id']))
    champion_ids = options['champion_id'].dropna().unique().tolist()
    names = options.drop_duplicates('champion_id').set_index('champion_id')['champion'].to_dict()
    prev = st.session_state.get('selected_item_id')
    prev_id = str(prev).removeprefix('champion:') if prev else None
    start = champion_ids.index(prev_id) if prev_id in champion_ids else 0
    selected = st.selectbox('비교할 챔피언',champion_ids,index=start,
                            format_func=lambda cid:f'{names.get(cid,cid)} ({cid})',key='cf_selected_champion')
    st.session_state['selected_item_id'] = f'champion:{selected}'
    result = comparison_stats(current,selected)
    st.dataframe(result,hide_index=True,use_container_width=True,
                 column_config={'픽 등장률(%)':st.column_config.NumberColumn(format='%.2f%%'),
                                '승률(%)':st.column_config.NumberColumn(format='%.2f%%')})
    chart = result.set_index('구분')['픽 등장률(%)'].dropna()
    if not chart.empty:
        st.bar_chart(chart)
    if result['전체 세트'].eq(0).any():
        st.warning('비교 대상 기간 중 기록이 없는 그룹이 있어 해당 비율은 계산하지 않았습니다.')
    st.caption('출처: Oracle\'s Elixir 기반 전처리 CSV. 피어리스 적용 판정은 프로젝트에 기록된 fearless_status 값에 근거합니다. '
               '정확한 대회·시행 날짜와 공식 문서 검증은 별개이며 패치 버전으로 적용 시기를 추정하지 않습니다.')
    st.caption('챔피언 설명과 공식 문서 인용은 05-7~05-8에서 연결합니다. 현재 화면은 경기 통계 분석입니다.')
