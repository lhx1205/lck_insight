#!/usr/bin/env python3
"""05-6C: non-destructive LangGraph integration for deterministic stats and safe RAG handoff.

Run from the LCK_Insight root:
  python scripts/05_6C_langgraph_bridge.py --self-test
  python scripts/05_6C_langgraph_bridge.py --question '2025년 Faker의 승률을 알려줘'
  python scripts/05_6C_langgraph_bridge.py --question '2025 LCK Cup 피어리스 드래프트 규칙은?'

Only the --self-test report is written. NO GMS requests, Chroma writes, or mutation of
04-10A/B/C files. Official candidates are not approved and never treated as evidence.
"""
from __future__ import annotations
import argparse
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import TypedDict

ROOT = Path(__file__).resolve().parent.parent


def _load(filename: str, name: str):
    target = ROOT / 'scripts' / filename
    if not target.is_file():
        raise FileNotFoundError(f'Missing prerequisite: {target}')
    spec = importlib.util.spec_from_file_location(name, target)
    if not spec or not spec.loader:
        raise RuntimeError(f'Cannot load: {filename}')
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


bridge = _load('05_6B_grounding_bridge.py', 'lck_05_6b')
router = bridge.load_router()


class State(TypedDict, total=False):
    question: str
    retrieval: dict
    answer: dict
    trace: list[str]


def assemble_answer(result: dict) -> dict:
    """Only Python-computed numbers are answered; no unscreened document claims."""
    route = result['route']
    st = result.get('stats_result')
    if route in ('player_stats', 'team_stats') and st and st['status'] == 'computed':
        name = st['matched_name']
        year_text = ', '.join(map(str, st['filters']['years'])) if st['filters']['years'] else '전체 기간'
        rate = st['win_rate_pct']
        kda = f"{st['kda']:.2f}" if st['kda'] is not None else '분모 0으로 산출 불가'
        message = (f"{name}의 {year_text} 선택 조건 내 세트 기록은 "
                   f"{st['games']}세트, {st['wins']}승 {st['losses']}패, "
                   f"세트 승률 {rate:.2f}%, 합산 KDA {kda}입니다. "
                   "이 수치는 Oracle's Elixir 경기 CSV를 Python으로 집계한 결과입니다.")
        return {'status':'computed_stats_only','answer':message,'sources':[{
            'source_type':'csv_computed_statistics', 'provider':st['source_provider'],
            'file':st['source_file'], 'filters':st['filters'], 'games':st['games'],
            'formulae':st['formulae']}], 'limitations':[
                'CSV 통계이며 Riot 공식 규정 문서 인용이 아닙니다.',
                '공식 문서 지식과 통계의 혼합 답변은 아직 지원하지 않습니다.']}
    if st and st['status'] == 'no_matching_rows':
        return {'status':'no_matching_rows','answer':'선택된 조건에 해당하는 경기 기록이 없습니다.', 'sources':[], 'limitations':[]}
    if route in ('official_rule','official_patch','official_rule_patch'):
        return {'status':'pending_official_evidence','answer':
                '공식 문서 후보를 찾았지만 Prompt 2 승인과 인용 검증이 아직 이루어지지 않아 규정·패치 내용은 답변하지 않습니다.',
                'sources':[], 'limitations':['후보 목록은 승인된 근거 문서가 아닙니다.']}
    if route in ('champion_knowledge','champion_mixed'):
        return {'status':'deferred_existing_champion_rag','answer':
                '챔피언 질문은 기존 04-10C 파이프라인으로 전달할 대상입니다. 05-6C에서는 임의 실행하지 않습니다.',
                'sources':[], 'limitations':['기존 챔피언 RAG 호출은 후속 통합 단계에서 연동합니다.']}
    return {'status':'needs_clarification','answer':'질문의 분석 대상을 하나로 특정하거나 지원하는 질문 유형으로 다시 입력해 주세요.', 'sources':[], 'limitations':[]}


