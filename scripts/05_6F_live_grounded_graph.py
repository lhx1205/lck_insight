#!/usr/bin/env python3
"""LCK Insight 05-6F: live, read-only Prompt1 -> Prompt2 -> Prompt3 for rule/patch Q&A.

From the LCK_Insight repository root:
    python scripts/05_6F_live_grounded_graph.py --self-test
    python scripts/05_6F_live_grounded_graph.py --question '2025 LCK Cup 피어리스 드래프트 규칙은?' --as-of 2025-02-01

Preserves all previous 04/05 scripts, Chroma collections, CSVs, and API model settings.
Player/team questions reuse verified Python statistics (no model-generated numbers).
Champion questions remain delegated to the existing 04-10C path until a later integration.
Only existing, scoped Chroma chunks can become Prompt2-approved evidence.
This stage performs structural citation validation, not independent semantic fact-checking.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import TypedDict

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / 'scripts'
BASE = 'https://gms.ssafy.io/gmsapi/api.openai.com/v1/'
EXACT_PATCH = re.compile(r'(?<!\d)(?:1[4-6]|2[4-6])\.\d{1,2}(?!\d)')


def load_existing(filename: str, alias: str):
    path = SCRIPTS / filename
    if not path.is_file():
        raise FileNotFoundError(f'Missing prerequisite script: {filename}')
    spec = importlib.util.spec_from_file_location(alias, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'Could not import prerequisite script: {filename}')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def previous_modules():
    return {
        'router': load_existing('05_6A_question_router.py', 'lck_05_6fa'),
        'bridge': load_existing('05_6B_grounding_bridge.py', 'lck_05_6fb'),
        'offline': load_existing('05_6C_langgraph_bridge.py', 'lck_05_6fc'),
        'gate': load_existing('05_6E_rule_evidence_gate.py', 'lck_05_6fe'),
        'p12': load_existing('04_5_select_official_documents.py', 'lck_05_6f04p12'),
        'p3': load_existing('04_10B_generate_grounded_answer.py', 'lck_05_6f04p3'),
    }


def limited_patch(question: str, arg_patch: str | None) -> str | None:
    found = set(EXACT_PATCH.findall(question))
    if len(found) > 1:
        raise ValueError('질문에 서로 다른 패치 버전이 포함되었습니다. 하나만 지정해 주세요.')
    if arg_patch and not EXACT_PATCH.fullmatch(arg_patch):
        raise ValueError('패치 버전 형식이 올바르지 않습니다.')
    if arg_patch and found and arg_patch not in found:
        raise ValueError('질문과 --patch-version 값이 서로 다릅니다.')
    return arg_patch or next(iter(found), None)


def iso_on_or_before(value, as_of: str | None) -> bool:
    if not as_of:
        return True
    try:
        return date.fromisoformat(str(value)[:10]) <= date.fromisoformat(as_of)
    except (ValueError, TypeError):
        return False


def eligible_chunks(entries: list[dict], question: str, route: str, as_of: str | None,
                    patch: str | None, champion_id: str | None, gate) -> tuple[list[dict], dict]:
    """Strict allowlist of indexed chunks; no semantic hits or raw manifest become evidence."""
    wants_rule = route in ('official_rule', 'official_rule_patch')
    wants_patch = route in ('official_patch', 'official_rule_patch')
    counters = {'indexed_examined':len(entries),'excluded_by_policy':0,'patch_exact_required':wants_patch and not bool(patch)}
    allowed = []
    for x in entries:
        md = x['metadata']
        typ = md.get('document_type')
        if wants_rule and typ in ('rulebook_evidence', 'fearless_summary'):
            ok, reason = gate.decide(md, question, as_of)
            # A definition clause does not establish Cup adoption. Allow only for
            # general-definition questions (not requests about an event).
            if ok and reason == 'definition_clause_only_not_event_adoption':
                _, cup, regular = gate.classify(question)
                if cup or regular or not as_of:
                    ok = False
            if ok:
                allowed.append(x)
            else:
                counters['excluded_by_policy'] += 1
        elif wants_patch and typ == 'patch_section':
            if not patch or str(md.get('patch_version','')) != patch:
                continue
            if champion_id and md.get('champion_id') != champion_id:
                continue
            # Without verified publication date, an as-of date cannot establish
            # that a patch was already released; never infer dates from version.
            if as_of and not iso_on_or_before(md.get('published_date'), as_of):
                counters['excluded_by_policy'] += 1
                continue
            allowed.append(x)
    allowed.sort(key=lambda e: (str(e['metadata'].get('document_id','')), e['chunk_id']))
    # Explicit cap is reported; do not silently clip allowed evidence in Prompt2.
    if len(allowed) > 24:
        counters['candidate_limit_reached'] = True
        allowed = allowed[:24]
    else:
        counters['candidate_limit_reached'] = False
    counters['eligible_chunks'] = len(allowed)
    return allowed, counters


def prompt1_official(model, question, route, p12):
    """Reuse 04-5 llm_json + GMS_CHAT_MODEL without a fictitious champion ID."""
    prompt = (
        '너는 LCK/LoL 공식 자료 검색어 분석기다. 반드시 JSON 객체만 출력해. '
        '필드: intent (official_rule|official_patch|official_rule_patch), '
        'queries ([{"query":string,"type":"fearless_rule"|"patch_note"}]). 1~3개. '
        '사용자 질문에 없는 패치 번호, 챔피언, 시행일, 대회를 지어내지 마. '
        '챔피언 ID는 필수가 아니며 특정 챔피언을 임의로 선택하지 마.'
    )
    reply = p12.llm_json(model, prompt, {'question':question, 'route':route})
    if not isinstance(reply,dict) or reply.get('intent') not in ('official_rule','official_patch','official_rule_patch'):
        raise ValueError('Prompt1 intent/schema mismatch')
    q = reply.get('queries')
    if not isinstance(q, list) or not 1 <= len(q) <= 3 or any(
        not isinstance(a,dict) or a.get('type') not in ('fearless_rule','patch_note')
        or not isinstance(a.get('query'),str) or not a['query'].strip() or len(a['query']) > 160 for a in q
    ):
        raise ValueError('Prompt1 invalid queries')
    # Route/candidate scope always comes from code, NEVER from the LLM keywords.
    return {'intent':reply['intent'], 'queries':[{'query':a['query'].strip(),'type':a['type']} for a in q]}


def prompt2_approve(model, question, search_terms, entries, p12) -> list[str]:
    if not entries:
        return []
    candidates = [{'chunk_id':e['chunk_id'], 'document_id':e['metadata'].get('document_id'),
                   'title':e['metadata'].get('title'), 'document_type':e['metadata'].get('document_type'),
                   'source_kind':e['metadata'].get('source_kind'), 'excerpt':e['text'][:450]} for e in entries]
    instruction = (
        '너는 LCK 공식 문서 근거 선별자다. 전달된 후보 chunk_id만 선택할 수 있다. '
        '반드시 JSON 객체만 반환하라: {"selected_chunk_ids":[string]}. '
        '질문을 직접 뒷받침할 근거만 선택하라. 불충분하면 빈 배열을 반환하라. '
        '공식 발표 기반 프로젝트 요약은 공식 규정집 원문이 아니다. '
        '규칙 정의 조항은 대회 도입 사실의 증거가 아니다. '
        '후보에 없는 URL, 규정, 패치, 문서 ID를 만들지 마라.'
    )
    response = p12.llm_json(model, instruction, {
        'question':question,'search_terms':search_terms,'candidates':candidates})
    selected = response.get('selected_chunk_ids') if isinstance(response,dict) else None
    valid_ids = {e['chunk_id'] for e in entries}
    if (not isinstance(selected,list) or len(selected) != len(set(map(str,selected)))
        or any(not isinstance(v,str) or v not in valid_ids for v in selected)):
        raise ValueError('Prompt2 selected unknown or duplicated chunk IDs')
    return selected


def make_evidence(entries: list[dict], approved_ids: list[str]) -> list[dict]:
    whitelist = set(approved_ids)
    results = []
    for e in entries:
        if e['chunk_id'] not in whitelist:
            continue
        md = e['metadata']
        results.append({'evidence_id':e['chunk_id'], 'document_id':md.get('document_id',''),
            'title':md.get('title') or md.get('document_id',''), 'text':e['text'],
            'source_kind':md.get('source_kind') or 'indexed_document',
            'document_type':md.get('document_type'), 'source_url':md.get('source_url') or None,
            'source_file':md.get('source_file') or None, 'source_page':md.get('source_page') or None,
            'effective_date':md.get('effective_date') or None,
            'scope_note':('공식 발표 기반 프로젝트 요약이며 규정집 원문이 아님' if
                           md.get('document_type')=='fearless_summary' else
                           '해당 문서의 실제 인용 가능 범위를 초과해 일반화하지 말 것')})
    return results


def generate_official(model, question, approved_evidence, p3):
    if not approved_evidence:
        return {'status':'insufficient_evidence', 'answer':'확인된 공식 근거가 부족하여 규정·패치의 구체적인 내용을 답변할 수 없습니다.',
                'claims':[], 'sources':[], 'uncertainties':['승인된 검색 문서 근거가 없습니다.']}
    instruction = (
        '너는 LCK Insight의 Prompt 3이다. 오직 제공된 approved_evidence에 명시된 사실만 한국어로 설명해. '
        '답변은 JSON 객체 {"claims":[],"uncertainties":[]}만 반환한다. '
        'claim은 {"statement": 짧은 사실 문장, "evidence_ids":[실제 ID], '
        '"support_quote": 출처 본문에서 그대로 복사한 연속된 8~170자 구절} 형식이다. '
        '주장마다 근거 ID 1~3개, 최대 주장 8개, 불확실한 사항 최대 5개로 제한한다. '
        '원문에 없는 내용을 만들지 말고 근거가 부족한 부분은 uncertainties로 적는다. '
        '공식 발표 기반 프로젝트 요약을 공식 규정 원문이라고 부르지 마라. '
        'LCK Cup 도입 사실을 모든 정규시즌에 일반화하지 마라. '
        '일반 규정의 정의만으로 특정 대회 적용을 확정하지 마라. '
        '챔피언 패치 버전은 규칙의 시행일이 아니며 역사적 게임에 현재 수치를 소급하지 마라. '
        '실제 확인되지 않은 경기별 적용 사실, 패치 효과의 인과, 선수 의도를 추측하지 마라.'
    )
    raw = p3.parse_json_text(model.invoke([('system', instruction),
        ('human', json.dumps({'question':question,'approved_evidence':approved_evidence},ensure_ascii=False))]).content)
    verified = p3.validate_answer(raw, approved_evidence)
    used = set(verified['used_evidence_ids'])
    sources = [{'evidence_id':e['evidence_id'], 'document_id':e['document_id'],
                'title':e['title'], 'source_kind':e['source_kind'], 'document_type':e['document_type'],
                'source_url':e['source_url'], 'source_file':e['source_file'], 'source_page':e['source_page']}
               for e in approved_evidence if e['evidence_id'] in used]
    return {'status':'structurally_grounded_pending_semantic_review' if verified['claims'] else 'insufficient_evidence',
            **verified,'sources':sources,
            'limitations':['인용 ID와 원문 구절 일치는 구조적 검사이며 문장 의미가 반드시 참이라는 증명은 아닙니다.']}


class GraphState(TypedDict, total=False):
    question: str
    route: str
    retrieval: dict
    approved_evidence: list[dict]
    answer: dict
    trace: list[str]


def create_graph(args, modules):
    from langgraph.graph import StateGraph, START, END
    from chromadb import PersistentClient
    from dotenv import load_dotenv
    from langchain_openai import ChatOpenAI

    router, bridge, offline = modules['router'], modules['bridge'], modules['offline']
    gate, p12, p3 = modules['gate'], modules['p12'], modules['p3']
    catalogs = router.load_aliases(ROOT)
    routed = router.route(args.question, catalogs)
    route = routed['route']
    patch = limited_patch(args.question, args.patch_version)
    wants_official = route in ('official_rule','official_patch','official_rule_patch')
    if wants_official:
        load_dotenv(ROOT/'.env')
        key = os.getenv('GMS_KEY','').strip()
        p12_name = os.getenv('GMS_CHAT_MODEL','').strip()
        p3_name = os.getenv('GMS_PROMPT3_MODEL','').strip() or 'gpt-6.1-sol'
        if not key or not p12_name:
            raise RuntimeError('GMS_KEY and GMS_CHAT_MODEL must be present in local .env')
        endpoint = os.getenv('GMS_BASE_URL', BASE)
        model12 = ChatOpenAI(model=p12_name,api_key=key,base_url=endpoint,timeout=90,max_retries=1)
        model3 = ChatOpenAI(model=p3_name,api_key=key,base_url=endpoint,timeout=120,max_retries=1)
        folder = ROOT/'data/chroma'
        if not folder.is_dir():
            raise RuntimeError('data/chroma not found')
        client = PersistentClient(path=str(folder))
        col = client.get_collection('lck_official_docs')
        rag1 = client.get_collection('lck_champion_meta')
        before = [rag1.count(),col.count()]
        if before[0] != 173 or before[1] < 244:
            raise RuntimeError('Unexpected RAG collection sizes')
        if any((c.metadata or {}).get('embedding_dimension') != 1536 or
               (c.metadata or {}).get('embedding_model') != 'text-embedding-3-small' for c in (rag1,col)):
            raise RuntimeError('Chroma embedding settings mismatch')
    else:
        col = rag1 = model12 = model3 = None
        before = None

    def retrieve(state: GraphState):
        if not wants_official:
            existing = bridge.dispatch(state['question'], catalogs)
            return {'route':route, 'retrieval':existing, 'trace':state.get('trace',[])+['retrieve']}
        # Deterministic safety allowlist is applied before both Prompt2 and Prompt3.
        # Prompt1 may supply candidate keywords but cannot override allowlist scope.
        data = col.get(include=['documents','metadatas'])
        entries = [{'chunk_id':rid,'text':txt,'metadata':md or {}}
                   for rid,txt,md in zip(data['ids'],data['documents'],data['metadatas'])]
        if route in ('official_patch','official_rule_patch') and not patch and route=='official_patch':
            selected = []
            counts = {'indexed_examined':len(entries),'eligible_chunks':0,'patch_exact_required':True}
        else:
            selected, counts = eligible_chunks(entries,state['question'],route,args.as_of,patch,None,gate)
        # No usable evidence: return safely without unnecessary GMS model calls.
        p1 = (prompt1_official(model12, state['question'], route, p12) if selected
              else {'intent':route,'queries':[], 'status':'skipped_no_eligible_indexed_evidence'})
        p2_ids = prompt2_approve(model12,state['question'],p1['queries'],selected,p12) if selected else []
        approved_evidence = make_evidence(selected,p2_ids)
        safe_details = {'route':route, 'question':state['question'], 'as_of':args.as_of,
                        'patch_version':patch, 'prompt1':p1,'prompt2_selected_chunk_ids':p2_ids,
                        'counts':counts,'source_count':len(approved_evidence),
                        'chroma_before':before}
        return {'route':route,'retrieval':safe_details,'approved_evidence':approved_evidence,
                'trace':state.get('trace',[])+['retrieve']}

    def generate(state: GraphState):
        if not wants_official:
            answer = offline.assemble_answer(state['retrieval'])
        else:
            answer = generate_official(model3,state['question'],state.get('approved_evidence',[]),p3)
            after = [rag1.count(),col.count()]
            if before != after:
                raise RuntimeError('Chroma collection counts changed during read-only usage')
        return {'answer':answer, 'trace':state.get('trace',[])+['generate']}

    g = StateGraph(GraphState)
    g.add_node('retrieve', retrieve)
    g.add_node('generate', generate)
    g.add_edge(START,'retrieve')
    g.add_edge('retrieve','generate')
    g.add_edge('generate',END)
    return g.compile()


def self_test(mods):
    gate, p3 = mods['gate'], mods['p3']
    sample = {'chunk_id':'c1', 'text':'2025 LCK Cup에 피어리스 드래프트가 도입되었습니다. 추가 해석은 별도입니다.',
              'metadata':{'document_id':'fearless_lck_2025_intro','document_type':'fearless_summary',
                          'source_kind':'official_source_based_project_summary','event':'LCK Cup',
                          'published_date':'2024-10-29', 'title':'테스트 발표 요약'}}
    good = '2025 LCK Cup 피어리스 드래프트 규칙은?'
    bad_rule = {'chunk_id':'c2','text':'미래 규정', 'metadata':{'document_id':'lck_rulebook:2026-08:7.7.1.2',
                  'document_type':'rulebook_evidence','competition':'LCK_general',
                  'applicability':'clause_only','effective_date':'2026-09-18'}}
    accepted, counts = eligible_chunks([sample,bad_rule],good,'official_rule','2025-02-01',None,None,gate)
    evidence = make_evidence(accepted,['c1'])
    checked = p3.validate_answer({'claims':[{'statement':'2025 LCK Cup 피어리스 드래프트 도입 안내입니다.',
        'evidence_ids':['c1'],'support_quote':'2025 LCK Cup에 피어리스 드래프트가 도입되었습니다.'}],
        'uncertainties':[]},evidence)
    cases = [
        ('rule_kept',len(accepted)==1 and accepted[0]['chunk_id']=='c1'),
        ('future_excluded',counts['excluded_by_policy']>=1),
        ('no_fake_patch',limited_patch('2026년 패치 변경 사항은?',None) is None),
        ('exact_patch',limited_patch('26.14 패치 내용',None)=='26.14'),
        ('approved_only',len(evidence)==1 and evidence[0]['evidence_id']=='c1'),
        ('citation_verified',checked['used_evidence_ids']==['c1']),
        ('summary_labeled',evidence[0]['scope_note'].startswith('공식 발표 기반 프로젝트 요약')),
    ]
    rejected=False
    try:
        p3.validate_answer({'claims':[{'statement':'조작된 주장입니다.', 'evidence_ids':['fake'],
                        'support_quote':'2025 LCK Cup에 피어리스 드래프트가 도입되었습니다.'}], 'uncertainties':[]},evidence)
    except RuntimeError:
        rejected=True
    cases.append(('fake_citation_rejected',rejected))
    return [{'test':name,'passed':bool(ok)} for name,ok in cases]


def report_path(question, as_of, patch):
    data = json.dumps([question,as_of,patch],ensure_ascii=False)
    suffix = hashlib.sha256(data.encode('utf-8')).hexdigest()[:10]
    return ROOT/'reports'/f'05_6F_live_{suffix}.json'


def main():
    ap=argparse.ArgumentParser()
    mode=ap.add_mutually_exclusive_group(required=True)
    mode.add_argument('--self-test',action='store_true')
    mode.add_argument('--question')
    ap.add_argument('--as-of',default=None,help='YYYY-MM-DD (regulation effective/reference date, not patch version)')
    ap.add_argument('--patch-version',default=None,help='exact game patch, e.g. 26.14; never inferred from year')
    args=ap.parse_args()
    if args.as_of:
        date.fromisoformat(args.as_of)
    mods=previous_modules()
    if args.self_test:
        tests=self_test(mods)
        passed=sum(t['passed'] for t in tests)
        out={'stage':'05-6F','status':'offline_contract_pass' if passed==len(tests) else 'offline_contract_fail',
             'checked_at_utc':datetime.now(timezone.utc).isoformat(), 'passed':passed,'total':len(tests),
             'tests':tests,'limitations':['No GMS or Chroma call in --self-test; live execution and semantic review remain pending.']}
        path=ROOT/'reports/05_6F_contract_validation.json'
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f'[05-6F] offline_contract: {passed}/{len(tests)}')
        print('[05-6F] report: reports/05_6F_contract_validation.json')
        if passed!=len(tests):
            raise SystemExit(1)
        return
    path=report_path(args.question,args.as_of,args.patch_version)
    try:
        graph=create_graph(args,mods)
        final=graph.invoke({'question':args.question,'trace':[]})
        if final['trace']!=['retrieve','generate']:
            raise RuntimeError('Graph node trace mismatch')
        # Never persist approved source raw text or secrets into the user-facing report.
        out={'stage':'05-6F','status':final['answer'].get('status'),
             'checked_at_utc':datetime.now(timezone.utc).isoformat(),
             'question':args.question,'as_of':args.as_of,'patch_version':args.patch_version,
             'route':final.get('route'),'graph_nodes':final['trace'],
             'retrieval':final['retrieval'],'answer':final['answer'],
             'limitations':['문서 인용 구조 검증은 의미적 타당성 검증과 다릅니다.',
               '색인되지 않은 다른 공식 문서의 부재를 증명하지 않습니다.',
               '규정 정의·대회 적용 시점·패치 버전은 별도 범위입니다.']}
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f'[05-6F] status={out["status"]} route={out["route"]} nodes={" -> ".join(final["trace"])}')
        print(f'[05-6F] answer: {final["answer"].get("answer","")[:1200]}')
        print(f'[05-6F] used sources: {len(final["answer"].get("sources",[]))}')
        print('[05-6F] report: '+str(path.relative_to(ROOT)))
    except Exception as exc:
        # API/Chroma errors may carry credentials, endpoint details or internal prompts.
        # Do not show their raw exceptions in terminals, reports, or the Streamlit UI.
        failure={'stage':'05-6F','status':'failed_needs_review','question':args.question,
                 'error_type':type(exc).__name__,
                 'message':'연결 또는 검증 중 문제가 발생했습니다. 기존 데이터는 수정하지 않았습니다.'}
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(failure,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f'[05-6F] FAILED: {type(exc).__name__} (sensitive details hidden)')
        print('[05-6F] report: '+str(path.relative_to(ROOT)))
        raise SystemExit(1)

if __name__=='__main__':
    main()
