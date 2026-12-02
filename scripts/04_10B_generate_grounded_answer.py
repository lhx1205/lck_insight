#!/usr/bin/env python3
"""LCK Insight 04-10B: Prompt 3 grounded answer from 04-10A approved chunks.

Run at project root:
  python scripts/04_10B_generate_grounded_answer.py --dry-run
  python scripts/04_10B_generate_grounded_answer.py

Reads 04-10A JSON; no ChromaDB operations, no mutation of 04-10A output.
A citation+verbatim supporting snippet is mandatory for EVERY generated fact.
This is structural evidence validation, not independent semantic fact-checking.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_URL = 'https://gms.ssafy.io/gmsapi/api.openai.com/v1/'
DEFAULT_MODEL = 'gpt-6.1-sol'


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def norm(text):
    return ' '.join(str(text).split())


def parse_json_text(content):
    if isinstance(content, list):
        content = ''.join(c.get('text', '') for c in content if isinstance(c, dict) and c.get('type') == 'text')
    require(isinstance(content, str) and content.strip(), 'Prompt3 response is empty or non-text')
    s = content.strip()
    s = re.sub(r'^```(?:json)?\s*', '', s, count=1, flags=re.I)
    s = re.sub(r'\s*```$', '', s, count=1)
    try:
        return json.loads(s)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f'Prompt3 must return a JSON object; parse failure: {exc}') from exc


def prepare(raw):
    require(raw.get('stage') == '04-10A', 'Expected 04-10A retrieval result')
    require(raw.get('status') == 'prompt1_prompt2_retrieval_connected_pending_prompt3',
            '04-10A must be executed without --dry-run before Prompt3')
    selected = set(raw.get('selected_document_ids', []))
    require(selected and raw.get('question'), 'Missing question or Prompt2 approved document IDs')
    evidence = []
    seen = set()
    for chunk in raw.get('selected_chunks', []):
        docid = chunk.get('document_id', '')
        md = chunk.get('metadata') or {}
        cid = chunk.get('chunk_id', '')
        content = chunk.get('text', '')
        require(docid in selected, f'Non-approved chunk in selected_chunks: {docid}')
        require(bool(cid and content.strip()), 'Selected chunk missing ID or body')
        require(md.get('document_id') == docid, f'Chunk metadata document_id mismatch: {docid}')
        require(cid not in seen, f'Duplicate chunk ID: {cid}')
        seen.add(cid)
        # Defensive protection against misusing historical documents/future rulebooks as proof.
        require(md.get('applicability') != 'tournament_draft_historical',
                'Historical tournament draft may not support current-rule claims')
        as_of = raw.get('as_of')
        eff = md.get('effective_date')
        if as_of and md.get('document_type') == 'rulebook_evidence':
            require(bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(eff or ''))) and eff <= as_of,
                    f'Rulebook lacks eligible effective date: {docid}')
        if md.get('document_type') == 'rulebook_evidence' and md.get('applicability') == 'clause_only':
            # Clause can explain the rule mechanics, not tournament format adoption.
            note = 'This is a general RULE DEFINITION only: never assert event adoption from it.'
        else:
            note = 'Use only directly supported facts.'
        evidence.append({
            'evidence_id': cid,
            'document_id': docid,
            'text': content,
            'source_url': md.get('source_url') or None,
            'source_file': md.get('source_file') or None,
            'source_page': md.get('source_page') or None,
            'document_type': md.get('document_type') or None,
            'applicability': md.get('applicability') or None,
            'effective_date': eff,
            'scope_note': note,
        })
    require(evidence, 'Approved selected_chunks is empty; refuse to fabricate an answer')
    patch = raw.get('patch_version')
    if patch:
        # Only exact-patch evidence from 04-10A (validated for doc type + champion) allowed.
        for chunk in raw.get('exact_patch_chunks', []):
            md = chunk.get('metadata') or {}
            require(md.get('document_type') == 'patch_section' and md.get('patch_version') == patch
                    and md.get('champion_id') == raw.get('champion_id'), 'Incorrect exact patch candidate')
            cid = chunk.get('chunk_id', '')
            require(cid not in seen and chunk.get('text'), 'Duplicate/empty patch evidence')
            seen.add(cid)
            evidence.append({'evidence_id':cid, 'document_id':chunk.get('document_id'),
                             'text':chunk['text'], 'source_url':md.get('source_url') or None,
                             'source_file':md.get('source_file') or None,
                             'source_page':md.get('source_page') or None,
                             'document_type':'patch_section', 'applicability':'exact_patch_champion',
                             'effective_date':None, 'scope_note':'Only the exact requested patch and champion'})
    return evidence


def validate_answer(model_result, evidence):
    require(isinstance(model_result, dict), 'Prompt3 JSON must be an object')
    require(set(model_result).issubset({'claims','uncertainties'}), 'Unexpected Prompt3 JSON keys')
    claims = model_result.get('claims')
    uncertainties = model_result.get('uncertainties')
    require(isinstance(claims,list) and isinstance(uncertainties,list), 'claims and uncertainties must be arrays')
    require(len(claims) <= 14 and len(uncertainties) <= 8, 'Prompt3 output exceeded configured limits')
    known = {x['evidence_id']:x for x in evidence}
    used = set()
    lines = []
    checked = []
    for idx, claim in enumerate(claims, 1):
        require(isinstance(claim,dict), f'Claim {idx} must be an object')
        statement = claim.get('statement')
        ids = claim.get('evidence_ids')
        quote = claim.get('support_quote')
        require(isinstance(statement,str) and 5 <= len(statement.strip()) <= 450,
                f'Claim {idx} statement length invalid')
        require(isinstance(ids,list) and 1 <= len(ids) <= 3 and all(isinstance(i,str) for i in ids),
                f'Claim {idx} requires 1-3 citation IDs')
        require(all(i in known for i in ids), f'Claim {idx} cites unknown/unapproved evidence')
        require(isinstance(quote,str) and 8 <= len(norm(quote)) <= 170,
                f'Claim {idx} needs a short verbatim supporting quote')
        require(any(norm(quote) in norm(known[i]['text']) for i in ids),
                f'Claim {idx} support_quote does not appear in cited source')
        # This is syntactic traceability: true semantic entailment remains for manual review.
        for i in ids:
            used.add(i)
        clean = statement.strip()
        lines.append(clean + ' ' + ' '.join(f'[{known[i]["document_id"]}]' for i in ids))
        checked.append({'statement':clean, 'evidence_ids':ids, 'support_quote':quote})
    safe_uncertainties = []
    for idx, line in enumerate(uncertainties,1):
        require(isinstance(line,str) and 3 <= len(line.strip()) <= 350,
                f'Uncertainty {idx} must be a short string')
        safe_uncertainties.append(line.strip())
    require(checked or safe_uncertainties, 'Empty answer and no documented insufficiency')
    answer = '\n\n'.join(lines)
    if safe_uncertainties:
        answer += ('\n\n' if answer else '') + '확인되지 않은 사항:\n' + '\n'.join('- '+s for s in safe_uncertainties)
    return {'answer':answer, 'claims':checked,'uncertainties':safe_uncertainties,'used_evidence_ids':sorted(used)}


def run():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run',action='store_true',help='Validate 04-10A input only, no GMS calls')
    ap.add_argument('--model',default=None,help=f'Prompt 3 model (default GMS_PROMPT3_MODEL or {DEFAULT_MODEL})')
    args = ap.parse_args()
    root = Path(__file__).resolve().parent.parent
    source = root/'data/processed/04_10A_retrieval_result.json'
    require(source.is_file(), f'Missing input: {source}')
    raw = json.loads(source.read_text(encoding='utf-8'))
    evidence = prepare(raw)
    require(raw.get('rag2_count_before_after',[0,1])[0] == raw.get('rag2_count_before_after',[0,1])[-1],
            '04-10A reports RAG2 count changed')
    report = {'stage':'04-10B','checked_at_utc':datetime.now(timezone.utc).isoformat(),
              'question':raw['question'], 'approved_chunk_count':len(evidence),
              'approved_document_ids':sorted({x['document_id'] for x in evidence}),
              'excluded_semantic_top5_count':len(raw.get('semantic_top5',[])),
              'input':'data/processed/04_10A_retrieval_result.json',
              'no_chroma_access':True,'source_04_10A_unchanged':True}
    if args.dry_run:
        print(f'[04-10B] DRY RUN PASS: approved_chunks={len(evidence)}; excluded_semantic={len(raw.get("semantic_top5",[]))}')
        print('[04-10B] no GMS calls, no Chroma access, no output files modified')
        return
    from dotenv import load_dotenv
    from langchain_openai import ChatOpenAI
    load_dotenv(root/'.env')
    key = os.getenv('GMS_KEY','').strip()
    require(key,'GMS_KEY missing from .env')
    model_name = args.model or os.getenv('GMS_PROMPT3_MODEL','').strip() or DEFAULT_MODEL
    model = ChatOpenAI(model=model_name,api_key=key,
                       base_url=os.getenv('GMS_BASE_URL',DEFAULT_URL),timeout=120,max_retries=1)
    system = ("너는 LCK Insight의 근거 제한형 Prompt 3야. 반드시 한국어로 답변해. "
              "사용 가능한 자료는 아래 approved_evidence 뿐이다. 검색되지 않은 문서와 외부 지식을 인용하지 마. "
              "근거에서 직접 확인 가능한 사실만 claims로 작성하고, 부족하면 uncertainties로 설명해. "
              "LCK Cup 규정을 정규시즌에 전용하지 말고, 일반 규정의 정의 조항만으로 특정 대회 도입을 단정하지 마. "
              "날짜가 있는 법/규정은 시행일을 존중해. 챔피언 패치 관련 세부 수치는 출처가 없으면 쓰지 마. "
              "반드시 JSON 객체만 출력하라. 키: claims (배열), uncertainties (배열). "
              "각 claims 항목은 statement (근거로 뒷받침되는 짧은 한국어 사실 문장), "
              "evidence_ids (approved_evidence의 evidence_id 1~3개), "
              "support_quote (인용한 근거 원문에 실제로 존재하는 연속된 8~170자 구절)로 구성한다. "
              "문장 하나에 사실 하나를 넣어. 인용 구절은 절대 바꾸거나 지어내지 마. "
              "불확실하면 근거를 위조하지 말고 uncertainties에 문장을 적어. claims 최대 14개, uncertainties 최대 8개.")
    request = {'question':raw['question'], 'champion_id':raw.get('champion_id'),
               'as_of':raw.get('as_of'), 'patch_version':raw.get('patch_version'),
               'approved_evidence':evidence}
    response = model.invoke([('system',system),('human',json.dumps(request,ensure_ascii=False))])
    candidate = parse_json_text(response.content)
    result = validate_answer(candidate,evidence)
    answer_path = root/'data/processed/04_10B_grounded_answer.json'
    report_path = root/'reports/04_10B_answer_validation_report.json'
    answer_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.parent.mkdir(parents=True,exist_ok=True)
    payload = {'stage':'04-10B','status':'structurally_grounded_pending_manual_semantic_review',
               'question':raw['question'],'model':model_name,**result,
               'sources':[{'evidence_id':e['evidence_id'],'document_id':e['document_id'],
                           'source_url':e['source_url'],'source_file':e['source_file'],
                           'source_page':e['source_page']} for e in evidence if e['evidence_id'] in result['used_evidence_ids']]}
    report.update({'status':payload['status'],'model':model_name,
                   'claim_count':len(result['claims']), 'uncertainty_count':len(result['uncertainties']),
                   'unknown_citation_ids':0,'unsupported_verbatim_quotes':0,
                   'answer':'data/processed/04_10B_grounded_answer.json',
                   'limitations':['Exact quote matching and IDs are structural checks, not independent semantic entailment.',
                                  'Tournament- and match-level applicability remain limited to approved evidence.',
                                  '04-10A was run for one test question; 04-10C/D must test other scenarios.']})
    answer_path.write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f'[04-10B] {payload["status"]}')
    print(f'[04-10B] model={model_name} claims={len(result["claims"])} uncertainties={len(result["uncertainties"])} cited_chunks={len(result["used_evidence_ids"])}')
    print('[04-10B] no Chroma access; no 04-10A modifications')
    print('[04-10B] answer: data/processed/04_10B_grounded_answer.json')
    print('[04-10B] report: reports/04_10B_answer_validation_report.json')


if __name__=='__main__':
    try:
        run()
    except Exception as exc:
        print(f'[04-10B] FAILED: {type(exc).__name__}: {exc}',file=sys.stderr)
        sys.exit(1)
