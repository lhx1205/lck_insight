"""05-4: read-only team analytics from team game rows and player champion picks."""
from __future__ import annotations

from pathlib import Path
import pandas as pd
import streamlit as st

from ui.player_analysis import load_players

REQUIRED = {'gameid', 'teamid', 'teamname', 'year', 'split', 'playoffs',
            'fearless_status', 'result', 'kills', 'deaths', 'assists'}
NUMERIC = ('result', 'kills', 'deaths', 'assists')


@st.cache_data(show_spinner=False)
def load_teams(path: str, stamp: int) -> pd.DataFrame:
    del stamp
    df = pd.read_csv(path, dtype={'gameid': 'string', 'teamid': 'string'}, low_memory=False)
    missing = REQUIRED - set(df.columns)
    if missing:
        raise ValueError('팀 데이터 필수 컬럼 누락: ' + ', '.join(sorted(missing)))
    df = df.copy()
    for key in ('gameid', 'teamid'):
        df[key] = df[key].astype('string').str.strip()
        if df[key].isna().any() or (df[key] == '').any():
            raise ValueError(f'{key}에 비어 있는 식별자가 있습니다.')
    if df.duplicated(['gameid', 'teamid']).any():
        raise ValueError('경기·팀 식별자가 중복되었습니다. 팀 행만 집계해야 합니다.')
    for key in NUMERIC:
        df[key] = pd.to_numeric(df[key], errors='coerce')
    if df[list(NUMERIC)].isna().any().any():
        raise ValueError('승패 또는 K/D/A에 숫자가 아닌 값이나 결측치가 있습니다.')
    if not df['result'].isin([0, 1]).all() or (df[['kills','deaths','assists']] < 0).any().any():
        raise ValueError('승패 또는 K/D/A 값 범위가 올바르지 않습니다.')
    df['year'] = pd.to_numeric(df['year'], errors='coerce').astype('Int64')
    if df['year'].isna().any():
        raise ValueError('연도 형식이 잘못되었습니다.')
    df['teamname'] = df['teamname'].fillna('(팀 이름 미기록)').astype(str)
    df['split'] = df['split'].fillna('(미기록)').astype(str)
    df['fearless_status'] = df['fearless_status'].fillna('unknown').astype(str).str.strip()
    df.loc[~df['fearless_status'].isin(['applied', 'not_applied', 'unknown']), 'fearless_status'] = 'unknown'
    return df


