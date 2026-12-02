"""05-3 player analysis: read-only, per-game player rows, filter-first aggregation."""
from __future__ import annotations

from pathlib import Path
import pandas as pd
import streamlit as st

REQUIRED = {
    'gameid','playerid','playername','teamname','year','split','playoffs',
    'fearless_status','champion','champion_id','result','kills','deaths','assists'
}
NUMERIC = ('result','kills','deaths','assists')
SOURCE = 'Oracle\'s Elixir (프로젝트 전처리 CSV)'

@st.cache_data(show_spinner=False)
def load_players(path: str, stamp: int) -> pd.DataFrame:
    del stamp
    frame = pd.read_csv(path, dtype={'gameid':'string','playerid':'string', 'champion_id':'string'}, low_memory=False)
    absent = REQUIRED - set(frame.columns)
    if absent:
        raise ValueError('필수 컬럼 누락: '+', '.join(sorted(absent)))
    frame = frame.copy()
    for key in ('playerid','gameid'):
        frame[key] = frame[key].astype('string').str.strip()
    if frame[['gameid','playerid']].isna().any().any() or (frame['gameid']=='').any() or (frame['playerid']=='').any():
        raise ValueError('경기 또는 선수 식별자 누락')
    if frame.duplicated(['gameid','playerid']).any():
        raise ValueError('동일 경기·선수 행이 중복되어 집계를 중단했습니다.')
    for col in NUMERIC:
        frame[col] = pd.to_numeric(frame[col], errors='coerce')
    if frame[list(NUMERIC)].isna().any().any():
        raise ValueError('승패 또는 K/D/A 컬럼에 누락되거나 잘못된 값이 있습니다.')
    if not frame['result'].isin([0,1]).all():
        raise ValueError('승패(result)에 0/1 이외 값이 있습니다.')
    if (frame[['kills','deaths','assists']]<0).any().any():
        raise ValueError('킬/데스/어시스트에 음수가 있습니다.')
    frame['year'] = pd.to_numeric(frame['year'], errors='coerce').astype('Int64')
    if frame['year'].isna().any():
        raise ValueError('연도에 유효하지 않은 값이 있습니다.')
    frame['fearless_status'] = frame['fearless_status'].fillna('unknown').astype(str).str.strip()
    frame.loc[~frame['fearless_status'].isin(['applied','not_applied','unknown']),'fearless_status'] = 'unknown'
    frame['split'] = frame['split'].fillna('(미기록)').astype(str)
    frame['playername'] = frame['playername'].fillna('(이름 미기록)').astype(str)
    frame['teamname'] = frame['teamname'].fillna('(팀 미기록)').astype(str)
    frame['champion_id'] = frame['champion_id'].fillna('').astype(str)
    frame['champion'] = frame['champion'].fillna('(챔피언 미기록)').astype(str)
    return frame