def build_graph(catalogs, players=None, teams=None, manifest=None):
    from langgraph.graph import StateGraph, START, END

    def retrieve(state: State):
        result = bridge.dispatch(state['question'], catalogs, players=players, teams=teams, manifest=manifest)
        return {'retrieval':result, 'trace':state.get('trace', [])+['retrieve']}

    def generate(state: State):
        return {'answer':assemble_answer(state['retrieval']), 'trace':state.get('trace', [])+['generate']}

    graph = StateGraph(State)
    graph.add_node('retrieve', retrieve)
    graph.add_node('generate', generate)
    graph.add_edge(START, 'retrieve')
    graph.add_edge('retrieve', 'generate')
    graph.add_edge('generate', END)
    return graph.compile()


def self_test():
    import pandas as pd
    catalog = ({'Azir':{'아지르','Azir'}},{'player:test':{'페이커'}},{'team:test':{'테스트팀'}})
    players = pd.DataFrame([{'gameid':'g1','playerid':'player:test','playername':'페이커','year':2025,
            'split':'Cup','playoffs':0,'fearless_status':'applied','champion_id':'Azir',
            'result':1,'kills':2,'deaths':1,'assists':4}])
    tests = []
    app = build_graph(catalog, players=players, manifest=[{'document_id':'fearless_lck_2025_intro',
        'document_type':'fearless_summary','title':'발표 기반 요약', 'source_kind':'official_source_based_summary'}])
    examples = [('stats','2025년 페이커의 승률을 알려줘','computed_stats_only'),
                ('rules','2025 LCK Cup 피어리스 드래프트 규칙은?','pending_official_evidence'),
                ('champion','아지르의 스킬을 알려줘','deferred_existing_champion_rag'),
                ('ambiguous','2025년 승률을 알려줘','needs_clarification')]
    for label, question, expected in examples:
        data = app.invoke({'question':question, 'trace':[]})
        passed = data['trace'] == ['retrieve','generate'] and data['answer']['status']==expected
        if label=='rules':
            passed = passed and data['answer']['sources']==[] and len(data['retrieval']['document_candidates']['candidate_documents'])==1
        if label=='stats':
            passed = passed and data['retrieval']['stats_result']['games']==1 and data['answer']['sources'][0]['source_type']=='csv_computed_statistics'
        tests.append({'test':label,'passed':bool(passed),'status':data['answer']['status']})
    return tests


def main():
    p = argparse.ArgumentParser()
    choice = p.add_mutually_exclusive_group(required=True)
    choice.add_argument('--self-test', action='store_true')
    choice.add_argument('--question')
    args = p.parse_args()
    if args.self_test:
        tests = self_test()
        passed = sum(t['passed'] for t in tests)
        report = {'stage':'05-6C','status':'offline_graph_test_pass' if passed==len(tests) else 'offline_graph_test_fail',
                  'checked_at_utc':datetime.now(timezone.utc).isoformat(), 'passed':passed,'total':len(tests),
                  'tests':tests,'graph_nodes':['retrieve','generate'],
                  'limitations':['Prompt1/2/3 and GMS not executed', 'No live RAG document approvals or semantic fact validation',
                                 'Champion RAG execution and mixed questions are not yet connected',
                                 'This integration provides only CSV-computed answers and safe official-evidence handoff'],
                  'writes':['reports/05_6C_langgraph_bridge_validation.json']}
        target = ROOT/'reports/05_6C_langgraph_bridge_validation.json'
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f'[05-6C] {report["status"]}: {passed}/{len(tests)}')
        print('[05-6C] report: reports/05_6C_langgraph_bridge_validation.json')
        if passed!=len(tests):
            raise SystemExit(1)
    else:
        catalogs = router.load_aliases(ROOT)
        final = build_graph(catalogs).invoke({'question':args.question, 'trace':[]})
        print(json.dumps(final,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