def summarize_team(teams: pd.DataFrame, picked_players: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """Return metrics for filtered team-game rows plus five champion picks per game.

    All stats use actual filtered game IDs; never infer series wins from sets.
    """
    games = len(teams)
    wins = int(teams['result'].sum()) if games else 0
    deaths = float(teams['deaths'].sum()) if games else 0
    kda = float(teams['kills'].sum() + teams['assists'].sum()) / deaths if deaths else None
    empty_cols = ['champion_id','champion','picks','wins','win_rate_pct','pick_share_pct']
    if games == 0:
        return {'games':0,'wins':0,'losses':0,'win_rate_pct':None,'unique_champions':0,
                'kda':None,'champion_picks':0}, pd.DataFrame(columns=empty_cols)
    if picked_players.empty:
        return {'games':games,'wins':wins,'losses':games-wins,'win_rate_pct':wins/games*100,
                'unique_champions':0,'kda':kda,'champion_picks':0}, pd.DataFrame(columns=empty_cols)
    grouped = (picked_players.groupby(['champion_id','champion'], dropna=False)
               .agg(picks=('gameid','size'),wins=('result','sum')).reset_index())
    grouped['wins'] = grouped['wins'].astype(int)
    grouped['win_rate_pct'] = grouped['wins'] / grouped['picks'] * 100
    grouped['pick_share_pct'] = grouped['picks'] / len(picked_players) * 100
    grouped = grouped.sort_values(['picks','wins','champion'], ascending=[False,False,True]).reset_index(drop=True)
    metrics = {'games':games,'wins':wins,'losses':games-wins,'win_rate_pct':wins/games*100,
               'unique_champions':int(picked_players.loc[picked_players['champion_id'].str.len()>0, 'champion_id'].nunique()),
               'kda':kda,'champion_picks':len(picked_players)}
    return metrics, grouped


def select_team_picks(teams: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """Join only team game IDs to player rows; guard against accidental fan-outs."""
    base = teams[['gameid','teamid','result']].rename(columns={'result':'team_result'})
    picks = players[['gameid','teamid','playerid','champion_id','champion','result']].copy()
    picks['teamid'] = picks['teamid'].astype('string').str.strip()
    result = base.merge(picks, on=['gameid','teamid'], how='left', validate='one_to_many', indicator=True)
    if (result['_merge'] != 'both').any() or result[['playerid','champion_id']].isna().any().any():
        raise ValueError('일부 팀 세트에서 선수 챔피언 픽 데이터를 연결하지 못했습니다.')
    if not (result['team_result'] == result['result']).all():
        raise ValueError('팀 승패와 해당 선수 승패가 일치하지 않습니다.')
    if result.duplicated(['gameid','teamid','playerid']).any():
        raise ValueError('팀 챔피언 픽 집계에 중복 선수 행이 있습니다.')
    counts = result.groupby(['gameid','teamid']).size()
    if not counts.eq(5).all():
        raise ValueError('팀 세트별 선수 행 5개 조건을 만족하지 않는 기록이 있습니다.')
    return result.drop(columns=['_merge','team_result'])


def render(root: Path) -> None:
    team_path = root/'data/processed/lck_teams_clean.csv'
    player_path = root/'data/processed/lck_players_clean.csv'
    if not team_path.is_file() or not player_path.is_file():
        st.error('팀 분석에 필요한 전처리 CSV가 없습니다. lck_teams_clean.csv 및 lck_players_clean.csv를 확인해 주세요.')
        return
    try:
        teams = load_teams(str(team_path),team_path.stat().st_mtime_ns)
        players = load_players(str(player_path),player_path.stat().st_mtime_ns)
        if 'teamid' not in players.columns:
            raise ValueError('선수 CSV에 teamid 컬럼이 없습니다.')
    except (OSError, ValueError, pd.errors.ParserError) as exc:
        st.error('팀 통계 데이터를 불러오지 못했습니다. 전처리 CSV 구조를 확인해 주세요.')
        st.caption('오류 유형: ' + type(exc).__name__)
        return
    if teams.empty:
        st.warning('팀 CSV에 경기 기록이 없습니다.')
        return
    options = (teams[['teamid','teamname']].drop_duplicates()
               .sort_values(['teamname','teamid']))
    ids = options['teamid'].dropna().drop_duplicates().tolist()
    labels = options.groupby('teamid')['teamname'].first().to_dict()
    current = st.session_state.get('selected_team_id')
    if current not in ids:
        current = ids[0]
    selected_id = st.selectbox('팀 선택', ids, index=ids.index(current),
                               format_func=lambda tid:labels.get(tid,str(tid)),key='team_picker')
    st.session_state['selected_team_id'] = selected_id
    sub = teams[teams['teamid']==selected_id]
    years_available = sorted(int(x) for x in sub['year'].dropna().unique())
    c1,c2,c3,c4 = st.columns(4)
    with c1:
        years = st.multiselect('시즌(연도)',years_available,default=years_available,key=f'team_years_{selected_id}')
    ys = sub[sub['year'].isin(years)]
    splits_available = sorted(ys['split'].unique().tolist())
    with c2:
        splits = st.multiselect('대회 / 스플릿',splits_available,default=splits_available,
                                key=f'team_splits_{selected_id}_{tuple(years)}')
    with c3:
        stage = st.selectbox('정규·플레이오프',['전체','정규시즌','플레이오프'],key=f'team_stage_{selected_id}')
    with c4:
        fearless = st.selectbox('피어리스 적용 상태',['전체','applied','not_applied'],
                                format_func=lambda v:{'전체':'전체','applied':'적용',
                                                      'not_applied':'미적용'}[v],
                                key=f'team_fearless_{selected_id}')
    selected = sub[sub['year'].isin(years)&sub['split'].isin(splits)].copy()
    if stage != '전체':
        selected = selected[pd.to_numeric(selected['playoffs'],errors='coerce').eq(
            1 if stage=='플레이오프' else 0)]
    if fearless != '전체':
        selected = selected[selected['fearless_status']==fearless]
    st.session_state['analysis_filters']['team'] = {
        'teamid':selected_id,'years':list(years),'splits':list(splits),
        'stage':stage,'fearless_status':fearless,
    }
    unknown = int(selected['fearless_status'].eq('unknown').sum())
    st.caption(f'선택된 팀: {labels.get(selected_id,selected_id)} · 조건에 맞는 팀별 세트: {len(selected):,}건'
               + (f' · 피어리스 미확인 {unknown:,}건' if fearless=='전체' else ''))
    if selected.empty:
        st.info('선택한 필터에 해당하는 팀 경기 기록이 없습니다.')
        return
    try:
        picks = select_team_picks(selected, players)
        metrics, champions = summarize_team(selected,picks)
    except ValueError as exc:
        st.error('팀별 챔피언 픽 계산에 필요한 경기 연결 정보를 검증하지 못했습니다.')
        st.caption('오류 유형: ' + type(exc).__name__)
        return
    a,b,c,d,e = st.columns(5)
    a.metric('출전 세트',f'{metrics["games"]:,}')
    b.metric('세트 승률',f'{metrics["win_rate_pct"]:.1f}%')
    c.metric('세트 승·패',f'{metrics["wins"]}승 {metrics["losses"]}패')
    d.metric('사용 챔피언',f'{metrics["unique_champions"]}종')
    e.metric('팀 합산 KDA',f'{metrics["kda"]:.2f}' if metrics['kda'] is not None else '계산 불가')
    st.subheader('팀 챔피언 활용')
    st.caption('픽 횟수는 팀 소속 선수 5명의 픽을 합산한 횟수이며, 픽 비중의 분모는 해당 팀 전체 챔피언 픽 수입니다.')
    show = champions[['champion','picks','wins','win_rate_pct','pick_share_pct']].copy()
    show.columns = ['챔피언','픽 횟수','승리','승률(%)','픽 비중(%)']
    st.dataframe(show,hide_index=True,use_container_width=True,
                 column_config={'승률(%)':st.column_config.NumberColumn(format='%.1f%%'),
                                '픽 비중(%)':st.column_config.NumberColumn(format='%.1f%%')})
    st.subheader('챔피언 픽 횟수 TOP 10')
    st.bar_chart(champions.head(10).set_index('champion')['picks'],x_label='챔피언',y_label='팀 픽 횟수')
    st.caption('산식: 세트 승률=팀 승리 세트/팀 전체 세트×100, 팀 합산 KDA=(팀 킬+팀 어시스트)/팀 데스. '
               '각 세트는 팀 행 1개, 챔피언 픽은 해당 팀 선수 행 5개에서 집계합니다.')
    st.caption("출처: Oracle's Elixir 기반 프로젝트 전처리 CSV · 필터된 팀별 세트 단위. "
               '피어리스 미확인 경기는 적용 확정 통계에서 제외하며 관찰된 차이만으로 인과관계를 확정하지 않습니다.')
    st.info('팀과 공식 문서 기반 AI 해설의 연결은 후속 단계에서 구현합니다.')