def summarize(frame: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Compute stats from already filtered player rows, never global summaries."""
    games = len(frame)
    wins = int(frame['result'].sum()) if games else 0
    deaths = float(frame['deaths'].sum()) if games else 0.0
    kda = (float(frame['kills'].sum()+frame['assists'].sum())/deaths) if deaths else None
    distinct = int(frame.loc[frame['champion_id'].str.len()>0,'champion_id'].nunique())
    metrics = {'games':games,'wins':wins,'losses':games-wins,
               'win_rate_pct':100*wins/games if games else None,
               'unique_champions':distinct,'kda':kda,
               'kda_note':'총 데스 0: 계산 불가' if deaths==0 else ''}
    if not games:
        return metrics, pd.DataFrame(columns=['champion_id','champion','picks','wins','win_rate_pct','pick_share_pct','kills','deaths','assists','kda'])
    grouped = (frame.groupby(['champion_id','champion'],dropna=False)
               .agg(picks=('gameid','size'),wins=('result','sum'),kills=('kills','sum'),
                    deaths=('deaths','sum'),assists=('assists','sum')).reset_index())
    grouped['wins']=grouped['wins'].astype(int)
    grouped['win_rate_pct'] = grouped['wins']/grouped['picks']*100
    grouped['pick_share_pct'] = grouped['picks']/games*100
    grouped['kda'] = (grouped['kills']+grouped['assists'])/grouped['deaths'].replace(0,float('nan'))
    return metrics, grouped.sort_values(['picks','wins','champion'],ascending=[False,False,True]).reset_index(drop=True)


def render(root: Path) -> None:
    source = root/'data/processed/lck_players_clean.csv'
    if not source.is_file():
        st.error('선수 분석 데이터가 없습니다: data/processed/lck_players_clean.csv')
        return
    try:
        players = load_players(str(source),source.stat().st_mtime_ns)
    except (OSError,ValueError,pd.errors.ParserError) as exc:
        st.error('선수 데이터를 안전하게 불러오지 못했습니다. CSV 파일과 스키마를 확인해 주세요.')
        st.caption(f'확인 항목: {type(exc).__name__} (상세 오류는 터미널에서 확인)')
        return
    if players.empty:
        st.warning('CSV에 선수 경기 기록이 없습니다. 데이터 오류와 필터 결과 0건을 구분해 확인해 주세요.')
        return

    player_options = (players[['playerid','playername']].drop_duplicates()
                      .sort_values(['playername','playerid']))
    ids = player_options['playerid'].tolist()
    labels = (player_options.groupby('playerid')['playername'].first()).to_dict()
    initial = st.session_state.get('selected_player_id')
    if initial not in ids:
        initial = ids[0]
    selected_id = st.selectbox('선수 선택',ids,index=ids.index(initial),
                               format_func=lambda pid:labels.get(pid,str(pid)),key='player_picker')
    st.session_state['selected_player_id']=selected_id
    player = players.loc[players['playerid']==selected_id].copy()
    year_options = sorted(int(x) for x in player['year'].dropna().unique())
    col1,col2,col3,col4 = st.columns(4)
    with col1:
        years = st.multiselect('시즌(연도)',year_options,default=year_options,key=f'years_{selected_id}')
    year_view = player[player['year'].isin(years)]
    split_options = sorted(year_view['split'].unique().tolist())
    with col2:
        splits = st.multiselect('대회 / 스플릿',split_options,default=split_options,key=f'splits_{selected_id}_{tuple(years)}')
    with col3:
        stage = st.selectbox('정규·플레이오프',['전체','정규시즌','플레이오프'],key=f'stage_{selected_id}')
    with col4:
        fearless = st.selectbox('피어리스 적용 상태',['전체','applied','not_applied'],
                                format_func=lambda x:{'전체':'전체','applied':'적용','not_applied':'미적용'}[x],
                                key=f'fearless_{selected_id}')
    view = player[player['year'].isin(years)&player['split'].isin(splits)].copy()
    if stage != '전체':
        numeric_stage = pd.to_numeric(view['playoffs'],errors='coerce')
        view = view[numeric_stage.eq(1 if stage=='플레이오프' else 0)]
    if fearless != '전체':
        view = view[view['fearless_status']==fearless]
    st.session_state['analysis_filters']['player'] = {
        'playerid':selected_id,'years':list(years),'splits':list(splits),
        'stage':stage,'fearless_status':fearless,
    }
    unknown = int((view['fearless_status']=='unknown').sum())
    st.caption(f'선택된 선수: {labels.get(selected_id,selected_id)} · 조건에 맞는 선수별 세트: {len(view):,}건'
               + (f' · 피어리스 미확인 {unknown:,}건' if fearless=='전체' else ''))
    if view.empty:
        st.info('현재 필터에 해당하는 선수 기록이 없습니다. 필터를 조정해 주세요.')
        return
    metrics, champions = summarize(view)
    a,b,c,d,e = st.columns(5)
    a.metric('출전 세트',f'{metrics["games"]:,}')
    b.metric('승률',f'{metrics["win_rate_pct"]:.1f}%')
    c.metric('승·패',f'{metrics["wins"]}승 {metrics["losses"]}패')
    d.metric('고유 챔피언',f'{metrics["unique_champions"]}종')
    e.metric('합산 KDA',f'{metrics["kda"]:.2f}' if metrics['kda'] is not None else '계산 불가')
    st.subheader('챔피언별 활용')
    show = champions[['champion','picks','wins','win_rate_pct','pick_share_pct','kda']].copy()
    show.columns = ['챔피언','픽 횟수','승리','승률(%)','픽 비중(%)','합산 KDA']
    st.dataframe(show,hide_index=True,use_container_width=True,
                 column_config={'승률(%)':st.column_config.NumberColumn(format='%.1f%%'),
                                '픽 비중(%)':st.column_config.NumberColumn(format='%.1f%%'),
                                '합산 KDA':st.column_config.NumberColumn(format='%.2f')})
    st.subheader('챔피언 픽 횟수 TOP 10')
    chart = champions.head(10).set_index('champion')['picks']
    st.bar_chart(chart,x_label='챔피언',y_label='출전 세트 수')
    if (champions['deaths']==0).any():
        st.caption('총 데스가 0인 챔피언의 합산 KDA는 계산 불가로 표시합니다.')
    st.caption('산식: 출전 세트=필터된 선수별 경기 행, 승률=승리/세트×100, '
               '픽 비중=해당 챔피언 세트/선수 전체 세트×100, 합산 KDA=(킬+어시스트)/데스.')
    st.caption('출처: '+SOURCE+' · 선택한 연도/스플릿/단계/피어리스 상태로 계산. '
               '피어리스 unknown은 적용 확정에 포함하지 않으며 전후 차이만으로 인과관계를 단정하지 않습니다.')
    st.info('선수 통계와 공식 문서 기반 AI 해설의 연결은 05-8에서 구현합니다.')
