#!/usr/bin/env python3
"""LCK Insight 04-10C — live LangGraph retrieve -> generate with approved evidence.

Usage from repository root:
 python scripts/04_10C_langgraph_pipeline.py --dry-run
 python scripts/04_10C_langgraph_pipeline.py
 python scripts/04_10C_langgraph_pipeline.py --question '아지르의 스킬을 알려줘' --champion Azir

Unlike reading 04-10A/B output files, each normal run invokes Prompt1, Prompt2,
GMS embedding and Prompt3 for the supplied question. Chroma collections read only.
Does not overwrite 04-10A/B output. This stage proves LangGraph execution on
one sample; 04-10D will handle adversarial / multiple question testing.
"""
import argparse
import importlib.util
import json
import os
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = 'https://gms.ssafy.io/gmsapi/api.openai.com/v1/'


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def import_script(name, alias):
    path = ROOT / 'scripts' / name
    require(path.is_file(), f'Missing prerequisite script: {path}')
    spec = importlib.util.spec_from_file_location(alias, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true', help='Check prerequisites and Chroma metadata only; no API, no write')
    ap.add_argument('--question', default='아지르의 스킬과 2025 LCK Cup 피어리스 드래프트 규칙을 설명해 줘')
    ap.add_argument('--champion', default='Azir', help='Exact Data Dragon champion ID')
    ap.add_argument('--as-of', default=None, help='Optional YYYY-MM-DD for temporal rulebook exclusion')
    ap.add_argument('--patch-version', default=None, help='Optional exact patch, e.g. 26.14')
    ap.add_argument('--model', default=None, help='Prompt3 model override')
    args = ap.parse_args()
    if args.as_of:
        date.fromisoformat(args.as_of)
    a = import_script('04_10A_connect_prompt_retrieval.py','lck_stage_a')
    b = import_script('04_10B_generate_grounded_answer.py','lck_stage_b')
    code = a.load04_5(ROOT)
    p = ROOT / 'data/processed'
    manifest = code.read_jsonl(p/'04_4_official_manifest.jsonl')
    docs = code.read_jsonl(p/'04_4_official_documents.jsonl')
    manifest_by, docs_by, required = code.validate_input(manifest, docs, args.champion)
    name = next((x.get('title','').split(' 챔피언')[0] for x in manifest if x['document_id']==required),args.champion)

    from chromadb import PersistentClient
    cpath = ROOT/'data/chroma'
    require(cpath.is_dir(),f'Missing Chroma directory: {cpath}')
    client = PersistentClient(path=str(cpath))
    rag1 = client.get_collection('lck_champion_meta')
    rag2 = client.get_collection('lck_official_docs')
    before = [rag1.count(),rag2.count()]
    require(before[0] == 173 and before[1] >= 244,f'Unexpected Chroma counts: {before}')
    for col in (rag1,rag2):
        require((col.metadata or {}).get('embedding_dimension') == 1536,'Embedding dimension mismatch')
        require((col.metadata or {}).get('embedding_model') == 'text-embedding-3-small','Embedding model mismatch')
    item = rag1.get(ids=[f'champion:{args.champion}'],include=['documents','metadatas'])
    require(len(item['ids'])==1, f'RAG1 champion missing: {args.champion}')

    try:
        from langgraph.graph import StateGraph, START, END
        from typing import TypedDict
    except ImportError as e:
        raise RuntimeError('Install langgraph with: pip install langgraph') from e

    class State(TypedDict, total=False):
        question: str
        champion_id: str
        retrieval: dict
        answer: dict
        trace: list

    if args.dry_run:
        print(f'[04-10C] DRY RUN PASS: rag1={before[0]} rag2={before[1]}; prompt scripts and LangGraph import OK')
        print('[04-10C] no GMS calls; no Chroma writes; no output files modified')
        return

    from dotenv import load_dotenv
    from langchain_openai import ChatOpenAI, OpenAIEmbeddings
    load_dotenv(ROOT/'.env')
    key = os.getenv('GMS_KEY','').strip()
    p12model = os.getenv('GMS_CHAT_MODEL','').strip()
    require(key and p12model, 'Set GMS_KEY and GMS_CHAT_MODEL in .env')
    url = os.getenv('GMS_BASE_URL',BASE)
    model12 = ChatOpenAI(model=p12model,api_key=key,base_url=url,timeout=90,max_retries=1)
    model3id = args.model or os.getenv('GMS_PROMPT3_MODEL','').strip() or 'gpt-6.1-sol'
    model3 = ChatOpenAI(model=model3id,api_key=key,base_url=url,timeout=120,max_retries=1)
    embeddings = OpenAIEmbeddings(model='text-embedding-3-small', dimensions=1536,api_key=key,base_url=url)

    def retrieve(state: State):
        parsed = code.prompt1(model12,args.champion,name,state['question'])
        candidates = code.local_search(manifest,parsed['queries'],name,args.champion,required,12)
        require(required in candidates,'Mandatory champion document not found')
        chosen = code.prompt2(model12,f'champion:{args.champion}',state['question'],parsed['queries'],
                              candidates,manifest_by,docs_by,required)['selected_document_ids']
        require(required in chosen and set(chosen).issubset(set(candidates)),'Prompt2 selected unauthorized document')
        selected = []
        for docid in chosen:
            res = rag2.get(where={'document_id':docid},include=['documents','metadatas'])
            for rid,txt,md in zip(res['ids'],res['documents'],res['metadatas']):
                md = md or {}
                if not a.safe_regular_2025(md) or not a.safe_as_of(md,args.as_of):
                    continue
                # When an exact patch is requested, patch sections must enter Prompt3
                # exclusively through exact_patch_chunks below. Prompt2 may already
                # have selected that same section, which otherwise duplicates its ID
                # and makes 04-10B.prepare raise Duplicate/empty patch evidence.
                # This also prevents an unrelated patch selected by Prompt2 from
                # bypassing the explicit (patch_version, champion_id) filter.
                if args.patch_version and md.get('document_type') == 'patch_section':
                    continue
                selected.append({'chunk_id':rid,'document_id':docid,'text':txt,'metadata':md})
        require(any(v['document_id']==required for v in selected),'No approved champion detail chunk')
        patchchunks = []
        if args.patch_version:
            res = rag2.get(where={'$and':[{'document_type':'patch_section'},
                                            {'patch_version':args.patch_version},
                                            {'champion_id':args.champion}]},include=['documents','metadatas'])
            for rid,txt,md in zip(res['ids'],res['documents'],res['metadatas']):
                patchchunks.append({'chunk_id':rid,'document_id':md.get('document_id',''), 'text':txt,'metadata':md})
        # Run actual semantic retrieval for diagnosis only. Never pass results as Prompt3 evidence.
        vec = embeddings.embed_query(state['question'])
        require(len(vec)==1536,'Unexpected query embedding dimension')
        hits = rag2.query(query_embeddings=[vec],n_results=min(5,before[1]),include=['metadatas','distances'])
        diagnostic = [{'document_id':m.get('document_id',''), 'distance':round(float(d),6)}
                      for m,d in zip(hits['metadatas'][0],hits['distances'][0])]
        raw = {'stage':'04-10A','status':'prompt1_prompt2_retrieval_connected_pending_prompt3',
               'question':state['question'],'champion_id':args.champion,'as_of':args.as_of,
               'patch_version':args.patch_version,'prompt1':parsed,'candidate_ids':candidates,
               'selected_document_ids':chosen,'selected_chunks':selected,'exact_patch_chunks':patchchunks,
               'semantic_top5':diagnostic,'rag2_count_before_after':[before[1],before[1]]}
        return {'retrieval':raw,'trace':state.get('trace',[])+['retrieve']}

    def generate(state: State):
        raw = state['retrieval']
        evidence = b.prepare(raw)
        system = (
          '너는 LCK Insight의 Prompt3이다. 오직 approved_evidence만 보고 한국어로 답하라. '
          '반드시 JSON 객체만 출력한다: {"claims":[],"uncertainties":[]}. '
          '각 claim은 {"statement":한국어 사실 문장,"evidence_ids":[근거 ID],"support_quote":원문 연속 구절}이다. '
          'claim마다 사실 하나, 승인된 근거 ID 1~3개, 원문과 완전히 같은 8~170자 구절을 사용하라. '
          'claims 최대 14, uncertainties 최대 8. 출처 없는 정보는 uncertainties로 표시하라. '
          '2025 Cup 규정을 정규시즌으로 일반화하지 말고, 최신 규정을 과거 경기로 소급하지 마라. '
          '일반 규정집의 피어리스 정의는 특정 대회 도입 증거가 아니다. '
          '특정 패치에 관한 사실은 정확한 패치 근거가 없으면 단정하지 마라. '
          '16.21.1 챔피언 스냅샷을 2025년 당시 스킬 상태와 동일하다고 단정하지 마라. '
          '근거가 없으면 주장하지 마라.'
        )
        req = {'question':state['question'],'champion_id':args.champion,'as_of':args.as_of,
               'patch_version':args.patch_version,'approved_evidence':evidence}
        response = model3.invoke([('system',system),('human',json.dumps(req,ensure_ascii=False))])
        candidate = b.parse_json_text(response.content)
        valid = b.validate_answer(candidate,evidence)
        payload = {'stage':'04-10C','status':'structurally_grounded_pending_manual_semantic_review',
                   'question':state['question'],'model':model3id,**valid,
                   'sources':[{'evidence_id':e['evidence_id'],'document_id':e['document_id'],
                               'source_url':e['source_url'],'source_file':e['source_file'],
                               'source_page':e['source_page']} for e in evidence
                              if e['evidence_id'] in valid['used_evidence_ids']]}
        return {'answer':payload,'trace':state.get('trace',[])+['generate']}

    graph = StateGraph(State)
    graph.add_node('retrieve',retrieve)
    graph.add_node('generate',generate)
    graph.add_edge(START,'retrieve')
    graph.add_edge('retrieve','generate')
    graph.add_edge('generate',END)
    app = graph.compile()
    final = app.invoke({'question':args.question,'champion_id':args.champion,'trace':[]})
    after = [rag1.count(),rag2.count()]
    require(before==after,'Chroma counts changed unexpectedly')
    require(final['trace']==['retrieve','generate'],'LangGraph node order mismatch')
    raw = final['retrieval']; answer = final['answer']
    report = {
      'stage':'04-10C','status':'langgraph_two_nodes_executed_pending_multicase_validation',
      'created_at_utc':datetime.now(timezone.utc).isoformat(),
      'question':args.question,'champion_id':args.champion,'as_of':args.as_of,
      'patch_version':args.patch_version,'node_trace':final['trace'],
      'prompt1_intent':raw['prompt1'].get('intent'),
      'candidate_count':len(raw['candidate_ids']),'selected_document_ids':raw['selected_document_ids'],
      'selected_chunk_count':len(raw['selected_chunks']),
      'exact_patch_chunk_count':len(raw['exact_patch_chunks']),
      'diagnostic_semantic_top5':raw['semantic_top5'],
      'claim_count':len(answer['claims']),'uncertainty_count':len(answer['uncertainties']),
      'used_evidence_count':len(answer['used_evidence_ids']),
      'chroma_count_before':before,'chroma_count_after':after,
      'checks':{'two_live_graph_nodes_executed':True,'prompt1_prompt2_reexecuted':True,
                'prompt3_reexecuted':True,'unapproved_semantic_hits_not_used_as_evidence':True,
                'no_chroma_writes':True,'no_04_10A_04_10B_output_overwrite':True},
      'limitations':['Structural ID/quote checks do not prove semantic entailment.',
                     'This run is one question; 04-10D must test multiple intents and missing evidence.',
                     '2025 amended notice and early 2026 rulebook availability remain limited.']
    }
    answer_path = p/'04_10C_langgraph_answer.json'
    report_path = ROOT/'reports/04_10C_langgraph_report.json'
    answer_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.parent.mkdir(parents=True,exist_ok=True)
    answer_path.write_text(json.dumps(answer,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('[04-10C] status: '+report['status'])
    print(f'[04-10C] nodes={" -> ".join(final["trace"])}; candidates={len(raw["candidate_ids"])} selected={len(raw["selected_document_ids"])} chunks={len(raw["selected_chunks"])}')
    print(f'[04-10C] model={model3id}; claims={len(answer["claims"])} uncertainties={len(answer["uncertainties"])}')
    print(f'[04-10C] Chroma unchanged: rag1={after[0]} rag2={after[1]}')
    print('[04-10C] answer: data/processed/04_10C_langgraph_answer.json')
    print('[04-10C] report: reports/04_10C_langgraph_report.json')


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        print(f'[04-10C] FAILED: {type(exc).__name__}: {exc}',file=sys.stderr)
        sys.exit(1)
